"""Chave de acesso de 44 caracteres: formato, dígito verificador e janela da consulta.

Desde a NT 2026.004 (CNPJ alfanumérico), a chave aceita letras maiúsculas
e dígitos (``[A-Z0-9]{44}``). No cálculo do dígito verificador (módulo 11),
cada caractere vale o seu código ASCII menos 48: ``"0"`` vale 0, ``"9"``
vale 9, ``"A"`` vale 17, ``"Z"`` vale 42. Para chaves só com dígitos, o
resultado é o mesmo cálculo de sempre.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime

FORMATO = re.compile(r"[A-Z0-9]{44}")
EM_TEXTO = re.compile(r"(?<![A-Z0-9])[A-Z0-9]{44}(?![A-Z0-9])")
SEPARADORES = re.compile(r"[\s.\-/]+")

MODELOS = {
    "55": "NF-e",
    "57": "CT-e",
    "58": "MDF-e",
    "59": "CF-e SAT",
    "62": "NFCom",
    "63": "BP-e",
    "65": "NFC-e",
    "66": "NF3e",
    "67": "CT-e OS",
}
MODELO_CONSULTA = "55"
DIA_LIMITE_MES_ANTERIOR = 15
FUSO_BRASILIA = "America/Sao_Paulo"


def valor(caractere: str) -> int:
    return ord(caractere) - 48


def digito_verificador(primeiros_43: str) -> int:
    """Calcula o DV (módulo 11, pesos 2 a 9 da direita para a esquerda)."""
    if len(primeiros_43) != 43 or not FORMATO.fullmatch(primeiros_43 + "0"):
        raise ValueError("Informe os 43 primeiros caracteres da chave, só A-Z e 0-9.")
    soma = 0
    peso = 2
    for caractere in reversed(primeiros_43):
        soma += valor(caractere) * peso
        peso = 2 if peso == 9 else peso + 1
    resto = soma % 11
    return 0 if resto < 2 else 11 - resto


def normalizar(chave: str) -> str:
    """Remove espaços, pontos e traços e passa para maiúsculas."""
    return SEPARADORES.sub("", str(chave or "")).upper()


def hoje_em_brasilia() -> date:
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo(FUSO_BRASILIA)).date()
    except Exception:  # sem base de fusos (alguns Windows sem tzdata)
        return date.today()


def meses_da_janela(hoje: date | None = None) -> list[tuple[int, int]]:
    """Meses (ano, mês) aceitos pela consulta pública por chave.

    O mês corrente sempre; o mês anterior também, até o dia 14.
    """
    hoje = hoje or hoje_em_brasilia()
    meses = [(hoje.year, hoje.month)]
    if hoje.day < DIA_LIMITE_MES_ANTERIOR:
        ano, mes = (hoje.year - 1, 12) if hoje.month == 1 else (hoje.year, hoje.month - 1)
        meses.append((ano, mes))
    return meses


@dataclass(frozen=True)
class Chave:
    """Chave de acesso já validada (formato e DV)."""

    valor: str

    @classmethod
    def de(cls, texto: str) -> Chave:
        from .erros import ChaveInvalidaLocal

        chave = normalizar(texto)
        if not chave:
            raise ChaveInvalidaLocal("chave_obrigatoria", "Informe a chave de acesso.")
        if not FORMATO.fullmatch(chave):
            raise ChaveInvalidaLocal("chave_invalida", f"A chave precisa ter 44 caracteres A-Z ou 0-9 (recebi {len(chave)}).")
        if digito_verificador(chave[:43]) != valor(chave[43]):
            raise ChaveInvalidaLocal("dv_invalido", "Dígito verificador da chave inválido (módulo 11).")
        return cls(chave)

    def __str__(self) -> str:
        return self.valor

    @property
    def uf(self) -> str:
        return self.valor[0:2]

    @property
    def ano(self) -> int:
        return 2000 + int(self.valor[2:4])

    @property
    def mes(self) -> int:
        return int(self.valor[4:6])

    @property
    def competencia(self) -> str:
        return f"{self.ano:04d}-{self.mes:02d}"

    @property
    def cnpj(self) -> str:
        """CNPJ (ou CPF com zeros à esquerda) do emitente; pode ser alfanumérico."""
        return self.valor[6:20]

    @property
    def modelo(self) -> str:
        return self.valor[20:22]

    @property
    def nome_modelo(self) -> str:
        return MODELOS.get(self.modelo, f"modelo {self.modelo}")

    @property
    def serie(self) -> str:
        return self.valor[22:25]

    @property
    def numero(self) -> str:
        return self.valor[25:34]

    @property
    def tipo_emissao(self) -> str:
        return self.valor[34]

    def na_janela(self, hoje: date | None = None) -> bool:
        return (self.ano, self.mes) in meses_da_janela(hoje)

    def checar_consulta(self, hoje: date | None = None) -> None:
        """Garante que a chave serve para ``/api/v1/consulta`` sem gastar requisição."""
        from .erros import ChaveInvalidaLocal, ForaDaJanelaLocal

        if self.modelo != MODELO_CONSULTA:
            raise ChaveInvalidaLocal(
                "tipo_nao_suportado",
                f"A consulta por chave aceita só NF-e (modelo 55); esta chave é {self.nome_modelo}. Envie o XML para gerar o PDF.",
            )
        if not self.na_janela(hoje):
            janela = " ou ".join(f"{mes:02d}/{ano}" for ano, mes in sorted(meses_da_janela(hoje)))  # como a API escreve
            raise ForaDaJanelaLocal(
                f"A consulta pública aceita só chaves de {janela}; esta é de {self.mes:02d}/{self.ano}. Envie o XML para gerar o PDF.",
                data_emissao=f"{self.mes:02d}/{self.ano}",
                janela_atual=janela,
            )


def extrair_chaves(linhas: Iterable[str]) -> list[str]:
    """Encontra chaves em texto livre (uma ou várias por linha), sem repetir.

    Chaves com espaços ou pontos entre os blocos também são aceitas. Só
    entram as que passam no dígito verificador, o que descarta sequências
    de 44 caracteres que não são chaves.
    """
    encontradas: list[str] = []
    vistas: set[str] = set()
    for linha in linhas:
        texto = str(linha).upper()
        candidatas = EM_TEXTO.findall(texto) or EM_TEXTO.findall(SEPARADORES.sub("", texto))
        for candidata in candidatas:
            if candidata in vistas:
                continue
            if digito_verificador(candidata[:43]) == valor(candidata[43]):
                vistas.add(candidata)
                encontradas.append(candidata)
    return encontradas

"""Resultados e opções do Danfly."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .limites import InfoLimite

TIPOS_DOCUMENTO = ("nfe", "nfce", "cte", "cteos", "mdfe", "cce", "nfse")
TIPOS_UPLOAD = ("nfe", "nfce", "cte", "mdfe", "cce", "nfse")
COLUNAS_PRODUTOS = ("cProd", "xProd", "NCM", "CFOP", "uCom", "qCom", "vUnCom", "vProd")


@dataclass
class Documento:
    """DANFE (ou DACTE, DAMDFE...) gerado pela API."""

    pdf: bytes
    chave: str | None = None
    tipo: str | None = None
    xml: bytes | None = None
    recuperado: bool = False
    info: str | None = None
    aviso: str | None = None
    envelope_origem: str | None = None
    limite: InfoLimite | None = None
    bruto: dict[str, Any] = field(default_factory=dict, repr=False)

    def salvar_pdf(self, caminho: str | Path) -> Path:
        destino = Path(caminho)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(self.pdf)
        return destino

    def salvar_xml(self, caminho: str | Path) -> Path | None:
        if self.xml is None:
            return None
        destino = Path(caminho)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(self.xml)
        return destino


@dataclass
class MultiplasChaves:
    """O arquivo enviado era uma lista de chaves, não um XML de nota.

    A API devolve as chaves válidas (dentro da janela de 6 meses) para você
    consultar uma a uma com ``consultar()``.
    """

    chaves: list[str]
    ignoradas: int = 0
    mensagem: str = ""
    limite: InfoLimite | None = None


@dataclass
class OpcoesEtiqueta:
    """Opções de ``etiqueta``, ``simplificado`` e ``etiquetas_html``.

    ``None`` deixa o padrão da API.
    """

    mostrar_emitente_destinatario: bool | None = None
    ocultar_cpf_destinatario: bool | None = None
    mostrar_produtos: bool | None = None
    colunas_produtos: list[str] | None = None
    mostrar_total: bool | None = None
    mostrar_inf_cpl: bool | None = None
    colunas: int | None = None  # só etiquetas_html: 1, 2 ou 3 por linha

    def validar(self, *, html: bool = False) -> None:
        from .erros import ErroValidacao

        if self.colunas_produtos is not None:
            if not 1 <= len(self.colunas_produtos) <= 5:
                raise ErroValidacao("opcoes_invalidas", "Escolha de 1 a 5 colunas de produtos.", local=True)
            desconhecidas = [c for c in self.colunas_produtos if c not in COLUNAS_PRODUTOS]
            if desconhecidas:
                raise ErroValidacao(
                    "opcoes_invalidas",
                    f"Colunas desconhecidas: {', '.join(desconhecidas)}. Use: {', '.join(COLUNAS_PRODUTOS)}.",
                    local=True,
                )
        if self.colunas is not None:
            if not html:
                raise ErroValidacao("opcoes_invalidas", "'colunas' só vale para etiquetas_html.", local=True)
            if self.colunas not in (1, 2, 3):
                raise ErroValidacao("opcoes_invalidas", "'colunas' deve ser 1, 2 ou 3.", local=True)

    def para_json(self, *, html: bool = False) -> str | None:
        self.validar(html=html)
        mapa = {
            "mostrarEmitenteDestinatario": self.mostrar_emitente_destinatario,
            "ocultarCpfDestinatario": self.ocultar_cpf_destinatario,
            "mostrarProdutos": self.mostrar_produtos,
            "colunasProdutos": self.colunas_produtos,
            "mostrarTotal": self.mostrar_total,
            "mostrarInfCpl": self.mostrar_inf_cpl,
            "colunas": self.colunas,
        }
        dados = {chave: valor for chave, valor in mapa.items() if valor is not None}
        return json.dumps(dados, separators=(",", ":")) if dados else None

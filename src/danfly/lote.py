"""Consulta em lote, retomável e cuidadosa com as cotas da API.

Antes de gastar qualquer requisição, o lote separa o que nunca daria certo:
chaves com dígito verificador errado, de outro modelo que não a NF-e ou
fora da janela de datas. Depois consulta uma a uma, no ritmo do limite por
minuto, e guarda o andamento num JSON para continuar de onde parou.

Regras de proteção das cotas diárias de 404:

* ``cota_404_ip``: para o lote na hora (só libera à meia-noite de Brasília);
* ``cota_404_cnpj``: pula as demais chaves daquele emitente;
* ``max_404`` (padrão 450): para antes de chegar à cota de 500 do IP;
* chaves já respondidas com 404 não são consultadas de novo ao retomar.
"""

from __future__ import annotations

import csv
import json
import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

from .chave import FORMATO, SEPARADORES, Chave, digito_verificador, extrair_chaves, valor
from .cliente import ConsultaDanfe, conferir_chave
from .erros import (
    ConsultaDanfeError,
    Cota404CNPJ,
    Cota404IP,
    ForaDaJanela,
    NaoEncontrada,
    NotaPendente,
)
from .limites import COTA_404_POR_IP_DIA

MAX_404_PADRAO = COTA_404_POR_IP_DIA - 50
MAX_TEXTO_RESUMO = 300
PREFIXOS_FORMULA = ("=", "+", "-", "@", "\t", "\r")
ARQUIVO_ESTADO = "danfly-lote.json"
ARQUIVO_RESUMO = "danfly-resumo.csv"

OK = "ok"
NAO_ENCONTRADA = "nao_encontrada"
PENDENTE = "pendente"
FORA_DA_JANELA = "fora_da_janela"
MODELO_NAO_SUPORTADO = "modelo_nao_suportado"
DV_INVALIDO = "dv_invalido"
CNPJ_BLOQUEADO = "cnpj_bloqueado"
ERRO = "erro"

# Situações que não mudam ao repetir no mesmo dia: não gastam requisição de novo.
FINAIS = {OK, NAO_ENCONTRADA, FORA_DA_JANELA, MODELO_NAO_SUPORTADO, DV_INVALIDO}


@dataclass
class Triagem:
    """Resultado da leitura do arquivo, antes de qualquer requisição."""

    consultaveis: list[str] = field(default_factory=list)
    fora_da_janela: list[str] = field(default_factory=list)
    modelo_nao_suportado: list[str] = field(default_factory=list)
    dv_invalido: list[str] = field(default_factory=list)


@dataclass
class ResultadoLote:
    contagem: dict[str, int] = field(default_factory=dict)
    interrompido: str | None = None  # motivo, quando o lote parou antes do fim
    respostas_404: int = 0
    pasta: Path | None = None

    @property
    def total(self) -> int:
        return sum(self.contagem.values())


def ler_linhas(caminho: str | Path) -> list[str]:
    return Path(caminho).read_text(encoding="utf-8-sig", errors="replace").splitlines()


def _candidatas_com_dv_errado(linhas: Iterable[str]) -> list[str]:
    erradas: list[str] = []
    for linha in linhas:
        for pedaco in str(linha).upper().replace(";", ",").split(","):
            texto = SEPARADORES.sub("", pedaco)
            if FORMATO.fullmatch(texto) and digito_verificador(texto[:43]) != valor(texto[43]) and texto not in erradas:
                erradas.append(texto)
    return erradas


def triar(linhas: Iterable[str], hoje: date | None = None) -> Triagem:
    """Separa as chaves de um texto (txt ou csv) pelo que a API aceitaria."""
    linhas = list(linhas)
    triagem = Triagem(dv_invalido=_candidatas_com_dv_errado(linhas))
    for texto in extrair_chaves(linhas):
        chave = Chave.de(texto)
        if chave.modelo != "55":
            triagem.modelo_nao_suportado.append(texto)
        elif not chave.na_janela(hoje):
            triagem.fora_da_janela.append(texto)
        else:
            triagem.consultaveis.append(texto)
    return triagem


class EstadoLote:
    """Andamento do lote em JSON, gravado depois de cada chave (escrita atômica)."""

    def __init__(self, caminho: Path):
        self.caminho = caminho
        self.itens: dict[str, dict[str, str]] = {}
        if caminho.is_file():
            try:
                dados = json.loads(caminho.read_text(encoding="utf-8"))
                self.itens = {str(k): dict(v) for k, v in dados.get("itens", {}).items()}
            except (json.JSONDecodeError, AttributeError, TypeError, ValueError):
                self.itens = {}

    def situacao(self, chave: str) -> str | None:
        return self.itens.get(chave, {}).get("status")

    def registrar(self, chave: str, status: str, *, codigo: str = "", mensagem: str = "", arquivo: str = "") -> None:
        self.itens[chave] = {
            "status": status,
            "codigo": _texto_curto(codigo),
            "mensagem": _texto_curto(mensagem),
            "arquivo": arquivo,
            "quando": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        self.salvar()

    def salvar(self) -> None:
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        temporario = self.caminho.with_suffix(".tmp")
        temporario.write_text(json.dumps({"versao": 1, "itens": self.itens}, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(temporario, self.caminho)

    def escrever_resumo(self, caminho: Path) -> Path:
        with caminho.open("w", encoding="utf-8-sig", newline="") as arquivo:
            escritor = csv.writer(arquivo, delimiter=";")
            escritor.writerow(["chave", "status", "codigo", "mensagem", "arquivo", "quando"])
            for chave, item in self.itens.items():
                campos = (item.get(campo, "") for campo in ("status", "codigo", "mensagem", "arquivo", "quando"))
                escritor.writerow([_celula(chave), *(_celula(_texto_curto(campo)) for campo in campos)])
        return caminho


def _texto_curto(texto: object) -> str:
    """Texto externo de uma linha, sem caracteres de controle e com tamanho limitado."""
    limpo = "".join(ch if ch.isprintable() else " " for ch in str(texto or ""))
    return limpo[:MAX_TEXTO_RESUMO]


def _celula(texto: object) -> str:
    """Célula de CSV que Excel e LibreOffice leem como texto, nunca como fórmula."""
    valor_ = str(texto if texto is not None else "")
    if valor_.startswith(PREFIXOS_FORMULA) or valor_.lstrip(" ").startswith(PREFIXOS_FORMULA):
        return "'" + valor_
    return valor_


Progresso = Callable[[int, int, str, str], None]


def consultar_lote(
    cliente: ConsultaDanfe,
    linhas: Iterable[str],
    pasta: str | Path,
    *,
    salvar_xml: bool = True,
    max_404: int = MAX_404_PADRAO,
    repetir_404: bool = False,
    progresso: Progresso | None = None,
    hoje: date | None = None,
) -> ResultadoLote:
    """Consulta todas as chaves de ``linhas`` e salva ``pasta/AAAA-MM/<chave>.pdf`` (e ``.xml``)."""
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    estado = EstadoLote(pasta / ARQUIVO_ESTADO)
    triagem = triar(linhas, hoje)
    resultado = ResultadoLote(pasta=pasta)

    for chave in triagem.dv_invalido:
        estado.registrar(chave, DV_INVALIDO, codigo="dv_invalido", mensagem="Dígito verificador inválido.")
    for chave in triagem.modelo_nao_suportado:
        estado.registrar(chave, MODELO_NAO_SUPORTADO, codigo="tipo_nao_suportado", mensagem=f"{Chave(chave).nome_modelo}: envie o XML.")
    for chave in triagem.fora_da_janela:
        emitida = f"{Chave(chave).mes:02d}/{Chave(chave).ano}"
        estado.registrar(chave, FORA_DA_JANELA, codigo="data_fora_da_janela", mensagem=f"Emitida em {emitida}: envie o XML.")

    finais = set(FINAIS)
    if repetir_404:
        finais.discard(NAO_ENCONTRADA)
    fila = [c for c in triagem.consultaveis if estado.situacao(c) not in finais]
    cnpjs_bloqueados: set[str] = set()
    total = len(fila)

    for indice, texto in enumerate(fila, start=1):
        chave = Chave(texto)
        if chave.cnpj in cnpjs_bloqueados:
            estado.registrar(texto, CNPJ_BLOQUEADO, codigo="cota_404_cnpj", mensagem="Emitente bloqueado hoje; tente amanhã.")
            _avisar(progresso, indice, total, texto, CNPJ_BLOQUEADO)
            continue
        if resultado.respostas_404 >= max_404:
            resultado.interrompido = f"Parado com {resultado.respostas_404} respostas 404 para proteger a cota diária do IP."
            break
        try:
            documento = cliente.consultar(texto)
        except NaoEncontrada as erro:
            resultado.respostas_404 += 1
            estado.registrar(texto, NAO_ENCONTRADA, codigo=erro.codigo, mensagem=erro.mensagem)
            _avisar(progresso, indice, total, texto, NAO_ENCONTRADA)
            continue
        except Cota404IP as erro:
            estado.registrar(texto, ERRO, codigo=erro.codigo, mensagem=erro.mensagem)
            resultado.interrompido = "A cota diária de 404 deste IP acabou; o lote continua amanhã (meia-noite de Brasília)."
            _avisar(progresso, indice, total, texto, ERRO)
            break
        except Cota404CNPJ as erro:
            cnpjs_bloqueados.add(chave.cnpj)
            estado.registrar(texto, CNPJ_BLOQUEADO, codigo=erro.codigo, mensagem=erro.mensagem)
            _avisar(progresso, indice, total, texto, CNPJ_BLOQUEADO)
            continue
        except NotaPendente as erro:
            estado.registrar(texto, PENDENTE, codigo=erro.codigo, mensagem=erro.mensagem)
            _avisar(progresso, indice, total, texto, PENDENTE)
            continue
        except ForaDaJanela as erro:  # a janela virou durante o lote
            estado.registrar(texto, FORA_DA_JANELA, codigo=erro.codigo, mensagem=erro.mensagem)
            _avisar(progresso, indice, total, texto, FORA_DA_JANELA)
            continue
        except ConsultaDanfeError as erro:
            estado.registrar(texto, ERRO, codigo=erro.codigo, mensagem=erro.mensagem)
            _avisar(progresso, indice, total, texto, ERRO)
            continue
        try:
            conferir_chave(documento, texto)  # o cliente já confere; aqui protege clientes trocados ou simulados
        except ConsultaDanfeError as erro:
            estado.registrar(texto, ERRO, codigo=erro.codigo, mensagem=erro.mensagem)
            _avisar(progresso, indice, total, texto, ERRO)
            continue

        destino = pasta / chave.competencia / f"{texto}.pdf"
        documento.salvar_pdf(destino)
        if salvar_xml and documento.xml:
            documento.salvar_xml(destino.with_suffix(".xml"))
        estado.registrar(texto, OK, arquivo=str(destino.relative_to(pasta)))
        _avisar(progresso, indice, total, texto, OK)

    for item in estado.itens.values():
        resultado.contagem[item["status"]] = resultado.contagem.get(item["status"], 0) + 1
    estado.escrever_resumo(pasta / ARQUIVO_RESUMO)
    return resultado


def _avisar(progresso: Progresso | None, indice: int, total: int, chave: str, status: str) -> None:
    if progresso is not None:
        progresso(indice, total, chave, status)

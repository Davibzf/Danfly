"""Exceções do Danfly, uma para cada família de ``X-Error-Code`` da API.

Use o atributo ``codigo`` (o mesmo valor do ``X-Error-Code``) para decidir o
que fazer: é o contrato estável da API. A ``mensagem`` é texto para exibir.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class ConsultaDanfeError(Exception):
    """Erro devolvido pela API (ou detectado antes de chamá-la)."""

    def __init__(
        self,
        codigo: str,
        mensagem: str,
        *,
        status_http: int | None = None,
        retry_after: int | None = None,
        extra: Mapping[str, Any] | None = None,
        local: bool = False,
    ):
        super().__init__(f"{codigo}: {mensagem}")
        self.codigo = codigo
        self.mensagem = mensagem
        self.status_http = status_http
        self.retry_after = retry_after
        self.extra = dict(extra or {})
        self.local = local


class ErroValidacao(ConsultaDanfeError):
    """HTTP 400: a entrada não passou na validação. Corrija antes de repetir."""


class ChaveInvalidaLocal(ErroValidacao):
    """A chave falhou na validação local; nenhuma requisição foi feita."""

    def __init__(self, codigo: str, mensagem: str):
        super().__init__(codigo, mensagem, local=True)


class ForaDaJanela(ErroValidacao):
    """``data_fora_da_janela``: a consulta por chave só aceita o mês corrente
    (e o anterior até o dia 14). Para notas antigas, envie o XML em ``danfe()``."""

    @property
    def data_emissao(self) -> str | None:
        return self.extra.get("data_emissao")

    @property
    def janela_atual(self) -> str | None:
        return self.extra.get("janela_atual")


class ForaDaJanelaLocal(ForaDaJanela):
    def __init__(self, mensagem: str, *, data_emissao: str, janela_atual: str):
        super().__init__(
            "data_fora_da_janela",
            mensagem,
            extra={"data_emissao": data_emissao, "janela_atual": janela_atual},
            local=True,
        )


class ArquivoMuitoGrande(ErroValidacao):
    """HTTP 413: XML acima de 5 MB ou mais de 20 XMLs em ``etiquetas_html``."""


class NaoEncontrada(ConsultaDanfeError):
    """HTTP 404 ``nao_encontrada``: a SEFAZ não devolveu XML para a chave.
    Cada 404 conta na cota diária de 500 por IP e por CNPJ emitente."""


class NotaPendente(ConsultaDanfeError):
    """HTTP 202 ``pendente``: nota em contingência, ainda não autorizada.
    A API tenta de novo sozinha; consulte outra vez em algumas horas."""


class LimiteExcedido(ConsultaDanfeError):
    """HTTP 429. Veja ``retry_after`` (segundos) antes de tentar de novo."""


class LimitePorMinuto(LimiteExcedido):
    """``limite_minuto``: 60/min em ``/consulta`` ou 500/min em ``/danfe`` e etiquetas, por IP."""


class Cota404IP(LimiteExcedido):
    """``cota_404_ip``: 500 respostas 404 no dia por IP. Libera à meia-noite de Brasília."""


class Cota404CNPJ(LimiteExcedido):
    """``cota_404_cnpj``: 500 respostas 404 no dia para o mesmo CNPJ emitente, de qualquer IP.
    Bloqueia por até 24 h; trocar de IP não resolve."""


class FalhaGeracao(ConsultaDanfeError):
    """HTTP 422 (ou 500 do gerador): o XML chegou, mas o PDF/HTML não foi gerado.
    Repetir o mesmo XML não resolve; confira o arquivo."""


class ServicoIndisponivel(ConsultaDanfeError):
    """HTTP 503: SEFAZ ou serviço interno fora do ar. Tente de novo com espera crescente."""


class ErroInterno(ConsultaDanfeError):
    """HTTP 500 ``erro_interno``."""


class ErroDeRede(ConsultaDanfeError):
    """A requisição não chegou ou a resposta não veio (DNS, conexão, tempo esgotado)."""


class RespostaInesperada(ConsultaDanfeError):
    """A API respondeu num formato que o Danfly não reconhece."""


POR_CODIGO: dict[str, type[ConsultaDanfeError]] = {
    "data_fora_da_janela": ForaDaJanela,
    "arquivo_muito_grande": ArquivoMuitoGrande,
    "limite_arquivos": ArquivoMuitoGrande,
    "nao_encontrada": NaoEncontrada,
    "pendente": NotaPendente,
    "limite_minuto": LimitePorMinuto,
    "cota_404_ip": Cota404IP,
    "cota_404_cnpj": Cota404CNPJ,
    "falha_geracao_pdf": FalhaGeracao,
    "falha_geracao_html": FalhaGeracao,
    "pdf_corrompido": FalhaGeracao,
    "pdf_vazio": FalhaGeracao,
    "xml_recovery_falhou": FalhaGeracao,
    "servico_indisponivel": ServicoIndisponivel,
    "cota_serpro_servico": ServicoIndisponivel,
    "erro_interno": ErroInterno,
}

POR_STATUS: dict[int, type[ConsultaDanfeError]] = {
    202: NotaPendente,
    400: ErroValidacao,
    404: NaoEncontrada,
    413: ArquivoMuitoGrande,
    422: FalhaGeracao,
    429: LimiteExcedido,
    500: ErroInterno,
    503: ServicoIndisponivel,
}


def classe_para(codigo: str | None, status_http: int) -> type[ConsultaDanfeError]:
    if codigo and codigo in POR_CODIGO:
        return POR_CODIGO[codigo]
    if status_http in POR_STATUS:
        return POR_STATUS[status_http]
    if 400 <= status_http < 500:
        return ErroValidacao
    if status_http >= 500:
        return ErroInterno
    return RespostaInesperada

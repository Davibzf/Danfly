"""Danfly: cliente Python não oficial da API pública do Consulta DANFE.

>>> from danfly import ConsultaDanfe
>>> with ConsultaDanfe() as api:
...     api.consultar("35261100000000000000550010000000011000000010").salvar_pdf("danfe.pdf")
"""

__version__ = "1.0.0"

from .chave import Chave, digito_verificador, extrair_chaves, meses_da_janela  # noqa: E402
from .cliente import URL_BASE, ConsultaDanfe  # noqa: E402
from .erros import (  # noqa: E402
    ArquivoMuitoGrande,
    ChaveInvalidaLocal,
    ConsultaDanfeError,
    Cota404CNPJ,
    Cota404IP,
    ErroDeRede,
    ErroInterno,
    ErroValidacao,
    FalhaGeracao,
    ForaDaJanela,
    LimiteExcedido,
    LimitePorMinuto,
    NaoEncontrada,
    NotaPendente,
    RespostaInesperada,
    ServicoIndisponivel,
)
from .limites import InfoLimite, LimitadorLocal  # noqa: E402
from .modelos import Documento, MultiplasChaves, OpcoesEtiqueta  # noqa: E402

__all__ = [
    "__version__",
    "URL_BASE",
    "ConsultaDanfe",
    "Chave",
    "digito_verificador",
    "extrair_chaves",
    "meses_da_janela",
    "Documento",
    "MultiplasChaves",
    "OpcoesEtiqueta",
    "InfoLimite",
    "LimitadorLocal",
    "ConsultaDanfeError",
    "ErroValidacao",
    "ChaveInvalidaLocal",
    "ForaDaJanela",
    "ArquivoMuitoGrande",
    "NaoEncontrada",
    "NotaPendente",
    "LimiteExcedido",
    "LimitePorMinuto",
    "Cota404IP",
    "Cota404CNPJ",
    "FalhaGeracao",
    "ServicoIndisponivel",
    "ErroInterno",
    "ErroDeRede",
    "RespostaInesperada",
]

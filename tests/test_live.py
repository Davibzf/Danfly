"""Sondas reais e baratas: só erros de validação, que não gastam a cota de 404.

Rode com ``pytest -m live``. Não use em CI agendado: respeite os Termos de Uso.
"""

import pytest
from conftest import chave

from danfly import ConsultaDanfe, ErroValidacao, ForaDaJanela

pytestmark = pytest.mark.live


def test_api_recusa_chave_fora_da_janela():
    with ConsultaDanfe(validar_localmente=False) as api, pytest.raises(ForaDaJanela) as erro:
        api.consultar(chave("2001"))
    assert not erro.value.local
    assert erro.value.janela_atual
    assert api.ultimo_limite is None or api.ultimo_limite.limite


def test_api_recusa_xml_que_nao_e_nota():
    with ConsultaDanfe() as api, pytest.raises(ErroValidacao) as erro:
        api.danfe(b"<?xml version='1.0'?><nada/>")
    assert not erro.value.local
    assert erro.value.status_http == 400

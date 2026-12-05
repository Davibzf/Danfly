import time

import pytest
from conftest import Relogio

from danfly import InfoLimite, LimitadorLocal
from danfly.limites import retry_after


def test_cabecalho_ietf():
    info = InfoLimite.dos_cabecalhos({"RateLimit": "limit=60, remaining=12, reset=33"})
    assert info == InfoLimite(60, 12, 33)


def test_cabecalhos_x_ratelimit():
    agora = int(time.time())
    info = InfoLimite.dos_cabecalhos({"X-RateLimit-Limit": "500", "X-RateLimit-Remaining": "499", "X-RateLimit-Reset": str(agora + 20)})
    assert info.limite == 500 and info.restantes == 499
    assert 18 <= info.reinicia_em <= 20


def test_sem_cabecalhos():
    assert InfoLimite.dos_cabecalhos({"Content-Type": "application/json"}) is None


@pytest.mark.parametrize(
    ("cabecalhos", "corpo", "esperado"),
    [
        ({"Retry-After": "12"}, None, 12),
        ({"RateLimit-Reset": "5"}, None, 5),
        ({}, {"retry_after": 9}, 9),
        ({"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}, None, None),
        ({}, None, None),
    ],
)
def test_retry_after(cabecalhos, corpo, esperado):
    assert retry_after(cabecalhos, corpo) == esperado


def test_janela_deslizante():
    r = Relogio()
    lim = LimitadorLocal({"consulta": 3}, relogio=r, dormir=r.dormir)
    for _ in range(3):
        assert lim.aguardar("consulta") == 0
        r.agora += 1
    # a 4ª espera a primeira sair da janela de 60 s (feita em t=0, agora t=3)
    assert lim.aguardar("consulta") == pytest.approx(57)
    assert r.agora == pytest.approx(60)


def test_grupos_independentes():
    r = Relogio()
    lim = LimitadorLocal({"consulta": 1, "danfe": 1}, relogio=r, dormir=r.dormir)
    lim.aguardar("consulta")
    assert lim.aguardar("danfe") == 0


def test_informar_reduz_limite_e_bloqueia():
    r = Relogio()
    lim = LimitadorLocal({"consulta": 60}, relogio=r, dormir=r.dormir)
    lim.informar("consulta", InfoLimite(limite=30, restantes=0, reinicia_em=15))
    assert lim.por_grupo["consulta"] == 30
    assert lim.aguardar("consulta") == pytest.approx(15)


def test_bloquear():
    r = Relogio()
    lim = LimitadorLocal(relogio=r, dormir=r.dormir)
    lim.bloquear("danfe", 8)
    assert lim.aguardar("danfe") == pytest.approx(8)

from datetime import date

import pytest
from conftest import chave

from danfly import Chave, ChaveInvalidaLocal, ForaDaJanela, digito_verificador, extrair_chaves, meses_da_janela


def test_dv_de_chave_numerica_conhecida():
    # Mesmo cálculo de sempre para chaves só com dígitos.
    assert digito_verificador("3526041122233300018155001000000123112345678") == 5


def test_dv_alfanumerico_nt_2026_004():
    base = "352612" + "AB12CD34500012" + "55001000000123112345678"
    assert len(base) == 43
    dv = digito_verificador(base)
    assert Chave.de(base + str(dv)).cnpj == "AB12CD34500012"


def test_valor_das_letras_entra_no_calculo():
    base = "35261100000000000A55001000000001100000001"
    base = (base + "0" * 43)[:43]
    soma = 0
    peso = 2
    for c in reversed(base):
        soma += (ord(c) - 48) * peso
        peso = 2 if peso == 9 else peso + 1
    resto = soma % 11
    assert digito_verificador(base) == (0 if resto < 2 else 11 - resto)


@pytest.mark.parametrize(
    ("texto", "codigo"),
    [("", "chave_obrigatoria"), ("123", "chave_invalida"), ("@" * 44, "chave_invalida")],
)
def test_formatos_invalidos(texto, codigo):
    with pytest.raises(ChaveInvalidaLocal) as erro:
        Chave.de(texto)
    assert erro.value.codigo == codigo
    assert erro.value.local


def test_minusculas_viram_maiusculas_e_separadores_somem():
    c = chave()
    espacada = " ".join(c[i : i + 4] for i in range(0, 44, 4))
    assert Chave.de(espacada.lower()).valor == c


def test_dv_invalido():
    c = chave()
    errada = c[:43] + str((int(c[43]) + 1) % 10)
    with pytest.raises(ChaveInvalidaLocal) as erro:
        Chave.de(errada)
    assert erro.value.codigo == "dv_invalido"


def test_campos_da_chave():
    c = Chave.de(chave("2604", numero=987))
    assert (c.uf, c.ano, c.mes, c.modelo, c.serie) == ("35", 2026, 4, "55", "001")
    assert c.numero == "000000987"
    assert c.cnpj == "11222333000181"
    assert c.competencia == "2026-04"
    assert c.nome_modelo == "NF-e"


@pytest.mark.parametrize(
    ("hoje", "esperado"),
    [
        (date(2026, 12, 5), [(2026, 12), (2026, 11)]),
        (date(2026, 12, 14), [(2026, 12), (2026, 11)]),
        (date(2026, 12, 15), [(2026, 12)]),
        (date(2027, 1, 3), [(2027, 1), (2026, 12)]),
    ],
)
def test_janela(hoje, esperado):
    assert meses_da_janela(hoje) == esperado


def test_checar_consulta_fora_da_janela():
    with pytest.raises(ForaDaJanela) as erro:
        Chave.de(chave("2604")).checar_consulta(date(2026, 12, 5))
    assert erro.value.codigo == "data_fora_da_janela"
    assert erro.value.data_emissao == "04/2026"
    assert erro.value.janela_atual == "11/2026 ou 12/2026"


def test_checar_consulta_modelo():
    with pytest.raises(ChaveInvalidaLocal) as erro:
        Chave.de(chave("2612", modelo="65")).checar_consulta(date(2026, 12, 5))
    assert erro.value.codigo == "tipo_nao_suportado"


def test_extrair_chaves_de_texto_livre():
    a, b = chave(numero=1), chave(numero=2)
    ruim = a[:43] + str((int(a[43]) + 1) % 10)
    texto = [f"pedido 1;{a};ok", b, f"repetida {a}", ruim, "nada aqui"]
    assert extrair_chaves(texto) == [a, b]

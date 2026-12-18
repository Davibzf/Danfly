"""Respostas externas: tamanho, fórmula no resumo e chave divergente (D-02)."""

import base64
import csv
import json

import httpx
import pytest
from conftest import PDF, chave, resposta_erro, resposta_ok

from danfly import RespostaInesperada
from danfly.cliente import chaves_no_xml
from danfly.lote import ARQUIVO_ESTADO, ARQUIVO_RESUMO, consultar_lote


def xml_da(chave_: str, protocolo: str | None = None) -> bytes:
    prot = protocolo or chave_
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><nfeProc xmlns="http://www.portalfiscal.inf.br/nfe">'
        f'<NFe><infNFe Id="NFe{chave_}" versao="4.00"><ide><mod>55</mod></ide></infNFe></NFe>'
        f"<protNFe><infProt><chNFe>{prot}</chNFe><cStat>100</cStat></infProt></protNFe></nfeProc>"
    ).encode()


def resposta_com_xml(chave_: str, xml: bytes, chave_corpo: str | None = None) -> httpx.Response:
    return resposta_ok(chave_corpo or chave_, xml_base64=base64.b64encode(xml).decode())


def responder_por_chave(mapa):
    return lambda req: mapa[json.loads(req.content)["chave"]]


def ler_resumo(pasta):
    with open(pasta / ARQUIVO_RESUMO, encoding="utf-8-sig", newline="") as arquivo:
        return {linha["chave"]: linha for linha in csv.DictReader(arquivo, delimiter=";")}


# Tamanho ------------------------------------------------------------------------------------
def test_resposta_grande_e_cortada(fabrica):
    c = chave()
    grande = httpx.Response(200, content=b"x" * 5000, headers={"content-type": "application/json"})
    api, _ = fabrica(grande, max_resposta_bytes=1000, tentativas=0)
    with pytest.raises(RespostaInesperada) as erro:
        api.consultar(c)
    assert erro.value.codigo == "resposta_muito_grande"


def test_resposta_grande_em_pedacos_sem_content_length(fabrica):
    c = chave()

    def pedacos():
        for _ in range(100):
            yield b"y" * 100

    api, _ = fabrica(lambda req: httpx.Response(200, content=pedacos()), max_resposta_bytes=1000, tentativas=0)
    with pytest.raises(RespostaInesperada, match="grande demais"):
        api.consultar(c)


def test_erro_textual_grande_vira_mensagem_curta(fabrica):
    c = chave()
    api, _ = fabrica(resposta_erro(422, "falha_geracao_pdf", "A" * 10_000), tentativas=0)
    with pytest.raises(Exception) as erro:
        api.consultar(c)
    assert len(erro.value.mensagem) <= 500


def test_lote_registra_resposta_grande_como_erro(fabrica, tmp_path, hoje):
    c = chave()
    grande = httpx.Response(200, content=b"z" * 5000)
    api, _ = fabrica(grande, max_resposta_bytes=1000, tentativas=0)
    r = consultar_lote(api, [c], tmp_path, hoje=hoje)
    assert r.contagem == {"erro": 1}
    assert ler_resumo(tmp_path)[c]["codigo"] == "resposta_muito_grande"


# Fórmula no resumo ---------------------------------------------------------------------------
@pytest.mark.parametrize("texto", ['=HIPERLINK("http://exemplo.invalid")', "+1+1", "-1+1", "@SOMA(A1)", "\t=1", " =1"])
def test_erro_com_formula_fica_literal_no_csv(fabrica, tmp_path, hoje, texto):
    c = chave()
    api, _ = fabrica(resposta_erro(422, "falha_geracao_pdf", texto), tentativas=0)
    consultar_lote(api, [c], tmp_path, hoje=hoje)
    linha = ler_resumo(tmp_path)[c]
    assert linha["mensagem"].startswith("'")
    assert linha["status"] == "erro"


def test_codigo_externo_com_formula_e_quebra_de_linha(fabrica, tmp_path, hoje):
    c = chave()
    resposta = httpx.Response(500, json={"error_code": "=cmd|' /C calc'!A0", "message": "linha1\nlinha2\r=2"})
    api, _ = fabrica(resposta, tentativas=0)
    consultar_lote(api, [c], tmp_path, hoje=hoje)
    linha = ler_resumo(tmp_path)[c]
    assert linha["codigo"].startswith("'=")
    assert "\n" not in linha["mensagem"] and "\r" not in linha["mensagem"]
    estado = json.loads((tmp_path / ARQUIVO_ESTADO).read_text(encoding="utf-8"))
    assert "\n" not in estado["itens"][c]["mensagem"]


# Chave divergente -----------------------------------------------------------------------------
def test_xml_valido_da_chave_pedida_conclui(fabrica, tmp_path, hoje):
    c = chave()
    api, _ = fabrica(resposta_com_xml(c, xml_da(c)))
    r = consultar_lote(api, [c], tmp_path, hoje=hoje)
    assert r.contagem == {"ok": 1}
    assert (tmp_path / hoje.strftime("%Y-%m") / f"{c}.xml").read_bytes() == xml_da(c)


def test_xml_de_outra_chave_nao_conclui_nem_grava(fabrica, tmp_path, hoje):
    c, outra = chave(numero=1), chave(numero=2)
    api, _ = fabrica(resposta_com_xml(c, xml_da(outra)))
    r = consultar_lote(api, [c], tmp_path, hoje=hoje)
    assert r.contagem == {"erro": 1}
    assert ler_resumo(tmp_path)[c]["codigo"] == "chave_divergente"
    assert not (tmp_path / hoje.strftime("%Y-%m") / f"{c}.pdf").exists()
    assert not (tmp_path / hoje.strftime("%Y-%m") / f"{c}.xml").exists()


def test_protocolo_de_outra_chave_e_divergente(fabrica):
    c, outra = chave(numero=1), chave(numero=2)
    api, _ = fabrica(resposta_com_xml(c, xml_da(c, protocolo=outra)))
    with pytest.raises(RespostaInesperada, match="outra chave"):
        api.consultar(c)


def test_campo_chave_divergente(fabrica):
    c, outra = chave(numero=1), chave(numero=2)
    api, _ = fabrica(resposta_com_xml(c, xml_da(c), chave_corpo=outra))
    with pytest.raises(RespostaInesperada) as erro:
        api.consultar(c)
    assert erro.value.codigo == "chave_divergente"


def test_xml_com_dtd_ou_malformado_e_recusado(fabrica):
    c = chave()
    bomba = b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY b "c">]><a>&b;</a>'
    for xml in (bomba, b"<nfeProc><NFe>", "<nfeProc/>".encode("utf-16")):
        api, _ = fabrica(resposta_com_xml(c, xml))
        with pytest.raises(RespostaInesperada) as erro:
            api.consultar(c)
        assert erro.value.codigo == "xml_invalido"


def test_xml_sem_chave_declarada_continua_aceito(fabrica):
    c = chave()
    api, _ = fabrica(resposta_ok(c))  # XML de teste sem Id nem protocolo
    assert api.consultar(c).pdf == PDF
    assert chaves_no_xml(b"<nfeProc><NFe/></nfeProc>") == set()

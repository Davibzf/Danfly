import httpx
import pytest
from conftest import PDF, XML, Servidor, chave, resposta_429, resposta_erro, resposta_ok

from danfly import ConsultaDanfe, __version__, cli


@pytest.fixture
def servidor(monkeypatch):
    estado = {"srv": Servidor(resposta_ok(chave()))}

    def falso(args):
        return ConsultaDanfe(transport=httpx.MockTransport(estado["srv"]), respeitar_limites=False, dormir=lambda s: None, tentativas=0)

    monkeypatch.setattr(cli, "_cliente", falso)

    def trocar(*respostas):
        estado["srv"] = Servidor(*respostas)
        return estado["srv"]

    return trocar


def test_versao(capsys):
    with pytest.raises(SystemExit) as saida:
        cli.main(["--version"])
    assert saida.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_validar(capsys):
    boa = chave()
    ruim = boa[:43] + str((int(boa[43]) + 1) % 10)
    assert cli.main(["validar", boa]) == 0
    saida = capsys.readouterr().out
    assert "NF-e" in saida and "Pode ser consultada" in saida
    assert cli.main(["validar", boa, ruim]) == 2
    assert cli.main(["validar", chave("2001")]) == 0
    assert "Não dá para consultar" in capsys.readouterr().out


def test_consultar(servidor, tmp_path, capsys):
    c = chave()
    servidor(resposta_ok(c))
    destino = tmp_path / "saida.pdf"
    assert cli.main(["consultar", c, "-o", str(destino), "--xml"]) == 0
    assert destino.read_bytes() == PDF
    assert destino.with_suffix(".xml").read_bytes() == XML
    assert "59/60" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("resposta", "codigo"),
    [
        (resposta_erro(404, "nao_encontrada"), 1),
        (resposta_erro(422, "falha_geracao_pdf"), 1),
        (resposta_429("cota_404_ip"), 3),
        (resposta_429("limite_minuto"), 3),
        (resposta_erro(400, "chave_invalida"), 2),
    ],
)
def test_codigos_de_saida(servidor, tmp_path, capsys, resposta, codigo):
    servidor(resposta)
    assert cli.main(["consultar", chave(), "-o", str(tmp_path / "x.pdf")]) == codigo
    assert capsys.readouterr().err


def test_chave_invalida_sai_com_2(capsys):
    assert cli.main(["consultar", "123"]) == 2


def test_danfe(servidor, tmp_path):
    xml = tmp_path / "nota.xml"
    xml.write_bytes(XML)
    servidor(resposta_ok(chave()))
    assert cli.main(["danfe", str(xml)]) == 0
    assert (tmp_path / "nota.pdf").read_bytes() == PDF


def test_etiqueta_e_simplificado(servidor, tmp_path):
    xml = tmp_path / "nota.xml"
    xml.write_bytes(XML)
    srv = servidor(httpx.Response(200, content=PDF, headers={"content-type": "application/pdf"}))
    assert cli.main(["etiqueta", str(xml), "--ocultar-cpf", "--colunas-produtos", "xProd,vProd"]) == 0
    assert (tmp_path / "nota-etiqueta.pdf").is_file()
    assert b'"colunasProdutos":["xProd","vProd"]' in srv.ultima.content
    assert cli.main(["simplificado", str(xml)]) == 0
    assert (tmp_path / "nota-simplificado.pdf").is_file()
    assert cli.main(["etiqueta", str(xml), "--colunas-produtos", "preco"]) == 2


def test_etiquetas_divide_em_paginas(servidor, tmp_path):
    xmls = []
    for n in range(25):
        p = tmp_path / f"n{n}.xml"
        p.write_bytes(XML)
        xmls.append(str(p))
    servidor(httpx.Response(200, text="<html></html>", headers={"content-type": "text/html"}))
    saida = tmp_path / "out" / "etq.html"
    assert cli.main(["etiquetas", *xmls, "-o", str(saida), "--colunas", "2"]) == 0
    assert (tmp_path / "out" / "etq-1.html").is_file() and (tmp_path / "out" / "etq-2.html").is_file()


def test_lote(servidor, tmp_path, capsys):
    a = chave(numero=1)
    lista = tmp_path / "chaves.txt"
    lista.write_text(f"{a}\n{chave('2001', numero=2)}\n", encoding="utf-8")
    servidor(resposta_ok(a))
    assert cli.main(["lote", str(lista), "-p", str(tmp_path / "saida")]) == 0
    saida = capsys.readouterr().out
    assert "fora_da_janela: 1" in saida and "ok: 1" in saida


def test_lote_interrompido_sai_com_3(servidor, tmp_path):
    lista = tmp_path / "chaves.txt"
    lista.write_text("\n".join(chave(numero=n) for n in range(1, 4)), encoding="utf-8")
    servidor(resposta_429("cota_404_ip"))
    assert cli.main(["lote", str(lista), "-p", str(tmp_path / "s")]) == 3


def test_limites(capsys):
    assert cli.main(["limites"]) == 0
    saida = capsys.readouterr().out
    assert "60 requisições por minuto" in saida and "Janela da consulta" in saida

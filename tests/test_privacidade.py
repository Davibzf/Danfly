"""O que vai para a API e o que aparece em diagnósticos (D-01)."""

import httpx
import pytest
from conftest import PDF, XML, Servidor, chave, resposta_erro, resposta_ok

from danfly import ConsultaDanfe, NaoEncontrada, cli
from danfly.privacidade import mascarar_chave, mascarar_texto

SEGREDO = "chave-api-ficticia-0123456789"


def _cliente(servidor, **kwargs):
    return ConsultaDanfe(transport=httpx.MockTransport(servidor), respeitar_limites=False, dormir=lambda s: None, tentativas=0, **kwargs)


def test_consultar_envia_so_chave_e_formato():
    c = chave()
    srv = Servidor(resposta_ok(c))
    with _cliente(srv) as api:
        api.consultar(c)
    req = srv.ultima
    assert srv.json() == {"chave": c, "format": "json"}
    assert "x-api-key" not in req.headers and "authorization" not in req.headers
    assert not req.url.query


def test_danfe_envia_so_o_xml_e_o_formato(tmp_path):
    arquivo = tmp_path / "nota.xml"
    arquivo.write_bytes(XML)
    srv = Servidor(resposta_ok(chave()))
    with _cliente(srv) as api:
        api.danfe(arquivo)
    corpo = srv.ultima.content
    assert XML in corpo
    assert corpo.count(b'; name="') == 2  # campo "format" e arquivo "xml"
    assert b'name="format"' in corpo and b'name="xml"' in corpo
    assert str(tmp_path).encode() not in corpo  # só o nome do arquivo, não o caminho


def test_api_key_vai_so_no_cabecalho_e_some_dos_erros():
    c = chave()
    eco = f"Chave {SEGREDO} sem acesso à nota {c}, destinatário CPF 123.456.789-09"
    srv = Servidor(resposta_erro(404, "nao_encontrada", eco, detalhe=f"cnpj 11.222.333/0001-81 {SEGREDO}"))
    with _cliente(srv, api_key=SEGREDO) as api, pytest.raises(NaoEncontrada) as erro:
        api.consultar(c)
    assert srv.ultima.headers["x-api-key"] == SEGREDO
    assert SEGREDO.encode() not in srv.ultima.content
    texto = f"{erro.value} {erro.value.mensagem} {erro.value.extra} {api!r}"
    assert SEGREDO not in texto
    assert c not in texto and mascarar_chave(c) in texto
    assert "123.456.789-09" not in texto and "11.222.333/0001-81" not in texto


def test_repr_nao_mostra_a_chave():
    with ConsultaDanfe(api_key=SEGREDO) as api:
        assert SEGREDO not in repr(api)
        assert "configurada" in repr(api)


def test_mascarar_texto_preserva_o_resto():
    assert mascarar_texto("Erro sem mensagem.") == "Erro sem mensagem."
    assert mascarar_texto("protocolo 135260000123456") == "protocolo 135260000123456"
    assert mascarar_texto("CODIGO_DE_ERRO_GRANDE") == "CODIGO_DE_ERRO_GRANDE"
    assert mascarar_texto("CNPJ 11222333000181") == "CNPJ 11***81"


@pytest.fixture
def servidor_cli(monkeypatch):
    usado = {}

    def falso(args):
        usado["api_key"] = cli._api_key(args)
        srv = Servidor(resposta_erro(404, "nao_encontrada", f"nada para {SEGREDO}"))
        usado["srv"] = srv
        return _cliente(srv, api_key=usado["api_key"])

    monkeypatch.setattr(cli, "_cliente", falso)
    return usado


def test_cli_le_a_chave_da_variavel_de_ambiente(servidor_cli, monkeypatch, capsys):
    monkeypatch.setenv(cli.VARIAVEL_API_KEY, SEGREDO)
    assert cli.main(["consultar", chave()]) == 1
    assert servidor_cli["api_key"] == SEGREDO
    saida = capsys.readouterr()
    assert SEGREDO not in saida.out + saida.err
    assert "Aviso" not in saida.err


def test_cli_pede_a_chave_sem_eco(servidor_cli, monkeypatch, capsys):
    monkeypatch.delenv(cli.VARIAVEL_API_KEY, raising=False)
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: SEGREDO)
    assert cli.main(["--pedir-api-key", "consultar", chave()]) == 1
    assert servidor_cli["api_key"] == SEGREDO
    assert SEGREDO not in capsys.readouterr().err


def test_cli_argumento_continua_valendo_com_aviso(servidor_cli, monkeypatch, capsys):
    monkeypatch.delenv(cli.VARIAVEL_API_KEY, raising=False)
    assert cli.main(["--api-key", SEGREDO, "consultar", chave()]) == 1
    assert servidor_cli["api_key"] == SEGREDO
    erro = capsys.readouterr().err
    assert "desaconselhado" in cli.criar_parser().format_help() or "Prefira" in erro
    assert "Aviso: --api-key" in erro
    assert SEGREDO not in erro


def test_cli_sem_chave(servidor_cli, monkeypatch):
    monkeypatch.delenv(cli.VARIAVEL_API_KEY, raising=False)
    cli.main(["consultar", chave()])
    assert servidor_cli["api_key"] is None
    assert "x-api-key" not in servidor_cli["srv"].ultima.headers


def test_cli_validar_nao_usa_rede(monkeypatch):
    monkeypatch.setattr(cli, "_cliente", lambda args: pytest.fail("validar não deveria abrir conexão"))
    assert cli.main(["validar", chave()]) == 0


def test_pdf_constante_de_teste():
    assert PDF.startswith(b"%PDF-")

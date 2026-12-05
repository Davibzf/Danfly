import base64
import json

import httpx
import pytest
from conftest import PDF, XML, chave, resposta_429, resposta_erro, resposta_ok

from danfly import (
    ArquivoMuitoGrande,
    ChaveInvalidaLocal,
    ConsultaDanfeError,
    Cota404CNPJ,
    Cota404IP,
    Documento,
    ErroDeRede,
    ErroInterno,
    ErroValidacao,
    FalhaGeracao,
    ForaDaJanela,
    LimiteExcedido,
    LimitePorMinuto,
    MultiplasChaves,
    NaoEncontrada,
    NotaPendente,
    OpcoesEtiqueta,
    RespostaInesperada,
    ServicoIndisponivel,
    __version__,
)


# consultar ----------------------------------------------------------------------------------
def test_consultar_ok(fabrica):
    c = chave()
    api, srv = fabrica(resposta_ok(c))
    doc = api.consultar(c)
    assert isinstance(doc, Documento)
    assert doc.pdf == PDF and doc.xml == XML and doc.chave == c and doc.tipo == "nfe"
    assert doc.limite.restantes == 59 and doc.limite.limite == 60
    req = srv.ultima
    assert req.url.path == "/api/v1/consulta"
    assert srv.json() == {"chave": c, "format": "json"}
    assert req.headers["user-agent"] == f"danfly/{__version__} (+https://github.com/Davibzf/Danfly)"
    assert "x-api-key" not in req.headers


def test_consultar_pdf_cru(fabrica):
    c = chave()
    pdf = httpx.Response(200, content=PDF, headers={"content-type": "application/pdf"})
    api, srv = fabrica(pdf)
    doc = api.consultar(c, formato="pdf")
    assert doc.pdf == PDF and doc.xml is None and doc.chave == c
    assert srv.ultima.headers["accept"] == "application/pdf"
    assert srv.json()["format"] == "pdf"


def test_consultar_normaliza_a_chave(fabrica):
    c = chave()
    api, srv = fabrica(resposta_ok(c))
    api.consultar(" ".join(c[i : i + 4] for i in range(0, 44, 4)))
    assert srv.json()["chave"] == c


def test_validacao_local_nao_gasta_requisicao(fabrica):
    api, srv = fabrica(resposta_ok(chave()))
    with pytest.raises(ChaveInvalidaLocal):
        api.consultar("123")
    with pytest.raises(ForaDaJanela) as erro:
        api.consultar(chave("2001"))
    assert erro.value.local
    with pytest.raises(ChaveInvalidaLocal) as erro:
        api.consultar(chave(modelo="57"))
    assert erro.value.codigo == "tipo_nao_suportado"
    assert srv.requisicoes == []


def test_sem_validacao_local_a_api_decide(fabrica):
    api, srv = fabrica(
        resposta_erro(400, "data_fora_da_janela", "Fora.", data_emissao="04/2026", janela_atual="11/2026 ou 12/2026"),
        validar_localmente=False,
    )
    with pytest.raises(ForaDaJanela) as erro:
        api.consultar(chave("2604"))
    assert not erro.value.local
    assert erro.value.status_http == 400
    assert erro.value.data_emissao == "04/2026"
    assert erro.value.janela_atual == "11/2026 ou 12/2026"
    assert len(srv.requisicoes) == 1


def test_somente_cache_exige_api_key(fabrica):
    api, _ = fabrica(resposta_ok(chave()))
    with pytest.raises(ErroValidacao):
        api.consultar(chave(), somente_cache=True)
    c = chave()
    api, srv = fabrica(resposta_ok(c), api_key="legada")
    api.consultar(c, somente_cache=True)
    assert srv.json()["cache_only"] is True
    assert srv.ultima.headers["x-api-key"] == "legada"


@pytest.mark.parametrize(
    ("status", "codigo", "classe"),
    [
        (400, "chave_invalida", ErroValidacao),
        (400, "dv_invalido", ErroValidacao),
        (400, "tipo_nao_suportado", ErroValidacao),
        (404, "nao_encontrada", NaoEncontrada),
        (413, "arquivo_muito_grande", ArquivoMuitoGrande),
        (413, "limite_arquivos", ArquivoMuitoGrande),
        (422, "falha_geracao_pdf", FalhaGeracao),
        (422, "xml_recovery_falhou", FalhaGeracao),
        (422, "pdf_corrompido", FalhaGeracao),
        (500, "pdf_vazio", FalhaGeracao),
        (500, "falha_geracao_html", FalhaGeracao),
        (500, "erro_interno", ErroInterno),
        (503, "cota_serpro_servico", ServicoIndisponivel),
        (418, "codigo_novo", ErroValidacao),
        (502, "codigo_novo", ErroInterno),
    ],
)
def test_mapa_de_erros(fabrica, status, codigo, classe):
    api, _ = fabrica(resposta_erro(status, codigo, "Mensagem da API."), tentativas=0)
    with pytest.raises(classe) as erro:
        api.consultar(chave())
    assert erro.value.codigo == codigo
    assert erro.value.mensagem == "Mensagem da API."
    assert erro.value.status_http == status


def test_codigo_vem_do_cabecalho_mesmo_sem_json(fabrica):
    api, _ = fabrica(httpx.Response(404, text="Not found", headers={"X-Error-Code": "nao_encontrada"}))
    with pytest.raises(NaoEncontrada):
        api.consultar(chave())


def test_pendente_202(fabrica):
    api, srv = fabrica(httpx.Response(202, json={"status": "pendente", "message": "Contingência."}))
    with pytest.raises(NotaPendente) as erro:
        api.consultar(chave())
    assert erro.value.codigo == "pendente"
    assert len(srv.requisicoes) == 1


# limites ------------------------------------------------------------------------------------
def test_limite_minuto_espera_retry_after_e_repete(fabrica, esperas):
    c = chave()
    api, srv = fabrica(resposta_429("limite_minuto", 7), resposta_ok(c))
    assert api.consultar(c).chave == c
    assert len(srv.requisicoes) == 2
    assert esperas == [7]


def test_limite_minuto_sem_limitador(fabrica, esperas):
    c = chave()
    api, _ = fabrica(resposta_429("limite_minuto", 90), resposta_ok(c), limitador=None, respeitar_limites=False)
    api.limitador = None
    api.consultar(c)
    assert esperas == [60]  # nunca mais que a janela de 60 s


def test_limite_minuto_esgota_tentativas(fabrica):
    api, srv = fabrica(resposta_429("limite_minuto", 1), tentativas=2)
    with pytest.raises(LimitePorMinuto) as erro:
        api.consultar(chave())
    assert erro.value.retry_after == 1
    assert len(srv.requisicoes) == 3


@pytest.mark.parametrize(("motivo", "classe"), [("cota_404_ip", Cota404IP), ("cota_404_cnpj", Cota404CNPJ)])
def test_cotas_404_nunca_repetem(fabrica, motivo, classe):
    api, srv = fabrica(resposta_429(motivo, 3600))
    with pytest.raises(classe) as erro:
        api.consultar(chave())
    assert isinstance(erro.value, LimiteExcedido)
    assert erro.value.codigo == motivo
    assert erro.value.retry_after == 3600
    assert len(srv.requisicoes) == 1


def test_503_espera_crescente(fabrica, esperas):
    c = chave()
    indisponivel = resposta_erro(503, "servico_indisponivel")
    api, srv = fabrica(indisponivel, indisponivel, indisponivel, resposta_ok(c), tentativas=3)
    api.consultar(c)
    assert esperas == [1, 2, 4]
    assert len(srv.requisicoes) == 4


def test_503_respeita_retry_after(fabrica, esperas):
    c = chave()
    r = httpx.Response(503, json={"error": "servico_indisponivel", "message": "x"}, headers={"Retry-After": "30"})
    api, _ = fabrica(r, resposta_ok(c))
    api.consultar(c)
    assert esperas == [30]


def test_cota_serpro_nao_repete(fabrica):
    api, srv = fabrica(resposta_erro(503, "cota_serpro_servico"))
    with pytest.raises(ServicoIndisponivel):
        api.consultar(chave())
    assert len(srv.requisicoes) == 1


def test_422_nao_repete(fabrica):
    api, srv = fabrica(resposta_erro(422, "falha_geracao_pdf"))
    with pytest.raises(FalhaGeracao):
        api.consultar(chave())
    assert len(srv.requisicoes) == 1


def test_falha_de_rede_repete_e_depois_desiste(fabrica, esperas):
    falha = httpx.ConnectError("sem rede")
    api, srv = fabrica(falha, falha, falha, tentativas=2)
    with pytest.raises(ErroDeRede):
        api.consultar(chave())
    assert esperas == [1, 2]
    assert len(srv.requisicoes) == 3


def test_limitador_recebe_restantes_zero(fabrica, esperas):
    c = chave()
    cheia = resposta_ok(c)
    cheia.headers["RateLimit"] = "limit=60, remaining=0, reset=42"
    api, _ = fabrica(cheia, resposta_ok(c))
    api.consultar(c)
    api.consultar(c)
    assert esperas == [42]


def test_com_api_key_nao_limita_localmente(fabrica, esperas):
    c = chave()
    cheia = resposta_ok(c)
    cheia.headers["RateLimit"] = "limit=60, remaining=0, reset=42"
    api, _ = fabrica(cheia, api_key="legada")
    api.consultar(c)
    api.consultar(c)
    assert esperas == []


# respostas estranhas ------------------------------------------------------------------------
def test_json_sem_pdf_valido(fabrica):
    c = chave()
    corpo = {"status": "ok", "chave": c, "pdf_base64": base64.b64encode(b"nao e pdf").decode()}
    api, _ = fabrica(httpx.Response(200, json=corpo))
    with pytest.raises(RespostaInesperada):
        api.consultar(c)


def test_resposta_html_inesperada(fabrica):
    api, _ = fabrica(httpx.Response(200, text="<html>manutenção</html>", headers={"content-type": "text/html"}))
    with pytest.raises(RespostaInesperada):
        api.consultar(chave())


def test_todas_as_excecoes_herdam_da_base():
    for classe in (ErroValidacao, NaoEncontrada, LimiteExcedido, FalhaGeracao, ServicoIndisponivel, ErroDeRede, RespostaInesperada):
        assert issubclass(classe, ConsultaDanfeError)


# danfe por XML ------------------------------------------------------------------------------
def test_danfe_multipart(fabrica, tmp_path):
    arquivo = tmp_path / "nota.xml"
    arquivo.write_bytes(XML)
    api, srv = fabrica(resposta_ok(chave()))
    doc = api.danfe(arquivo, tipo="nfe")
    assert doc.pdf == PDF
    req = srv.ultima
    assert req.url.path == "/api/v1/danfe"
    assert req.headers["content-type"].startswith("multipart/form-data")
    assert b'name="xml"; filename="nota.xml"' in req.content
    assert b'name="tipo"' in req.content and b"nfe" in req.content
    assert XML in req.content


def test_danfe_aceita_texto_e_bytes(fabrica):
    api, srv = fabrica(resposta_ok(chave()))
    api.danfe(XML.decode())
    api.danfe(XML)
    assert all(XML in r.content for r in srv.requisicoes)


def test_danfe_recuperacao(fabrica):
    corpo = {
        "status": "ok",
        "tipo": "nfe",
        "pdf_base64": base64.b64encode(PDF).decode(),
        "xml": "<nfeProc/>",
        "recovery": True,
        "info": "Chave extraída do arquivo.",
    }
    headers = {"X-XML-Recovery": "chave-extraida", "X-Chave-Recuperada": "x"}
    api, _ = fabrica(httpx.Response(200, json=corpo, headers=headers))
    doc = api.danfe(XML)
    assert doc.recuperado and doc.info == "Chave extraída do arquivo." and doc.xml == b"<nfeProc/>"


def test_danfe_envelope_sefaz(fabrica):
    api, _ = fabrica(resposta_ok(chave(), aviso="Envelope da SEFAZ.", envelope_origem="retConsSitNFe"))
    doc = api.danfe(XML)
    assert doc.aviso == "Envelope da SEFAZ." and doc.envelope_origem == "retConsSitNFe"


def test_danfe_multiplas_chaves(fabrica):
    corpo = {"status": "multiplas_chaves", "message": "Lista de chaves.", "chaves": [chave(numero=1), chave(numero=2)], "ignoradas": 3}
    api, _ = fabrica(httpx.Response(200, json=corpo))
    resultado = api.danfe(b"chaves\n...")
    assert isinstance(resultado, MultiplasChaves)
    assert len(resultado.chaves) == 2 and resultado.ignoradas == 3


def test_danfe_validacoes_locais(fabrica, tmp_path):
    api, srv = fabrica(resposta_ok(chave()))
    with pytest.raises(ErroValidacao) as erro:
        api.danfe(b"   ")
    assert erro.value.codigo == "xml_vazio"
    with pytest.raises(ArquivoMuitoGrande):
        api.danfe(b"<x>" + b"a" * (5 * 1024 * 1024) + b"</x>")
    with pytest.raises(ErroValidacao) as erro:
        api.danfe(tmp_path / "nao-existe.xml")
    assert erro.value.codigo == "xml_obrigatorio"
    with pytest.raises(ValueError):
        api.danfe(XML, tipo="boleto")
    assert srv.requisicoes == []


# etiquetas ----------------------------------------------------------------------------------
def test_etiqueta_com_opcoes(fabrica):
    pdf = httpx.Response(200, content=PDF, headers={"content-type": "application/pdf"})
    api, srv = fabrica(pdf)
    opcoes = OpcoesEtiqueta(ocultar_cpf_destinatario=True, colunas_produtos=["xProd", "qCom", "vProd"], mostrar_total=False)
    assert api.etiqueta(XML, opcoes) == PDF
    req = srv.ultima
    assert req.url.path == "/api/v1/danfe/etiqueta"
    esperado = json.dumps(
        {"ocultarCpfDestinatario": True, "colunasProdutos": ["xProd", "qCom", "vProd"], "mostrarTotal": False}, separators=(",", ":")
    )
    assert esperado.encode() in req.content


def test_simplificado_sem_opcoes_nao_manda_campo(fabrica):
    pdf = httpx.Response(200, content=PDF, headers={"content-type": "application/pdf"})
    api, srv = fabrica(pdf)
    assert api.simplificado(XML) == PDF
    assert srv.ultima.url.path == "/api/v1/danfe/simplificado"
    assert b'name="opcoes"' not in srv.ultima.content


def test_etiqueta_que_nao_e_pdf(fabrica):
    api, _ = fabrica(httpx.Response(200, json={"ok": True}))
    with pytest.raises(RespostaInesperada):
        api.etiqueta(XML)


@pytest.mark.parametrize(
    "opcoes",
    [
        OpcoesEtiqueta(colunas_produtos=[]),
        OpcoesEtiqueta(colunas_produtos=["cProd", "xProd", "NCM", "CFOP", "uCom", "qCom"]),
        OpcoesEtiqueta(colunas_produtos=["preco"]),
        OpcoesEtiqueta(colunas=2),  # colunas só no HTML
    ],
)
def test_opcoes_invalidas_sao_barradas(fabrica, opcoes):
    api, srv = fabrica(httpx.Response(200, content=PDF))
    with pytest.raises(ErroValidacao) as erro:
        api.etiqueta(XML, opcoes)
    assert erro.value.codigo == "opcoes_invalidas"
    assert srv.requisicoes == []


def test_etiquetas_html(fabrica):
    html = httpx.Response(200, text="<!doctype html><title>x</title>", headers={"content-type": "text/html; charset=utf-8"})
    api, srv = fabrica(html)
    pagina = api.etiquetas_html([XML, XML, XML], OpcoesEtiqueta(colunas=3))
    assert pagina.startswith("<!doctype html>")
    req = srv.ultima
    assert req.url.path == "/api/v1/danfe/etiqueta-html"
    assert req.content.count(b'name="xml"') == 3
    assert b'"colunas":3' in req.content
    with pytest.raises(ErroValidacao):
        api.etiquetas_html([XML], OpcoesEtiqueta(colunas=4))


def test_etiquetas_html_limite_de_20(fabrica):
    html = httpx.Response(200, text="<html></html>", headers={"content-type": "text/html"})
    api, srv = fabrica(html)
    with pytest.raises(ArquivoMuitoGrande) as erro:
        api.etiquetas_html([XML] * 21)
    assert erro.value.codigo == "limite_arquivos"
    with pytest.raises(ArquivoMuitoGrande):
        api.etiquetas_html([])
    assert srv.requisicoes == []
    paginas = api.etiquetas_html_em_lotes([XML] * 45)
    assert len(paginas) == 3
    assert [r.content.count(b'name="xml"') for r in srv.requisicoes] == [20, 20, 5]

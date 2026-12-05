import csv
import json

from conftest import chave, resposta_429, resposta_erro, resposta_ok

from danfly.lote import ARQUIVO_ESTADO, ARQUIVO_RESUMO, consultar_lote, triar


def responder_por_chave(mapa):
    def responder(req):
        return mapa[json.loads(req.content)["chave"]]

    return responder


def test_triagem(hoje):
    ok = chave(numero=1)
    velha = chave("2001", numero=2)
    cte = chave(modelo="57", numero=3)
    ruim = ok[:43] + str((int(ok[43]) + 1) % 10)
    t = triar([ok, velha, cte, ruim, "lixo"], hoje)
    assert t.consultaveis == [ok]
    assert t.fora_da_janela == [velha]
    assert t.modelo_nao_suportado == [cte]
    assert t.dv_invalido == [ruim]


def test_lote_salva_por_competencia_e_resume(fabrica, tmp_path, hoje):
    a, b, c = chave(numero=1), chave(numero=2), chave(numero=3)
    velha = chave("2001", numero=9)
    mapa = {a: resposta_ok(a), b: resposta_erro(404, "nao_encontrada"), c: resposta_erro(202, "pendente")}
    api, srv = fabrica(responder_por_chave(mapa))
    vistos = []
    r = consultar_lote(api, [a, b, c, velha], tmp_path, progresso=lambda i, t, ch, st: vistos.append((i, t, st)), hoje=hoje)
    competencia = hoje.strftime("%Y-%m")
    assert (tmp_path / competencia / f"{a}.pdf").is_file()
    assert (tmp_path / competencia / f"{a}.xml").is_file()
    assert r.contagem == {"ok": 1, "nao_encontrada": 1, "pendente": 1, "fora_da_janela": 1}
    assert r.respostas_404 == 1 and r.interrompido is None
    assert vistos == [(1, 3, "ok"), (2, 3, "nao_encontrada"), (3, 3, "pendente")]
    assert len(srv.requisicoes) == 3

    # retomar: só a pendente é consultada de novo (404 e ok não gastam requisição)
    mapa[c] = resposta_ok(c)
    r = consultar_lote(api, [a, b, c, velha], tmp_path, hoje=hoje)
    assert len(srv.requisicoes) == 4
    assert r.contagem["ok"] == 2

    estado = json.loads((tmp_path / ARQUIVO_ESTADO).read_text(encoding="utf-8"))
    assert estado["itens"][a]["arquivo"] == f"{competencia}/{a}.pdf"
    with (tmp_path / ARQUIVO_RESUMO).open(encoding="utf-8-sig") as f:
        linhas = list(csv.reader(f, delimiter=";"))
    assert linhas[0][:3] == ["chave", "status", "codigo"]
    assert len(linhas) == 5


def test_repetir_404(fabrica, tmp_path, hoje):
    a = chave(numero=1)
    api, srv = fabrica(resposta_erro(404, "nao_encontrada"))
    consultar_lote(api, [a], tmp_path, hoje=hoje)
    consultar_lote(api, [a], tmp_path, hoje=hoje)
    assert len(srv.requisicoes) == 1
    consultar_lote(api, [a], tmp_path, repetir_404=True, hoje=hoje)
    assert len(srv.requisicoes) == 2


def test_cota_404_ip_para_o_lote(fabrica, tmp_path, hoje):
    chaves = [chave(numero=n) for n in range(1, 5)]
    api, srv = fabrica(resposta_429("cota_404_ip", 3600))
    r = consultar_lote(api, chaves, tmp_path, hoje=hoje)
    assert len(srv.requisicoes) == 1
    assert "amanhã" in r.interrompido


def test_cota_404_cnpj_pula_o_emitente(fabrica, tmp_path, hoje):
    x1, x2 = chave(cnpj="11222333000181", numero=1), chave(cnpj="11222333000181", numero=2)
    y1 = chave(cnpj="99888777000166", numero=3)
    mapa = {x1: resposta_429("cota_404_cnpj", 3600), x2: resposta_ok(x2), y1: resposta_ok(y1)}
    api, srv = fabrica(responder_por_chave(mapa))
    r = consultar_lote(api, [x1, x2, y1], tmp_path, hoje=hoje)
    assert [json.loads(q.content)["chave"] for q in srv.requisicoes] == [x1, y1]
    assert r.contagem == {"cnpj_bloqueado": 2, "ok": 1}


def test_max_404_protege_a_cota(fabrica, tmp_path, hoje):
    chaves = [chave(numero=n) for n in range(1, 6)]
    api, srv = fabrica(resposta_erro(404, "nao_encontrada"))
    r = consultar_lote(api, chaves, tmp_path, max_404=2, hoje=hoje)
    assert len(srv.requisicoes) == 2
    assert r.interrompido and "404" in r.interrompido


def test_erro_generico_nao_para_o_lote(fabrica, tmp_path, hoje):
    a, b = chave(numero=1), chave(numero=2)
    mapa = {a: resposta_erro(422, "falha_geracao_pdf"), b: resposta_ok(b)}
    api, _ = fabrica(responder_por_chave(mapa))
    r = consultar_lote(api, [a, b], tmp_path, hoje=hoje)
    assert r.contagem == {"erro": 1, "ok": 1}


def test_estado_corrompido_recomeca(fabrica, tmp_path, hoje):
    (tmp_path / ARQUIVO_ESTADO).write_text("{nao é json", encoding="utf-8")
    a = chave(numero=1)
    api, _ = fabrica(resposta_ok(a))
    assert consultar_lote(api, [a], tmp_path, hoje=hoje).contagem == {"ok": 1}

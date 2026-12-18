"""Linha de comando ``danfly``.

Códigos de saída:
  0  tudo certo
  1  a API recusou ou falhou (nota não encontrada, pendente, erro de geração...)
  2  uso errado ou entrada inválida (chave, arquivo, opções)
  3  limite ou cota atingido (tente mais tarde)
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .chave import Chave, meses_da_janela
from .cliente import URL_BASE, ConsultaDanfe
from .erros import ConsultaDanfeError, ErroValidacao, LimiteExcedido
from .limites import TABELA
from .lote import ARQUIVO_RESUMO, MAX_404_PADRAO, consultar_lote, ler_linhas
from .modelos import COLUNAS_PRODUTOS, TIPOS_UPLOAD, Documento, MultiplasChaves, OpcoesEtiqueta
from .privacidade import mascarar_texto

SAIDA_OK = 0
SAIDA_API = 1
SAIDA_USO = 2
SAIDA_LIMITE = 3

VARIAVEL_API_KEY = "DANFLY_API_KEY"
AVISO_API_KEY_ARGUMENTO = (
    "Aviso: --api-key fica no histórico do shell e na lista de processos. "
    f"Prefira a variável de ambiente {VARIAVEL_API_KEY} ou --pedir-api-key."
)


def _api_key(args: argparse.Namespace) -> str | None:
    """X-Api-Key legada: argumento (desaconselhado), digitada sem eco ou da variável de ambiente."""
    if getattr(args, "api_key", None):
        print(AVISO_API_KEY_ARGUMENTO, file=sys.stderr)
        return args.api_key
    if getattr(args, "pedir_api_key", False):
        return getpass.getpass("X-Api-Key (não aparece na tela): ").strip() or None
    return os.environ.get(VARIAVEL_API_KEY, "").strip() or None


def _cliente(args: argparse.Namespace) -> ConsultaDanfe:
    return ConsultaDanfe(url_base=args.url, timeout=args.timeout, api_key=_api_key(args))


def _opcoes(args: argparse.Namespace, *, html: bool = False) -> OpcoesEtiqueta:
    colunas = [c.strip() for c in args.colunas_produtos.split(",")] if args.colunas_produtos else None
    return OpcoesEtiqueta(
        mostrar_emitente_destinatario=False if args.sem_emitente else None,
        ocultar_cpf_destinatario=True if args.ocultar_cpf else None,
        mostrar_produtos=False if args.sem_produtos else None,
        colunas_produtos=colunas,
        mostrar_total=False if args.sem_total else None,
        mostrar_inf_cpl=True if args.inf_cpl else None,
        colunas=getattr(args, "colunas", None) if html else None,
    )


def _escrever(caminho: Path, conteudo: bytes | str) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(conteudo, str):
        caminho.write_text(conteudo, encoding="utf-8")
    else:
        caminho.write_bytes(conteudo)
    print(f"Salvo: {caminho}")


def _mostrar_documento(doc: Documento, saida: Path, salvar_xml: bool) -> None:
    _escrever(saida, doc.pdf)
    if salvar_xml and doc.xml:
        _escrever(saida.with_suffix(".xml"), doc.xml)
    if doc.recuperado:
        print(f"Aviso: XML recuperado pela API. {doc.info or ''}".strip())
    if doc.aviso:
        print(f"Aviso: {doc.aviso}")
    if doc.limite and doc.limite.restantes is not None:
        print(f"Requisições restantes neste minuto: {doc.limite.restantes}/{doc.limite.limite}")


# Comandos ---------------------------------------------------------------------------------
def cmd_validar(args: argparse.Namespace) -> int:
    codigo = SAIDA_OK
    for texto in args.chaves:
        try:
            chave = Chave.de(texto)
        except ErroValidacao as erro:
            print(f"✗ {texto}: {erro.mensagem}")
            codigo = SAIDA_USO
            continue
        print(f"✓ {chave}")
        numero = int(chave.numero) if chave.numero.isdigit() else chave.numero
        print(f"  {chave.nome_modelo} · UF {chave.uf} · {chave.mes:02d}/{chave.ano} · emitente {chave.cnpj}", end="")
        print(f" · série {chave.serie} · número {numero}")
        try:
            chave.checar_consulta()
            print("  Pode ser consultada por chave agora.")
        except ErroValidacao as erro:
            print(f"  Não dá para consultar por chave: {erro.mensagem}")
    return codigo


def cmd_consultar(args: argparse.Namespace) -> int:
    with _cliente(args) as api:
        doc = api.consultar(args.chave, somente_cache=args.somente_cache)
    chave = Chave.de(args.chave).valor
    _mostrar_documento(doc, Path(args.saida or f"{chave}.pdf"), args.xml)
    return SAIDA_OK


def cmd_danfe(args: argparse.Namespace) -> int:
    arquivo = Path(args.xml)
    with _cliente(args) as api:
        resultado = api.danfe(arquivo, tipo=args.tipo)
    if isinstance(resultado, MultiplasChaves):
        print(resultado.mensagem or "O arquivo tem uma lista de chaves, não um XML.")
        for chave in resultado.chaves:
            print(chave)
        if resultado.ignoradas:
            print(f"{resultado.ignoradas} chave(s) ignorada(s).")
        print("Use 'danfly lote' para consultar as chaves.")
        return SAIDA_OK
    _mostrar_documento(resultado, Path(args.saida or arquivo.with_suffix(".pdf")), salvar_xml=False)
    return SAIDA_OK


def cmd_etiqueta(args: argparse.Namespace) -> int:
    arquivo = Path(args.xml)
    with _cliente(args) as api:
        pdf = api.etiqueta(arquivo, _opcoes(args)) if args.comando == "etiqueta" else api.simplificado(arquivo, _opcoes(args))
    sufixo = "-etiqueta.pdf" if args.comando == "etiqueta" else "-simplificado.pdf"
    _escrever(Path(args.saida or arquivo.with_name(arquivo.stem + sufixo)), pdf)
    return SAIDA_OK


def cmd_etiquetas(args: argparse.Namespace) -> int:
    arquivos = [Path(p) for p in args.xmls]
    with _cliente(args) as api:
        paginas = api.etiquetas_html_em_lotes(arquivos, _opcoes(args, html=True))
    saida = Path(args.saida)
    for numero, html in enumerate(paginas, start=1):
        destino = saida if len(paginas) == 1 else saida.with_name(f"{saida.stem}-{numero}{saida.suffix or '.html'}")
        _escrever(destino, html)
    return SAIDA_OK


def cmd_lote(args: argparse.Namespace) -> int:
    linhas = ler_linhas(args.arquivo)

    def progresso(indice: int, total: int, chave: str, status: str) -> None:
        print(f"[{indice}/{total}] {chave} {status}")

    with _cliente(args) as api:
        resultado = consultar_lote(
            api, linhas, args.pasta, salvar_xml=not args.sem_xml, max_404=args.max_404, repetir_404=args.repetir_404, progresso=progresso
        )
    print()
    for status, quantidade in sorted(resultado.contagem.items()):
        print(f"{status:>22}: {quantidade}")
    print(f"Resumo: {Path(args.pasta) / ARQUIVO_RESUMO}")
    if resultado.interrompido:
        print(resultado.interrompido)
        return SAIDA_LIMITE
    return SAIDA_OK


def cmd_limites(_: argparse.Namespace) -> int:
    janela = " e ".join(f"{mes:02d}/{ano}" for ano, mes in meses_da_janela())
    print(f"Janela da consulta por chave hoje: {janela}\n")
    largura = max(len(endpoint) for endpoint, _ in TABELA)
    for endpoint, regra in TABELA:
        print(f"{endpoint:<{largura}}  {regra}")
    print("\nDetalhes: https://github.com/Davibzf/Danfly/blob/main/docs/LIMITES.md")
    return SAIDA_OK


# Parser -----------------------------------------------------------------------------------
def _opcoes_etiqueta(parser: argparse.ArgumentParser) -> None:
    grupo = parser.add_argument_group("opções da etiqueta")
    grupo.add_argument("--sem-emitente", action="store_true", help="não mostrar emitente e destinatário")
    grupo.add_argument("--ocultar-cpf", action="store_true", help="mascarar o CPF do destinatário")
    grupo.add_argument("--sem-produtos", action="store_true", help="não listar produtos")
    grupo.add_argument("--colunas-produtos", metavar="LISTA", help=f"1 a 5 de: {','.join(COLUNAS_PRODUTOS)}")
    grupo.add_argument("--sem-total", action="store_true", help="não mostrar o valor total")
    grupo.add_argument("--inf-cpl", action="store_true", help="mostrar informações complementares")


def criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="danfly",
        description="Cliente não oficial da API pública do Consulta DANFE: DANFE por chave ou XML, etiquetas e lote.",
        epilog=(
            "'validar' e 'limites' não usam a rede. 'consultar' e 'lote' enviam a chave de acesso a consultadanfe.com; "
            "'danfe', 'etiqueta', 'simplificado' e 'etiquetas' enviam o XML inteiro. Limites e regras de uso: danfly limites"
        ),
    )
    parser.add_argument("--version", action="version", version=f"danfly {__version__}")
    parser.add_argument("--url", default=URL_BASE, help=argparse.SUPPRESS)
    parser.add_argument("--timeout", type=float, default=60.0, help="tempo máximo por requisição, em segundos (padrão 60)")
    chave_api = parser.add_mutually_exclusive_group()
    chave_api.add_argument(
        "--api-key",
        default=None,
        help=f"X-Api-Key legada (desaconselhado: fica no histórico; prefira {VARIAVEL_API_KEY} ou --pedir-api-key)",
    )
    chave_api.add_argument("--pedir-api-key", action="store_true", help="digitar a X-Api-Key legada sem eco na tela")
    sub = parser.add_subparsers(dest="comando", required=True, metavar="comando")

    p = sub.add_parser("validar", help="confere chaves localmente, sem chamar a API")
    p.add_argument("chaves", nargs="+")
    p.set_defaults(func=cmd_validar)

    p = sub.add_parser("consultar", help="baixa o DANFE de uma NF-e pela chave")
    p.add_argument("chave")
    p.add_argument("-o", "--saida", help="arquivo PDF (padrão <chave>.pdf)")
    p.add_argument("--xml", action="store_true", help="salvar também o XML ao lado do PDF")
    p.add_argument("--somente-cache", action="store_true", help="só com --api-key: não consulta a SEFAZ")
    p.set_defaults(func=cmd_consultar)

    p = sub.add_parser("danfe", help="gera o PDF de um XML (NF-e, NFC-e, CT-e, MDF-e, CC-e, NFS-e)")
    p.add_argument("xml")
    p.add_argument("-o", "--saida")
    p.add_argument("--tipo", choices=TIPOS_UPLOAD, help="forçar o tipo (padrão: detectar)")
    p.set_defaults(func=cmd_danfe)

    for nome, ajuda in (("etiqueta", "etiqueta térmica 100×150 mm (NF-e/NFC-e)"), ("simplificado", "DANFE simplificado A4 (NF-e/NFC-e)")):
        p = sub.add_parser(nome, help=ajuda)
        p.add_argument("xml")
        p.add_argument("-o", "--saida")
        _opcoes_etiqueta(p)
        p.set_defaults(func=cmd_etiqueta)

    p = sub.add_parser("etiquetas", help="várias etiquetas numa página HTML (20 por página)")
    p.add_argument("xmls", nargs="+")
    p.add_argument("-o", "--saida", default="etiquetas.html")
    p.add_argument("--colunas", type=int, choices=(1, 2, 3), help="etiquetas por linha")
    _opcoes_etiqueta(p)
    p.set_defaults(func=cmd_etiquetas)

    p = sub.add_parser("lote", help="consulta uma lista de chaves (txt ou csv), retomável")
    p.add_argument("arquivo")
    p.add_argument("-p", "--pasta", default="danfes", help="pasta de saída (padrão danfes)")
    p.add_argument("--sem-xml", action="store_true", help="salvar só o PDF")
    p.add_argument("--max-404", type=int, default=MAX_404_PADRAO, help=f"parar após N respostas 404 (padrão {MAX_404_PADRAO})")
    p.add_argument("--repetir-404", action="store_true", help="consultar de novo chaves que deram 404")
    p.set_defaults(func=cmd_lote)

    p = sub.add_parser("limites", help="mostra os limites da API e a janela de datas de hoje")
    p.set_defaults(func=cmd_limites)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = criar_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except LimiteExcedido as erro:
        espera = f" Tente de novo em {erro.retry_after} s." if erro.retry_after else ""
        print(f"Limite atingido ({erro.codigo}): {mascarar_texto(erro.mensagem)}{espera}", file=sys.stderr)
        return SAIDA_LIMITE
    except ErroValidacao as erro:
        print(f"Entrada inválida ({erro.codigo}): {mascarar_texto(erro.mensagem)}", file=sys.stderr)
        return SAIDA_USO
    except ConsultaDanfeError as erro:
        print(f"Erro da API ({erro.codigo}): {mascarar_texto(erro.mensagem)}", file=sys.stderr)
        return SAIDA_API
    except (OSError, ValueError) as erro:
        print(f"Erro: {mascarar_texto(erro)}", file=sys.stderr)
        return SAIDA_USO
    except KeyboardInterrupt:
        print("\nInterrompido. No lote, rode o mesmo comando para continuar.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

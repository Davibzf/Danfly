"""Cliente da API pública do Consulta DANFE (https://consultadanfe.com/api)."""

from __future__ import annotations

import base64
import json
import re
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Union
from xml.etree import ElementTree

import httpx

from . import __version__
from .chave import Chave
from .erros import (
    ArquivoMuitoGrande,
    ConsultaDanfeError,
    ErroDeRede,
    ErroValidacao,
    LimitePorMinuto,
    NotaPendente,
    RespostaInesperada,
    ServicoIndisponivel,
    classe_para,
)
from .limites import (
    ETIQUETAS_HTML_MAX_XMLS,
    GRUPO_CONSULTA,
    GRUPO_DANFE,
    JANELA_SEGUNDOS,
    XML_MAX_BYTES,
    InfoLimite,
    LimitadorLocal,
    retry_after,
)
from .modelos import TIPOS_UPLOAD, Documento, MultiplasChaves, OpcoesEtiqueta
from .privacidade import mascarar_texto

URL_BASE = "https://consultadanfe.com"
USER_AGENT = f"danfly/{__version__} (+https://github.com/Davibzf/Danfly)"
ESPERAS_503 = (1, 2, 4, 8)
# Maior resposta lida da API. Um JSON com PDF e XML de 5 MB em base64 fica bem abaixo disso.
MAX_RESPOSTA_BYTES = 32 * 1024 * 1024
MAX_MENSAGEM = 500
_ID_DOCUMENTO = re.compile(r"^(?:NFe|CTe|MDFe|NFCom|BPe)?([A-Z0-9]{44})$")
_CHAVE_EM_TAG = {"chNFe", "chCTe", "chMDFe"}

XmlEntrada = Union[bytes, str, Path]  # noqa: UP007 (alias avaliado em 3.10)


def _ler_xml(xml: XmlEntrada, nome_padrao: str = "nota.xml") -> tuple[str, bytes]:
    if isinstance(xml, Path) or (isinstance(xml, str) and not xml.lstrip().startswith("<") and len(xml) < 4096):
        caminho = Path(xml)
        if not caminho.is_file():
            raise ErroValidacao("xml_obrigatorio", f"Arquivo não encontrado: {caminho}", local=True)
        if caminho.stat().st_size > XML_MAX_BYTES:
            raise ArquivoMuitoGrande("arquivo_muito_grande", f"{caminho.name} passa de 5 MB.", local=True)
        nome, conteudo = caminho.name, caminho.read_bytes()
    elif isinstance(xml, str):
        nome, conteudo = nome_padrao, xml.encode("utf-8")
    else:
        nome, conteudo = nome_padrao, bytes(xml)
    if not conteudo.strip():
        raise ErroValidacao("xml_vazio", f"{nome} está vazio.", local=True)
    if len(conteudo) > XML_MAX_BYTES:
        raise ArquivoMuitoGrande("arquivo_muito_grande", f"{nome} passa de 5 MB.", local=True)
    return nome, conteudo


def chaves_no_xml(xml: bytes) -> set[str]:
    """Chaves de acesso que o XML declara (``Id`` do ``infNFe``/``infCte``/``infMDFe`` e ``chNFe`` do protocolo).

    XML com DTD ou entidade é recusado, assim como XML malformado.
    """
    if b"\x00" in xml:  # NF-e, CT-e e MDF-e são sempre UTF-8; UTF-16 esconderia um DTD da checagem abaixo
        raise RespostaInesperada("xml_invalido", "O XML da resposta não está em UTF-8.")
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise RespostaInesperada("xml_invalido", "O XML da resposta traz DTD ou entidade.")
    try:
        raiz = ElementTree.fromstring(xml)
    except ElementTree.ParseError as exc:
        raise RespostaInesperada("xml_invalido", "O XML da resposta não é válido.") from exc
    chaves: set[str] = set()
    for no in raiz.iter():
        local = no.tag.rsplit("}", 1)[-1] if isinstance(no.tag, str) else ""
        if local in ("infNFe", "infCte", "infMDFe"):
            achado = _ID_DOCUMENTO.match(no.attrib.get("Id", ""))
            if achado:
                chaves.add(achado.group(1))
        elif local in _CHAVE_EM_TAG and (no.text or "").strip():
            chaves.add(no.text.strip())
    return chaves


def conferir_chave(documento: Documento, chave: str) -> None:
    """Garante que o documento devolvido é da chave pedida (campo ``chave`` e, se houver, o XML)."""
    if documento.chave and documento.chave != chave:
        raise RespostaInesperada("chave_divergente", "A API devolveu um documento de outra chave.")
    if documento.xml:
        if len(documento.xml) > XML_MAX_BYTES:
            raise RespostaInesperada("xml_invalido", "O XML da resposta passa de 5 MB.")
        declaradas = chaves_no_xml(documento.xml)
        if declaradas and declaradas != {chave}:
            raise RespostaInesperada("chave_divergente", "O XML devolvido pela API é de outra chave.")


def _b64(valor: Any) -> bytes | None:
    if not valor:
        return None
    try:
        return base64.b64decode(valor, validate=False)
    except (ValueError, TypeError) as exc:
        raise RespostaInesperada("resposta_invalida", "A API devolveu base64 inválido.") from exc


class ConsultaDanfe:
    """Cliente síncrono. Use como gerenciador de contexto para fechar a conexão.

    >>> with ConsultaDanfe() as api:
    ...     doc = api.consultar("3526...")
    ...     doc.salvar_pdf("danfe.pdf")

    Por padrão o cliente valida a chave localmente (formato, dígito
    verificador, modelo e janela de datas), respeita o limite por minuto
    antes de enviar e repete sozinho só o que vale repetir: ``limite_minuto``
    (esperando o ``Retry-After``), ``503`` (1 s, 2 s, 4 s, 8 s) e falhas de
    rede. Cotas diárias de 404 nunca são repetidas.

    O que vai para a API: ``consultar`` envia só a chave e o formato;
    ``danfe``, ``etiqueta``, ``simplificado`` e ``etiquetas_html`` enviam o
    XML inteiro (com dados do emitente e do destinatário) e as opções. A
    ``api_key`` vai só no cabeçalho ``X-Api-Key`` e é tirada das mensagens de
    erro, que também mascaram chave de acesso, CNPJ e CPF.
    """

    def __init__(
        self,
        *,
        url_base: str = URL_BASE,
        api_key: str | None = None,
        timeout: float = 60.0,
        tentativas: int = 3,
        validar_localmente: bool = True,
        respeitar_limites: bool = True,
        limitador: LimitadorLocal | None = None,
        transport: httpx.BaseTransport | None = None,
        dormir: Callable[[float], None] = time.sleep,
        user_agent: str = USER_AGENT,
        max_resposta_bytes: int = MAX_RESPOSTA_BYTES,
    ):
        cabecalhos = {"User-Agent": user_agent}
        if api_key:
            cabecalhos["X-Api-Key"] = api_key
        self._http = httpx.Client(base_url=url_base.rstrip("/"), headers=cabecalhos, timeout=timeout, transport=transport)
        self.tentativas = max(0, tentativas)
        self.validar_localmente = validar_localmente
        self._dormir = dormir
        self.limitador = limitador if limitador is not None else (LimitadorLocal(dormir=dormir) if respeitar_limites else None)
        self.ultimo_limite: InfoLimite | None = None
        self._tem_api_key = bool(api_key)
        self.max_resposta_bytes = max_resposta_bytes
        self._segredos: tuple[str, ...] = (api_key,) if api_key else ()

    def __repr__(self) -> str:
        chave = "configurada" if self._tem_api_key else "ausente"
        return f"<ConsultaDanfe url_base={str(self._http.base_url)!r} api_key={chave}>"

    # Ciclo de vida -------------------------------------------------------------------------
    def __enter__(self) -> ConsultaDanfe:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    # Endpoints -----------------------------------------------------------------------------
    def consultar(self, chave: str, *, formato: str = "json", somente_cache: bool = False) -> Documento:
        """``POST /api/v1/consulta``: busca a NF-e (modelo 55) pela chave e gera o DANFE.

        ``formato="pdf"`` recebe o PDF cru (sem o XML). ``somente_cache`` só
        funciona com ``X-Api-Key`` (chaves legadas).
        """
        if formato not in ("json", "pdf"):
            raise ValueError("formato deve ser 'json' ou 'pdf'.")
        if somente_cache and not self._tem_api_key:
            raise ErroValidacao("api_key_obrigatoria", "somente_cache exige X-Api-Key (só integradores legados).", local=True)
        if self.validar_localmente:
            valida = Chave.de(chave)
            valida.checar_consulta()
            chave = valida.valor
        corpo: dict[str, Any] = {"chave": chave, "format": formato}
        if somente_cache:
            corpo["cache_only"] = True
        cabecalhos = {"Accept": "application/pdf"} if formato == "pdf" else {"Accept": "application/json"}
        resposta = self._enviar(GRUPO_CONSULTA, "/api/v1/consulta", json=corpo, headers=cabecalhos)
        documento = self._documento(resposta, chave_padrao=chave)
        if isinstance(documento, Documento):
            conferir_chave(documento, chave)
        return documento

    def danfe(self, xml: XmlEntrada, *, tipo: str | None = None, formato: str = "json") -> Documento | MultiplasChaves:
        """``POST /api/v1/danfe``: gera o PDF de qualquer DF-e a partir do XML, sem janela de datas."""
        if tipo is not None and tipo not in TIPOS_UPLOAD:
            raise ValueError(f"tipo deve ser um de: {', '.join(TIPOS_UPLOAD)}.")
        if formato not in ("json", "pdf"):
            raise ValueError("formato deve ser 'json' ou 'pdf'.")
        nome, conteudo = _ler_xml(xml)
        dados = {"format": formato}
        if tipo:
            dados["tipo"] = tipo
        cabecalhos = {"Accept": "application/pdf"} if formato == "pdf" else {"Accept": "application/json"}
        resposta = self._enviar(
            GRUPO_DANFE, "/api/v1/danfe", data=dados, files=[("xml", (nome, conteudo, "application/xml"))], headers=cabecalhos
        )
        return self._documento(resposta)

    def etiqueta(self, xml: XmlEntrada, opcoes: OpcoesEtiqueta | None = None) -> bytes:
        """``POST /api/v1/danfe/etiqueta``: etiqueta térmica 100×150 mm (NF-e e NFC-e). Devolve o PDF."""
        return self._pdf_simples("/api/v1/danfe/etiqueta", xml, opcoes)

    def simplificado(self, xml: XmlEntrada, opcoes: OpcoesEtiqueta | None = None) -> bytes:
        """``POST /api/v1/danfe/simplificado``: DANFE simplificado em A4 (NF-e e NFC-e). Devolve o PDF."""
        return self._pdf_simples("/api/v1/danfe/simplificado", xml, opcoes)

    def etiquetas_html(self, xmls: Sequence[XmlEntrada], opcoes: OpcoesEtiqueta | None = None) -> str:
        """``POST /api/v1/danfe/etiqueta-html``: até 20 etiquetas numa página HTML para imprimir em A4.

        XMLs que não são NF-e nem NFC-e são ignorados pela API sem aviso.
        Para mais de 20, use ``etiquetas_html_em_lotes``.
        """
        if not 1 <= len(xmls) <= ETIQUETAS_HTML_MAX_XMLS:
            raise ArquivoMuitoGrande("limite_arquivos", "Envie de 1 a 20 XMLs por requisição.", local=True)
        arquivos = []
        for indice, xml in enumerate(xmls, start=1):
            nome, conteudo = _ler_xml(xml, f"nota{indice}.xml")
            arquivos.append(("xml", (nome, conteudo, "application/xml")))
        dados = {}
        texto = (opcoes or OpcoesEtiqueta()).para_json(html=True)
        if texto:
            dados["opcoes"] = texto
        resposta = self._enviar(GRUPO_DANFE, "/api/v1/danfe/etiqueta-html", data=dados, files=arquivos, headers={"Accept": "text/html"})
        if "text/html" not in resposta.headers.get("content-type", ""):
            raise RespostaInesperada("resposta_invalida", "A API não devolveu HTML.", status_http=resposta.status_code)
        return resposta.text

    def etiquetas_html_em_lotes(self, xmls: Sequence[XmlEntrada], opcoes: OpcoesEtiqueta | None = None) -> list[str]:
        """Divide em grupos de 20 e devolve uma página HTML por grupo."""
        return [
            self.etiquetas_html(xmls[inicio : inicio + ETIQUETAS_HTML_MAX_XMLS], opcoes)
            for inicio in range(0, len(xmls), ETIQUETAS_HTML_MAX_XMLS)
        ]

    # Internos ------------------------------------------------------------------------------
    def _pdf_simples(self, caminho: str, xml: XmlEntrada, opcoes: OpcoesEtiqueta | None) -> bytes:
        nome, conteudo = _ler_xml(xml)
        dados = {}
        texto = (opcoes or OpcoesEtiqueta()).para_json()
        if texto:
            dados["opcoes"] = texto
        resposta = self._enviar(
            GRUPO_DANFE, caminho, data=dados, files=[("xml", (nome, conteudo, "application/xml"))], headers={"Accept": "application/pdf"}
        )
        return self._exigir_pdf(resposta)

    def _enviar(self, grupo: str, caminho: str, **kwargs: Any) -> httpx.Response:
        espera_rede = iter(ESPERAS_503)
        espera_503 = iter(ESPERAS_503)
        tentativa = 0
        while True:
            if self.limitador is not None and not self._tem_api_key:
                self.limitador.aguardar(grupo)
            try:
                resposta = self._post_limitado(caminho, **kwargs)
            except httpx.TransportError as exc:
                if tentativa < self.tentativas:
                    tentativa += 1
                    self._dormir(next(espera_rede, ESPERAS_503[-1]))
                    continue
                raise ErroDeRede("erro_de_rede", f"Não foi possível falar com a API: {type(exc).__name__}.") from exc

            info = InfoLimite.dos_cabecalhos(resposta.headers)
            if info is not None:
                self.ultimo_limite = info
                if self.limitador is not None:
                    self.limitador.informar(grupo, info)
            if resposta.status_code < 400 and resposta.status_code != 202:
                return resposta

            erro = self._erro(resposta)
            if tentativa < self.tentativas:
                if isinstance(erro, LimitePorMinuto):
                    segundos = min(erro.retry_after or JANELA_SEGUNDOS, JANELA_SEGUNDOS)
                    if self.limitador is not None:
                        self.limitador.bloquear(grupo, segundos)
                    else:
                        self._dormir(segundos)
                    tentativa += 1
                    continue
                if isinstance(erro, ServicoIndisponivel) and erro.codigo != "cota_serpro_servico":
                    self._dormir(erro.retry_after or next(espera_503, ESPERAS_503[-1]))
                    tentativa += 1
                    continue
            raise erro

    def _post_limitado(self, caminho: str, **kwargs: Any) -> httpx.Response:
        """POST que lê no máximo ``max_resposta_bytes`` (já descomprimidos) e corta o resto."""
        requisicao = self._http.build_request("POST", caminho, **kwargs)
        resposta = self._http.send(requisicao, stream=True)
        grande_demais = RespostaInesperada("resposta_muito_grande", "A resposta da API é grande demais.", status_http=resposta.status_code)
        try:
            declarado = resposta.headers.get("content-length", "")
            if declarado.isdigit() and int(declarado) > self.max_resposta_bytes:
                raise grande_demais
            partes: list[bytes] = []
            total = 0
            for pedaco in resposta.iter_bytes():
                total += len(pedaco)
                if total > self.max_resposta_bytes:
                    raise grande_demais
                partes.append(pedaco)
        finally:
            resposta.close()
        cabecalhos = [
            (nome, valor)
            for nome, valor in resposta.headers.multi_items()
            if nome.lower() not in ("content-encoding", "content-length", "transfer-encoding")
        ]
        return httpx.Response(
            resposta.status_code, headers=cabecalhos, content=b"".join(partes), request=requisicao, extensions=resposta.extensions
        )

    def _erro(self, resposta: httpx.Response) -> ConsultaDanfeError:
        try:
            corpo = resposta.json()
            if not isinstance(corpo, dict):
                corpo = {}
        except (json.JSONDecodeError, ValueError):
            corpo = {}
        codigo = (
            resposta.headers.get("x-error-code")
            or (corpo.get("error_code") if isinstance(corpo.get("error_code"), str) else None)
            or (corpo.get("error") if isinstance(corpo.get("error"), str) and corpo.get("error") != "rate_limit_exceeded" else None)
            or ("pendente" if resposta.status_code == 202 else f"http_{resposta.status_code}")
        )
        mensagem = mascarar_texto(corpo.get("message") or resposta.reason_phrase or "Erro sem mensagem.", self._segredos)[:MAX_MENSAGEM]
        extra = {
            k: mascarar_texto(v, self._segredos) if isinstance(v, str) else v
            for k, v in corpo.items()
            if k not in ("error", "error_code", "message", "retry_after")
        }
        classe = classe_para(codigo, resposta.status_code)
        return classe(codigo, mensagem, status_http=resposta.status_code, retry_after=retry_after(resposta.headers, corpo), extra=extra)

    def _exigir_pdf(self, resposta: httpx.Response) -> bytes:
        conteudo = resposta.content
        if not conteudo.startswith(b"%PDF-"):
            raise RespostaInesperada("resposta_invalida", "A API não devolveu um PDF.", status_http=resposta.status_code)
        return conteudo

    def _documento(self, resposta: httpx.Response, chave_padrao: str | None = None) -> Documento | MultiplasChaves:
        tipo_conteudo = resposta.headers.get("content-type", "")
        if "application/pdf" in tipo_conteudo:
            return Documento(
                pdf=self._exigir_pdf(resposta),
                chave=chave_padrao,
                recuperado=resposta.headers.get("x-xml-recovery") == "chave-extraida",
                envelope_origem=resposta.headers.get("x-envelope-origem"),
                limite=self.ultimo_limite,
            )
        try:
            corpo = resposta.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise RespostaInesperada("resposta_invalida", "A API não devolveu JSON nem PDF.", status_http=resposta.status_code) from exc
        if not isinstance(corpo, dict):
            raise RespostaInesperada("resposta_invalida", "Formato de resposta desconhecido.", status_http=resposta.status_code)
        if corpo.get("status") == "multiplas_chaves":
            return MultiplasChaves(
                chaves=[str(c) for c in corpo.get("chaves", [])],
                ignoradas=int(corpo.get("ignoradas") or 0),
                mensagem=str(corpo.get("message") or ""),
                limite=self.ultimo_limite,
            )
        pdf = _b64(corpo.get("pdf_base64"))
        if not pdf or not pdf.startswith(b"%PDF-"):
            raise RespostaInesperada("resposta_invalida", "A resposta não trouxe um PDF válido.", status_http=resposta.status_code)
        xml = _b64(corpo.get("xml_base64"))
        if xml is None and isinstance(corpo.get("xml"), str):
            xml = corpo["xml"].encode("utf-8")
        return Documento(
            pdf=pdf,
            chave=corpo.get("chave") or chave_padrao,
            tipo=corpo.get("tipo"),
            xml=xml,
            recuperado=bool(corpo.get("recovery")),
            info=corpo.get("info"),
            aviso=corpo.get("aviso"),
            envelope_origem=corpo.get("envelope_origem"),
            limite=self.ultimo_limite,
            bruto={k: v for k, v in corpo.items() if k not in ("pdf_base64", "xml_base64", "xml")},
        )


__all__ = ["ConsultaDanfe", "URL_BASE", "NotaPendente", "chaves_no_xml", "conferir_chave"]

from __future__ import annotations

import base64
import json
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from danfly import ConsultaDanfe, LimitadorLocal  # noqa: E402
from danfly.chave import digito_verificador, hoje_em_brasilia  # noqa: E402

PDF = b"%PDF-1.7\n% danfly teste\n%%EOF"
XML = b'<?xml version="1.0"?><nfeProc><NFe/></nfeProc>'


def chave(ano_mes: str | None = None, modelo: str = "55", cnpj: str = "11222333000181", numero: int = 123) -> str:
    """Monta uma chave com DV correto. ``ano_mes`` no formato AAMM (padrão: mês atual)."""
    ano_mes = ano_mes or hoje_em_brasilia().strftime("%y%m")
    base = f"35{ano_mes}{cnpj}{modelo}001{numero:09d}112345678"
    assert len(base) == 43
    return base + str(digito_verificador(base))


def resposta_ok(chave_: str, **extra: Any) -> httpx.Response:
    corpo = {
        "status": "ok",
        "chave": chave_,
        "tipo": "nfe",
        "pdf_base64": base64.b64encode(PDF).decode(),
        "xml_base64": base64.b64encode(XML).decode(),
        **extra,
    }
    return httpx.Response(200, json=corpo, headers={"RateLimit": "limit=60, remaining=59, reset=60"})


def resposta_erro(status: int, codigo: str, mensagem: str = "erro", **extra: Any) -> httpx.Response:
    corpo = {"error": codigo, "message": mensagem, **extra}
    return httpx.Response(status, json=corpo, headers={"X-Error-Code": codigo})


def resposta_429(motivo: str, retry: int = 7) -> httpx.Response:
    corpo = {"error": "rate_limit_exceeded", "error_code": motivo, "message": "Calma.", "retry_after": retry}
    return httpx.Response(429, json=corpo, headers={"X-Error-Code": motivo, "Retry-After": str(retry)})


class Servidor:
    """Transporte falso que registra as requisições e responde em sequência."""

    def __init__(self, *respostas: httpx.Response | Callable[[httpx.Request], httpx.Response] | Exception):
        self.respostas = list(respostas)
        self.requisicoes: list[httpx.Request] = []

    def __call__(self, requisicao: httpx.Request) -> httpx.Response:
        requisicao.read()
        self.requisicoes.append(requisicao)
        if not self.respostas:
            raise AssertionError(f"requisição inesperada: {requisicao.method} {requisicao.url}")
        proxima = self.respostas.pop(0) if len(self.respostas) > 1 else self.respostas[0]
        if isinstance(proxima, Exception):
            raise proxima
        return proxima(requisicao) if callable(proxima) else proxima

    @property
    def ultima(self) -> httpx.Request:
        return self.requisicoes[-1]

    def json(self, indice: int = -1) -> dict[str, Any]:
        return json.loads(self.requisicoes[indice].content)


class Relogio:
    """Relógio falso: dormir só avança o tempo e anota a espera."""

    def __init__(self) -> None:
        self.agora = 0.0
        self.esperas: list[float] = []

    def __call__(self) -> float:
        return self.agora

    def dormir(self, segundos: float) -> None:
        self.esperas.append(segundos)
        self.agora += segundos


@pytest.fixture
def relogio() -> Relogio:
    return Relogio()


@pytest.fixture
def esperas(relogio: Relogio) -> list[float]:
    return relogio.esperas


@pytest.fixture
def fabrica(relogio: Relogio):
    def criar(*respostas, **kwargs) -> tuple[ConsultaDanfe, Servidor]:
        servidor = Servidor(*respostas)
        dormir = relogio.dormir
        kwargs.setdefault("limitador", LimitadorLocal(dormir=dormir, relogio=relogio))
        api = ConsultaDanfe(transport=httpx.MockTransport(servidor), dormir=dormir, **kwargs)
        return api, servidor

    return criar


@pytest.fixture
def hoje() -> date:
    return hoje_em_brasilia()

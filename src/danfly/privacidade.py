"""Mascaramento de credenciais e dados fiscais em mensagens de diagnóstico.

Mensagens que vêm da API (ou que o Danfly monta a partir delas) podem ser
impressas, gravadas em log ou no resumo do lote. Antes disso, passam por
``mascarar_texto``: a ``X-Api-Key`` some por completo e chaves de acesso,
CNPJ e CPF ficam só com o começo e o fim visíveis.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

OCULTO = "***"

# Chave de acesso (44, com CNPJ alfanumérico), CNPJ (14, com ou sem pontuação) e CPF (11, com ou sem pontuação).
_CHAVE = re.compile(r"(?<![A-Za-z0-9])[A-Z0-9]{44}(?![A-Za-z0-9])")
_CNPJ = re.compile(r"(?<![A-Za-z0-9])[A-Z0-9]{2}\.?[A-Z0-9]{3}\.?[A-Z0-9]{3}/?[A-Z0-9]{4}-?\d{2}(?![A-Za-z0-9])")
_CPF = re.compile(r"(?<![\w.])\d{3}\.?\d{3}\.?\d{3}-?\d{2}(?![\w])")


def mascarar_chave(chave: str) -> str:
    """``35261211222333000181550010000001231123456780`` → ``352612…6780`` (UF e AAMM, fim da chave)."""
    texto = str(chave or "")
    return f"{texto[:6]}…{texto[-4:]}" if len(texto) > 10 else OCULTO


def _mascarar_documento(achado: re.Match[str]) -> str:
    texto = achado.group(0)
    if sum(ch.isdigit() for ch in texto) < 8 and not any(ch in texto for ch in "./-"):
        return texto  # palavra comum de letras maiúsculas, não documento
    return f"{texto[:2]}{OCULTO}{texto[-2:]}"


def mascarar_texto(texto: object, segredos: Iterable[str | None] = ()) -> str:
    """Tira segredos e mascara chave de acesso, CNPJ e CPF de um texto livre."""
    resultado = str(texto if texto is not None else "")
    for segredo in segredos:
        if segredo and len(segredo) >= 4:
            resultado = resultado.replace(segredo, OCULTO)
    resultado = _CHAVE.sub(lambda achado: mascarar_chave(achado.group(0)), resultado)
    resultado = _CNPJ.sub(_mascarar_documento, resultado)
    return _CPF.sub(_mascarar_documento, resultado)


__all__ = ["OCULTO", "mascarar_chave", "mascarar_texto"]

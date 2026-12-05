"""Limites da API pública do Consulta DANFE e o limitador local do Danfly.

Os números abaixo são os publicados em https://consultadanfe.com/api
(consultados em dezembro de 2026). O serviço avisa nos Termos de Uso que
os limites podem mudar sem aviso; o Danfly também lê os cabeçalhos de cada
resposta e se ajusta ao que o servidor informar.
"""

from __future__ import annotations

import re
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass

CONSULTA_POR_MINUTO = 60
DANFE_POR_MINUTO = 500
COTA_404_POR_IP_DIA = 500
COTA_404_POR_CNPJ_DIA = 500
REPETICAO_GRATIS_SEGUNDOS = 5 * 60
XML_MAX_BYTES = 5 * 1024 * 1024
ETIQUETAS_HTML_MAX_XMLS = 20
JANELA_SEGUNDOS = 60

GRUPO_CONSULTA = "consulta"
GRUPO_DANFE = "danfe"
POR_GRUPO = {GRUPO_CONSULTA: CONSULTA_POR_MINUTO, GRUPO_DANFE: DANFE_POR_MINUTO}

TABELA = (
    ("/api/v1/consulta", "60 requisições por minuto, por IP"),
    ("/api/v1/consulta", "500 respostas 404 por IP no dia (libera à meia-noite de Brasília)"),
    ("/api/v1/consulta", "500 respostas 404 por CNPJ emitente no dia (bloqueio de até 24 h, de qualquer IP)"),
    ("/api/v1/consulta", "só NF-e (modelo 55)"),
    ("/api/v1/consulta", "só chaves do mês corrente; do mês anterior até o dia 14"),
    ("/api/v1/consulta", "mesma chave e mesmo IP em até 5 min contam uma vez só"),
    ("/api/v1/consulta", "erros de validação (400) contam no limite por minuto, mas não na cota de 404"),
    ("/api/v1/danfe", "500 requisições por minuto, por IP"),
    ("/api/v1/danfe", "XML de até 5 MB; NF-e, NFC-e, CT-e, CT-e OS, MDF-e, CC-e e NFS-e Nacional; sem janela de datas"),
    ("/api/v1/danfe/etiqueta e /simplificado", "500 por minuto; só NF-e e NFC-e; XML de até 5 MB; resposta sempre em PDF"),
    ("/api/v1/danfe/etiqueta-html", "de 1 a 20 XMLs por requisição; só NF-e e NFC-e (outros são ignorados); resposta em HTML"),
    ("todas", "CORS só libera o próprio consultadanfe.com: chame do servidor, não do navegador"),
    ("todas", "sem chave de API; chaves X-Api-Key existentes são legadas e não há novas"),
)


@dataclass(frozen=True)
class InfoLimite:
    """Situação da janela por minuto informada pelo servidor."""

    limite: int | None = None
    restantes: int | None = None
    reinicia_em: int | None = None  # segundos até a janela reiniciar

    @classmethod
    def dos_cabecalhos(cls, cabecalhos: Mapping[str, str]) -> InfoLimite | None:
        cab = {k.lower(): v for k, v in cabecalhos.items()}
        limite = restantes = reinicia = None
        ietf = cab.get("ratelimit")
        if ietf:
            campos = dict(re.findall(r"(limit|remaining|reset)\s*=\s*(\d+)", ietf))
            limite = int(campos["limit"]) if "limit" in campos else None
            restantes = int(campos["remaining"]) if "remaining" in campos else None
            reinicia = int(campos["reset"]) if "reset" in campos else None
        if limite is None and cab.get("x-ratelimit-limit", "").isdigit():
            limite = int(cab["x-ratelimit-limit"])
        if restantes is None and cab.get("x-ratelimit-remaining", "").isdigit():
            restantes = int(cab["x-ratelimit-remaining"])
        if reinicia is None and cab.get("x-ratelimit-reset", "").isdigit():
            reinicia = max(0, int(cab["x-ratelimit-reset"]) - int(time.time()))
        if limite is None and restantes is None and reinicia is None:
            return None
        return cls(limite, restantes, reinicia)


def retry_after(cabecalhos: Mapping[str, str], corpo: Mapping[str, object] | None = None) -> int | None:
    cab = {k.lower(): v for k, v in cabecalhos.items()}
    for nome in ("retry-after", "ratelimit-reset"):
        valor = cab.get(nome, "").strip()
        if valor.isdigit():
            return int(valor)
    if corpo and isinstance(corpo.get("retry_after"), int):
        return int(corpo["retry_after"])  # type: ignore[arg-type]
    return None


class LimitadorLocal:
    """Janela deslizante por grupo de endpoints, segura entre threads.

    Antes de cada requisição, espera o necessário para não passar do limite
    por minuto. Se o servidor disser que a janela acabou (``remaining=0``),
    respeita o tempo informado.
    """

    def __init__(
        self,
        por_grupo: Mapping[str, int] | None = None,
        *,
        relogio: Callable[[], float] = time.monotonic,
        dormir: Callable[[float], None] = time.sleep,
    ):
        self.por_grupo = dict(por_grupo or POR_GRUPO)
        self._relogio = relogio
        self._dormir = dormir
        self._chamadas: dict[str, deque[float]] = {grupo: deque() for grupo in self.por_grupo}
        self._bloqueado_ate: dict[str, float] = {}
        self._trava = threading.Lock()

    def aguardar(self, grupo: str) -> float:
        """Bloqueia até haver vaga no grupo. Devolve quanto tempo esperou."""
        esperado = 0.0
        while True:
            with self._trava:
                agora = self._relogio()
                fila = self._chamadas.setdefault(grupo, deque())
                limite = self.por_grupo.get(grupo, CONSULTA_POR_MINUTO)
                while fila and agora - fila[0] >= JANELA_SEGUNDOS:
                    fila.popleft()
                espera = max(0.0, self._bloqueado_ate.get(grupo, 0.0) - agora)
                if not espera and len(fila) >= limite:
                    espera = JANELA_SEGUNDOS - (agora - fila[0])
                if espera <= 0:
                    fila.append(agora)
                    return esperado
            self._dormir(espera)
            esperado += espera

    def informar(self, grupo: str, info: InfoLimite | None) -> None:
        if info is None:
            return
        with self._trava:
            if info.limite:
                self.por_grupo[grupo] = min(self.por_grupo.get(grupo, info.limite), info.limite)
            if info.restantes == 0 and info.reinicia_em:
                self._bloqueado_ate[grupo] = self._relogio() + info.reinicia_em

    def bloquear(self, grupo: str, segundos: float) -> None:
        with self._trava:
            self._bloqueado_ate[grupo] = max(self._bloqueado_ate.get(grupo, 0.0), self._relogio() + segundos)

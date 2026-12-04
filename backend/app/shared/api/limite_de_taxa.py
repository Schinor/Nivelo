"""Rate limit por janela deslizante, em memória (ADR 019).

A API roda num processo uvicorn só, então a contagem vale para o serviço inteiro. Com mais de uma
réplica, ela passa para o Redis (novo ADR). Acima do limite: 429 em Problem Details, com
`Retry-After` e o `type` estável `https://nivelo/erros/muitas-requisicoes`.

O IP vem de `request.client.host`. Atrás do Caddy, o uvicorn roda com `--proxy-headers`, e o
Caddy sobrescreve o `X-Forwarded-For` com o IP real do cliente (o `CF-Connecting-IP`, aceito só
das faixas da Cloudflare): ninguém de fora escolhe o próprio IP.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException, Request, status

from app.shared.api.problem_details import type_para_status

# Resposta documentada no OpenAPI das rotas limitadas
MUITAS_TENTATIVAS: dict[int | str, dict[str, object]] = {
    429: {"description": "Muitas tentativas em pouco tempo; o cabeçalho Retry-After diz quantos segundos esperar"}
}

_LIMPAR_A_CADA = 1000  # registros entre uma varredura e outra das chaves paradas

_todos: list[LimiteDeTaxa] = []


class MuitasTentativas(HTTPException):
    problem_type = type_para_status(429)

    def __init__(self, espera_s: int, mensagem: str) -> None:
        super().__init__(status.HTTP_429_TOO_MANY_REQUESTS, mensagem, headers={"Retry-After": str(espera_s)})


class LimiteDeTaxa:
    """No máximo `maximo` registros por chave a cada `janela_s` segundos."""

    def __init__(
        self,
        nome: str,
        maximo: int,
        janela_s: int,
        mensagem: str = "Muitas tentativas em pouco tempo. Aguarde e tente de novo.",
        relogio: Callable[[], float] = time.monotonic,
    ) -> None:
        self.nome = nome
        self.maximo = maximo
        self.janela_s = janela_s
        self.mensagem = mensagem
        self._relogio = relogio
        self._registros: dict[str, deque[float]] = {}
        self._trava = threading.Lock()
        self._desde_a_limpeza = 0
        _todos.append(self)

    def _janela(self, chave: str, agora: float) -> deque[float]:
        janela = self._registros.setdefault(chave, deque())
        while janela and agora - janela[0] >= self.janela_s:
            janela.popleft()
        return janela

    def _limpar(self, agora: float) -> None:
        paradas = [c for c, j in self._registros.items() if not j or agora - j[-1] >= self.janela_s]
        for chave in paradas:
            del self._registros[chave]

    def conferir(self, chave: str) -> None:
        """Levanta `MuitasTentativas` se a chave já chegou ao limite; não conta esta tentativa."""
        with self._trava:
            agora = self._relogio()
            janela = self._janela(chave, agora)
            if len(janela) >= self.maximo:
                espera = max(1, math.ceil(self.janela_s - (agora - janela[0])))
                raise MuitasTentativas(espera, self.mensagem)

    def registrar(self, chave: str) -> None:
        with self._trava:
            agora = self._relogio()
            self._janela(chave, agora).append(agora)
            self._desde_a_limpeza += 1
            if self._desde_a_limpeza >= _LIMPAR_A_CADA:
                self._desde_a_limpeza = 0
                self._limpar(agora)

    def conferir_e_registrar(self, chave: str) -> None:
        self.conferir(chave)
        self.registrar(chave)

    def esquecer(self, chave: str) -> None:
        with self._trava:
            self._registros.pop(chave, None)

    def zerar(self) -> None:
        with self._trava:
            self._registros.clear()


def ip_do_cliente(request: Request) -> str:
    return request.client.host if request.client else "desconhecido"


def zerar_todos() -> None:
    """Para os testes: cada teste começa com as contagens vazias."""
    for limite in _todos:
        limite.zerar()


# ── Limites das rotas públicas de conta (ADR 019) ────────────────────────────
_15_MIN = 15 * 60

# Login: só as falhas contam. Por IP (força bruta de várias contas) e por e-mail (uma conta
# atacada de vários IPs). Um login certo esquece as falhas daquele e-mail.
LOGIN_FALHAS_POR_IP = LimiteDeTaxa("login-ip", 20, _15_MIN)
LOGIN_FALHAS_POR_EMAIL = LimiteDeTaxa(
    "login-email", 10, _15_MIN, "Muitas tentativas de entrar nesta conta. Aguarde ou redefina a senha."
)
CADASTRO_POR_IP = LimiteDeTaxa("cadastro", 5, 60 * 60)
ESQUECI_A_SENHA_POR_IP = LimiteDeTaxa("esqueci-a-senha", 5, _15_MIN)
REDEFINIR_SENHA_POR_IP = LimiteDeTaxa("redefinir-senha", 10, _15_MIN)
ACEITE_DE_CONVITE_POR_IP = LimiteDeTaxa("aceite-de-convite", 10, _15_MIN)

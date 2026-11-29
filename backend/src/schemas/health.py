from typing import Literal

from pydantic import BaseModel


class LiveResponse(BaseModel):
    status: Literal["ok"] = "ok"


class CheckResult(BaseModel):
    ok: bool
    detail: str | None = None


class ReadyResponse(BaseModel):
    # ok: everything up. degraded: only optional ML services are down.
    # down: postgres or redis is down (HTTP 503).
    status: Literal["ok", "degraded", "down"]
    checks: dict[str, CheckResult]

"""CoinStats REST client with two modes.

live    Calls https://api.coinstats.app with the key from COINSTATS_API_KEY
        (sent in the X-API-KEY header, as the CoinStats docs require).
replay  Serves recorded responses from fixtures/ so the demo and the tests run
        without a key. Every replayed response is labelled as a fixture.

Mode selection: COINSTATS_MODE=live|replay forces a mode. Otherwise live is used
when COINSTATS_API_KEY is set, and replay when it is not.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

BASE_URL = "https://api.coinstats.app"
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


class CoinStatsError(RuntimeError):
    pass


@dataclass
class ApiCall:
    """One CoinStats request, recorded for the dashboard and the audit trail."""

    endpoint: str
    params: dict[str, Any]
    mode: str
    status: int
    credits_hint: str = ""
    elapsed_ms: int = 0
    at: float = field(default_factory=time.time)

    def as_dict(self) -> dict[str, Any]:
        return {
            "endpoint": self.endpoint,
            "params": self.params,
            "mode": self.mode,
            "status": self.status,
            "elapsed_ms": self.elapsed_ms,
        }


def resolve_mode(mode: str | None = None) -> str:
    chosen = (mode or os.environ.get("COINSTATS_MODE") or "").strip().lower()
    if chosen in {"live", "replay"}:
        if chosen == "live" and not os.environ.get("COINSTATS_API_KEY"):
            raise CoinStatsError("COINSTATS_MODE=live needs COINSTATS_API_KEY to be set.")
        return chosen
    return "live" if os.environ.get("COINSTATS_API_KEY") else "replay"


class CoinStatsClient:
    def __init__(
        self,
        mode: str | None = None,
        fixtures_dir: Path | None = None,
        timeout: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.mode = resolve_mode(mode)
        self.fixtures_dir = Path(fixtures_dir or os.environ.get("COINSTATS_FIXTURES") or FIXTURES)
        self.calls: list[ApiCall] = []
        self._http = httpx.Client(base_url=BASE_URL, timeout=timeout, transport=transport)

    # ------------------------------------------------------------------ HTTP
    def _live(self, path: str, params: dict[str, Any]) -> tuple[Any, int]:
        key = os.environ.get("COINSTATS_API_KEY", "")
        resp = self._http.get(path, params=params, headers={"X-API-KEY": key, "accept": "application/json"})
        if resp.status_code == 401:
            raise CoinStatsError("CoinStats rejected the API key (401). Check COINSTATS_API_KEY.")
        if resp.status_code >= 400:
            raise CoinStatsError(f"CoinStats {path} returned HTTP {resp.status_code}.")
        return resp.json(), resp.status_code

    def _replay(self, fixture: str) -> tuple[Any, int]:
        path = self.fixtures_dir / fixture
        if not path.exists():
            raise CoinStatsError(f"Replay fixture missing: {path}")
        return json.loads(path.read_text(encoding="utf-8")), 200

    def _get(self, endpoint: str, params: dict[str, Any], fixture: str) -> Any:
        started = time.perf_counter()
        if self.mode == "live":
            data, status = self._live(endpoint, params)
        else:
            data, status = self._replay(fixture)
        self.calls.append(
            ApiCall(endpoint=endpoint, params=params, mode=self.mode, status=status,
                    elapsed_ms=int((time.perf_counter() - started) * 1000))
        )
        return data

    # ------------------------------------------------------------- endpoints
    def coins(self, limit: int = 10, symbols: str | None = None) -> Any:
        params: dict[str, Any] = {"limit": limit, "currency": "USD"}
        if symbols:
            params["symbol"] = symbols
        return self._get("/v1/coins", params, "coins.json")

    def coin(self, coin_id: str) -> Any:
        safe = "".join(c for c in coin_id.lower() if c.isalnum() or c in "-_")
        fixture = f"coin_{safe}.json"
        if self.mode == "replay" and not (self.fixtures_dir / fixture).exists():
            fixture = "coin_unknown.json"
        return self._get(f"/v1/coins/{safe}", {"currency": "USD"}, fixture)

    def news(self, limit: int = 5) -> Any:
        return self._get("/v1/news", {"limit": limit}, "news.json")

    def wallet_balance(self, address: str, blockchain: str = "ethereum") -> Any:
        return self._get("/v1/wallet/balance", {"address": address, "blockchain": blockchain},
                         "wallet_balance.json")

    def token_risks(self, coin_id: str | None = None, contract_address: str | None = None,
                    chain: str | None = None) -> Any:
        params: dict[str, Any] = {}
        if coin_id:
            params["coinId"] = coin_id
        if contract_address:
            params["contractAddress"] = contract_address
            params["chain"] = chain or "ethereum"
        safe = "".join(c for c in (coin_id or "contract").lower() if c.isalnum() or c in "-_")
        fixture = f"token_risks_{safe}.json"
        if self.mode == "replay" and not (self.fixtures_dir / fixture).exists():
            fixture = "token_risks_unknown.json"
        return self._get("/v1/token-risks", params, fixture)

    def fear_and_greed(self) -> Any:
        return self._get("/v1/insights/fear-and-greed", {}, "fear_and_greed.json")

    def global_market(self) -> Any:
        return self._get("/v1/markets", {}, "markets.json")

    def status(self) -> Any:
        # /v1/status is public and needs no key.
        started = time.perf_counter()
        resp = self._http.get("/v1/status")
        self.calls.append(ApiCall(endpoint="/v1/status", params={}, mode="live", status=resp.status_code,
                                  elapsed_ms=int((time.perf_counter() - started) * 1000)))
        return resp.json()

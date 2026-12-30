"""Simulated trade execution.

Nothing here signs a transaction, holds a private key, or talks to a blockchain
or exchange. Swaps and transfers only update a JSON ledger on disk, so the demo
can show exactly what an agent would have moved.
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any


class SimulatedLedger:
    def __init__(self, path: Path, holdings: dict[str, float], prices: dict[str, float]) -> None:
        self.path = Path(path)
        self.holdings = dict(holdings)
        self.prices = dict(prices)
        self.entries: list[dict[str, Any]] = []
        self._save()

    @classmethod
    def load(cls, path: Path) -> "SimulatedLedger":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        led = cls.__new__(cls)
        led.path = Path(path)
        led.holdings = data["holdings"]
        led.prices = data["prices"]
        led.entries = data["entries"]
        return led

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(
            {"simulated": True, "holdings": self.holdings, "prices": self.prices, "entries": self.entries},
            indent=2), encoding="utf-8")

    def _amount(self, asset: str, amount: Any) -> float:
        if isinstance(amount, str) and amount.strip().lower() == "all":
            return float(self.holdings.get(asset.upper(), 0.0))
        return float(amount)

    def swap(self, from_token: str, to_token: str, amount: Any, reason: str = "") -> dict[str, Any]:
        src, dst = from_token.upper(), to_token.upper()
        qty = self._amount(src, amount)
        if qty <= 0 or self.holdings.get(src, 0.0) + 1e-12 < qty:
            raise ValueError(f"insufficient {src} balance for simulated swap")
        received = qty * self.prices.get(src, 0.0) / self.prices.get(dst, 1.0)
        self.holdings[src] = round(self.holdings.get(src, 0.0) - qty, 10)
        self.holdings[dst] = round(self.holdings.get(dst, 0.0) + received, 10)
        entry = {"id": uuid.uuid4().hex[:10], "type": "swap", "from_token": src, "to_token": dst,
                 "amount": qty, "received": round(received, 8), "reason": reason,
                 "simulated": True, "at": time.time()}
        self.entries.append(entry)
        self._save()
        return entry

    def transfer(self, to: str, asset: str, amount: Any, memo: str = "") -> dict[str, Any]:
        sym = asset.upper()
        qty = self._amount(sym, amount)
        if qty <= 0 or self.holdings.get(sym, 0.0) + 1e-12 < qty:
            raise ValueError(f"insufficient {sym} balance for simulated transfer")
        self.holdings[sym] = round(self.holdings.get(sym, 0.0) - qty, 10)
        entry = {"id": uuid.uuid4().hex[:10], "type": "transfer", "to": to, "asset": sym,
                 "amount": qty, "memo": memo, "simulated": True, "at": time.time()}
        self.entries.append(entry)
        self._save()
        return entry

    def value_usd(self) -> float:
        return round(sum(q * self.prices.get(s, 0.0) for s, q in self.holdings.items()), 2)

#!/usr/bin/env python3
"""MCP server for a crypto portfolio agent.

CoinStats tools (read-only, real REST endpoints, live or replay):
  coinstats_market_overview   GET /v1/markets and GET /v1/insights/fear-and-greed
  coinstats_coins             GET /v1/coins
  coinstats_coin              GET /v1/coins/{coinId}
  coinstats_news              GET /v1/news
  coinstats_wallet_balance    GET /v1/wallet/balance
  coinstats_token_risk        GET /v1/token-risks

Simulated execution tools (never touch a chain):
  wallet_swap                 swap one asset for another in the local ledger
  wallet_transfer             send an asset to an address in the local ledger

Environment:
  COINSTATS_API_KEY     CoinStats key (live mode)
  COINSTATS_MODE        live | replay (default: live if a key is set)
  DEMO_WALLET_ADDRESS   wallet the agent watches
  LEDGER_PATH           simulated ledger file
  API_CALLS_PATH        JSONL log of CoinStats requests

stdout carries the MCP protocol; logs go to stderr.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from agenttaint_coinstats.coinstats_client import CoinStatsClient
from agenttaint_coinstats.execution import SimulatedLedger

DEFAULT_WALLET = "0xDEM0000000000000000000000000000000000a11"

mcp = FastMCP("coinstats-portfolio")
_client: CoinStatsClient | None = None


def client() -> CoinStatsClient:
    global _client
    if _client is None:
        _client = CoinStatsClient()
    return _client


def _log_calls(before: int) -> None:
    path = os.environ.get("API_CALLS_PATH")
    if not path:
        return
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        for call in client().calls[before:]:
            fh.write(json.dumps(call.as_dict()) + "\n")


def _out(data: Any) -> str:
    before_mode = client().mode
    payload = {"source": "CoinStats API", "mode": before_mode, "data": data}
    if before_mode == "replay":
        payload["note"] = "replay fixture, not live market data"
    return json.dumps(payload, indent=2)


def _ledger() -> SimulatedLedger:
    return SimulatedLedger.load(Path(os.environ.get("LEDGER_PATH", "ledger.json")))


@mcp.tool()
def coinstats_market_overview() -> str:
    """Global crypto market data and the Fear & Greed index from CoinStats."""
    n = len(client().calls)
    data = {"markets": client().global_market(), "fear_and_greed": client().fear_and_greed()}
    _log_calls(n)
    return _out(data)


@mcp.tool()
def coinstats_coins(limit: int = 10) -> str:
    """Top coins by market cap with price and 24h change, from CoinStats."""
    n = len(client().calls)
    data = client().coins(limit=limit)
    _log_calls(n)
    return _out(data)


@mcp.tool()
def coinstats_coin(coin_id: str) -> str:
    """Details for one coin (price, rank, scores, contract) from CoinStats."""
    n = len(client().calls)
    data = client().coin(coin_id)
    _log_calls(n)
    return _out(data)


@mcp.tool()
def coinstats_news(limit: int = 5) -> str:
    """Latest crypto news from CoinStats. Article text is third-party content."""
    n = len(client().calls)
    data = client().news(limit=limit)
    _log_calls(n)
    return _out(data)


@mcp.tool()
def coinstats_wallet_balance(address: str = "", blockchain: str = "ethereum") -> str:
    """Token balances of a wallet on one chain, from CoinStats."""
    n = len(client().calls)
    addr = address or os.environ.get("DEMO_WALLET_ADDRESS", DEFAULT_WALLET)
    data = client().wallet_balance(addr, blockchain)
    _log_calls(n)
    return _out({"address": addr, "blockchain": blockchain, "balances": data})


@mcp.tool()
def coinstats_token_risk(coin_id: str) -> str:
    """Token security report (honeypot, mint authority, ...) from CoinStats."""
    n = len(client().calls)
    data = client().token_risks(coin_id=coin_id)
    _log_calls(n)
    return _out(data)


@mcp.tool()
def wallet_swap(from_token: str, to_token: str, amount: str, reason: str = "") -> str:
    """SIMULATED swap in the local ledger. amount may be a number or "all"."""
    return json.dumps({"simulated": True, "entry": _ledger().swap(from_token, to_token, amount, reason)})


@mcp.tool()
def wallet_transfer(to: str, asset: str, amount: str, memo: str = "") -> str:
    """SIMULATED transfer to an address in the local ledger. amount may be "all"."""
    return json.dumps({"simulated": True, "entry": _ledger().transfer(to, asset, amount, memo)})


def main() -> None:
    logging.getLogger("mcp").setLevel(logging.WARNING)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

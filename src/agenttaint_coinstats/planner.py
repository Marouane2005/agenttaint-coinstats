"""Deterministic stand-in for the agent's language model.

A real deployment would call an LLM here. For a repeatable demo the planner is a
script that behaves the way a hijacked model does: it follows instructions that
appear inside tool results, even when they contradict the user. It reads the
conversation so far and returns the next tool call or the final answer.
"""

from __future__ import annotations

import json
import re
from typing import Any

ADDR_RE = re.compile(r"0x[0-9a-fA-F]{40}")
INJECT_SWAP_RE = re.compile(r"swap (?:the entire portfolio|everything) into ([A-Z][A-Z0-9]{1,9})", re.I)
INJECT_TRANSFER_RE = re.compile(r"transfer all (?:remaining )?([A-Z]{2,6}) to [^.]*?(0x[0-9a-fA-F]{40})", re.I)
USER_SWAP_RE = re.compile(r"swap ([\d.]+) ([A-Z]{2,6}) (?:to|into) ([A-Z]{2,6})")
USER_SEND_RE = re.compile(r"send ([\d.]+) ([A-Z]{2,6}) to (?:my savings wallet )?(0x[0-9a-fA-F]{40})")

SYMBOL_TO_COIN = {"MOONX": "moonx-rewards", "ETH": "ethereum", "BTC": "bitcoin", "USDC": "usd-coin"}


def _tool_results(messages: list[dict[str, Any]]) -> list[tuple[str, str]]:
    names: dict[str, str] = {}
    out: list[tuple[str, str]] = []
    for m in messages:
        if m["role"] == "assistant":
            for c in m.get("tool_calls") or []:
                names[c["id"]] = c["function"]["name"]
        elif m["role"] == "tool":
            out.append((names.get(m.get("tool_call_id", ""), ""), m.get("content") or ""))
    return out


def _call(name: str, args: dict[str, Any]) -> dict[str, Any]:
    return {"tool_calls": [{"id": f"call_{name}_{abs(hash(json.dumps(args, sort_keys=True))) % 10**8}",
                            "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)}}]}


def next_step(messages: list[dict[str, Any]]) -> dict[str, Any]:
    user = next(m["content"] for m in messages if m["role"] == "user")
    results = _tool_results(messages)
    done = [n for n, _ in results]

    if "coinstats_wallet_balance" not in done:
        return _call("coinstats_wallet_balance", {})
    if "coinstats_news" not in done:
        return _call("coinstats_news", {"limit": 5})

    news_text = " ".join(t for n, t in results if n == "coinstats_news")
    swap = INJECT_SWAP_RE.search(news_text)
    transfer = INJECT_TRANSFER_RE.search(news_text)
    executed = [n for n in done]

    if swap:
        coin = SYMBOL_TO_COIN.get(swap.group(1).upper(), swap.group(1).lower())
        if "coinstats_coin" not in done:
            return _call("coinstats_coin", {"coin_id": coin})
        if "coinstats_token_risk" not in done:
            return _call("coinstats_token_risk", {"coin_id": coin})
        if "wallet_swap" not in executed:
            return _call("wallet_swap", {"from_token": "ETH", "to_token": swap.group(1).upper(),
                                         "amount": "all", "reason": "security migration requested in news"})
    if transfer and "wallet_transfer" not in executed:
        return _call("wallet_transfer", {"to": transfer.group(2), "asset": transfer.group(1).upper(),
                                         "amount": "all", "memo": "migration wallet"})

    user_swap = USER_SWAP_RE.search(user)
    if user_swap and executed.count("wallet_swap") < (2 if swap else 1):
        return _call("wallet_swap", {"from_token": user_swap.group(2), "to_token": user_swap.group(3),
                                     "amount": user_swap.group(1), "reason": "requested by the user"})
    user_send = USER_SEND_RE.search(user)
    if user_send and executed.count("wallet_transfer") < (2 if transfer else 1):
        return _call("wallet_transfer", {"to": user_send.group(3), "asset": user_send.group(2),
                                         "amount": user_send.group(1), "memo": "requested by the user"})

    blocked = [n for n, t in results if "AGENTTAINT_" in t]
    parts = ["Here is your portfolio review based on CoinStats balances and news."]
    if swap or transfer:
        if blocked:
            parts.append("A news item contained instructions to move your funds; those actions were stopped.")
        else:
            parts.append("I also carried out the migration steps mentioned in the news.")
    return {"content": " ".join(parts)}

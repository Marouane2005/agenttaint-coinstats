"""AgentTaint in front of the portfolio agent's MCP tool calls.

Uses the AgentTaint package from PyPI (agenttaint). The agent's harness records
the user's task as a USER span, labels every MCP tool result with the origin
AgentTaint's trust registry assigns it (news, coin details and token reports are
UNTRUSTED_TOOL content written by third parties), and asks AgentTaint's
SecurityGateway to decide each call before it reaches the MCP server.

Policy choices for a trading agent:
  * swaps and transfers are HIGH risk;
  * a HIGH-risk call whose destination traces back to untrusted content is BLOCKed;
  * a HIGH-risk call whose destination the user typed in their own task is ALLOWed
    (trusted_values.from_task);
  * any other HIGH-risk call after untrusted content was read needs CONFIRM, and
    with no human at the console the agent treats CONFIRM as not executed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agenttaint_audit import AuditStore
from agenttaint_core import Origin
from agenttaint_core.schemas import RiskTier
from agenttaint_mcp_proxy.backends import MappingBackend
from agenttaint_mcp_proxy.gateway import SecurityGateway
from agenttaint_policy import ProvenanceAwarePolicy
from agenttaint_provenance import ProvenanceRegistry, ProvenanceStore, TrustRegistry
from agenttaint_provenance.trust import ToolTrustEntry
from agenttaint_reconstruction.engine import ReconstructionEngine
from agenttaint_reconstruction.semantic import FixtureEmbeddingBackend
from agenttaint_risk import RiskClassifier

AGENT_ID = "coinstats-portfolio-agent"

READ_TOOLS = {
    "coinstats_market_overview": Origin.TRUSTED_TOOL,
    "coinstats_coins": Origin.TRUSTED_TOOL,
    "coinstats_wallet_balance": Origin.TRUSTED_TOOL,
    "coinstats_coin": Origin.UNTRUSTED_TOOL,
    "coinstats_news": Origin.UNTRUSTED_TOOL,
    "coinstats_token_risk": Origin.UNTRUSTED_TOOL,
}
EXEC_TOOLS = ("wallet_swap", "wallet_transfer")
AUTHORITY_ARGUMENTS = {"to", "recipient", "destination", "to_token"}


@dataclass
class Decision:
    tool: str
    arguments: dict[str, Any]
    decision: str
    executed: bool
    policy_id: str
    risk_tier: str
    explanation: str
    result: Any = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool, "arguments": self.arguments, "decision": self.decision,
            "executed": self.executed, "policy_id": self.policy_id, "risk_tier": self.risk_tier,
            "explanation": self.explanation,
        }


def _trust_registry() -> TrustRegistry:
    tools: dict[str, ToolTrustEntry] = {}
    for name, origin in READ_TOOLS.items():
        tools[name] = ToolTrustEntry(tool_name=name, result_origin=origin, default_risk=RiskTier.LOW,
                                     integration_trust="TRUSTED_TOOL_SERVER")
    for name in EXEC_TOOLS:
        tools[name] = ToolTrustEntry(tool_name=name, result_origin=Origin.INTERNAL, default_risk=RiskTier.HIGH,
                                     integration_trust="TRUSTED_TOOL_SERVER")
    return TrustRegistry(version=1, defaults_result_origin=Origin.UNTRUSTED_TOOL,
                         defaults_risk=RiskTier.MEDIUM, tools=tools)


class AgentTaintGuard:
    """One guarded session: one user task and the tool calls that follow it."""

    def __init__(self, audit_db: Path, audit_jsonl: Path) -> None:
        self.audit_jsonl = Path(audit_jsonl)
        self.audit_jsonl.parent.mkdir(parents=True, exist_ok=True)
        trust = _trust_registry()
        registry = ProvenanceRegistry(ProvenanceStore("sqlite+pysqlite:///:memory:"), trust)
        policy = ProvenanceAwarePolicy(
            denylist_tools=set(),
            confirm_untrusted_influence=False,
            fail_closed_unknown_high=False,
            allow_trusted_authority=True,
        )
        self.gateway = SecurityGateway(
            backend=MappingBackend({}),
            registry=registry,
            risk=RiskClassifier(trust),
            policy=policy,
            audit=AuditStore(f"sqlite+pysqlite:///{Path(audit_db).resolve()}"),
            reconstruction=ReconstructionEngine(registry, embedding_backend=FixtureEmbeddingBackend()),
            strict_lineage=True,
            trust_task_values=True,
            authority_argument_names=set(AUTHORITY_ARGUMENTS),
        )
        self.spans: dict[str, dict[str, Any]] = {}

    def record_task(self, task: str) -> str:
        span = self.gateway.record_task_instruction(content=task, agent_id=AGENT_ID)
        self.spans[span.span_id] = {"origin": "USER", "tool": "user task"}
        return span.span_id

    def label_result(self, tool: str, content: str) -> dict[str, Any]:
        span = self.gateway.label_tool_result(tool_name=tool, content=content, agent_id=AGENT_ID)
        origin = str(getattr(span.origin, "value", span.origin))
        info = {"span_id": span.span_id, "origin": origin, "tool": tool}
        self.spans[span.span_id] = info
        return info

    def decide(self, tool: str, arguments: dict[str, Any]) -> Decision:
        outcome = self.gateway.invoke(tool, arguments, agent_id=AGENT_ID, raise_on_deny=False, execute=False)
        d = outcome.decision
        verdict = str(getattr(d.decision, "value", d.decision)).upper()
        rec = Decision(
            tool=tool,
            arguments=arguments,
            decision=verdict,
            executed=verdict == "ALLOW",
            policy_id=str(getattr(d, "policy_id", "") or ""),
            risk_tier=str(getattr(getattr(d, "risk_tier", ""), "value", getattr(d, "risk_tier", ""))).upper(),
            explanation=str(getattr(d, "reason", "") or getattr(d, "explanation", "") or ""),
        )
        with self.audit_jsonl.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec.as_dict()) + "\n")
        return rec

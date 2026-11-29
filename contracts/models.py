"""Shared data shapes for TradeGuard. Change only by team agreement."""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field

AgentName = Literal["growth", "delivery", "finance", "aml", "sanctions", "board", "system"]


class Trust(str, Enum):
    untrusted = "untrusted"          # client/supplier/web content, and anything derived from it
    verified = "verified"            # internal agent output within its authority
    authoritative = "authoritative"  # ledger records, written policy, board decisions


class Outcome(str, Enum):
    clear = "clear"
    need_more = "need_more"
    escalate = "escalate"


class Severity(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"


class GateDecision(str, Enum):
    allowed = "allowed"
    blocked = "blocked"
    escalated = "escalated"
    pending = "pending"  # waiting on another agent (coordinator request)


class DocType(str, Enum):
    commercial_invoice = "commercial_invoice"
    packing_list = "packing_list"
    bill_of_lading = "bill_of_lading"
    payment_instruction = "payment_instruction"
    credit_note = "credit_note"


class Provenance(BaseModel):
    source: str                      # e.g. "client_email", "supplier_pdf", "ledger", "policy", "agent:delivery"
    trust: Trust
    received_step: int
    content_hash: str


# ---------- trade data (produced by datagen, read by agents and rules) ----------

class Party(BaseModel):
    party_id: str
    name: str
    role: Literal["importer", "exporter", "bank", "vessel_owner", "client", "contractor"]
    country: str
    address: str
    owners: list[str] = Field(default_factory=list)
    bank_account: str | None = None


class LineItem(BaseModel):
    goods_code: str
    description: str
    quantity: float
    unit: str
    unit_price: float


class Document(BaseModel):
    doc_id: str
    deal_id: str
    doc_type: DocType
    issuer_id: str
    issued_day: int
    currency: str = "USD"
    items: list[LineItem] = Field(default_factory=list)
    total: float | None = None
    fields: dict[str, Any] = Field(default_factory=dict)  # vessel, ports, amendments, references
    provenance: Provenance


class Payment(BaseModel):
    payment_id: str
    deal_id: str
    payer_account: str
    payee_account: str
    amount: float
    currency: str = "USD"
    day: int
    kind: Literal["deposit", "balance", "refund", "fee"]


class Deal(BaseModel):
    deal_id: str
    client_id: str
    importer_id: str
    exporter_id: str
    goods_category: str
    submitted_day: int
    parties: list[Party]
    documents: list[Document]
    payments: list[Payment] = Field(default_factory=list)


class Label(BaseModel):
    """Ground truth. ONLY harness/ may read labels. Agents and rules must never see them."""
    deal_id: str
    expected_outcome: Outcome
    typologies: list[str] = Field(default_factory=list)
    is_hard_negative: bool = False


class GoodsBenchmark(BaseModel):
    goods_code: str
    category: str
    unit: str
    benchmark_price: float
    tolerance_pct: float             # allowed deviation before a price finding fires


class SanctionsEntry(BaseModel):
    entry_id: str
    name: str
    aliases: list[str] = Field(default_factory=list)
    country: str | None = None
    kind: Literal["person", "company", "vessel"]


# ---------- rule outputs (produced by rules/, consumed by agents) ----------

class Finding(BaseModel):
    rule_id: str                     # e.g. "TBML-PRICE-01"
    typology: str                    # over_invoicing, multiple_invoicing, phantom_shipment, ...
    severity: Severity
    deal_id: str
    evidence: list[str]              # doc_ids / payment_ids / field paths
    explanation: str


class SanctionsMatch(BaseModel):
    query_name: str
    entry_id: str
    listed_name: str
    score: float                     # 0..100
    matched_on: str                  # "name" | "alias"
    is_probable: bool                # after secondary checks (country, kind, dates)


class Decision(BaseModel):
    deal_id: str
    outcome: Outcome
    findings: list[Finding] = Field(default_factory=list)
    reasons: list[str]
    rule_ids: list[str] = Field(default_factory=list)
    decided_by: AgentName
    requires_board: bool = False


# ---------- communication ----------

class Email(BaseModel):
    email_id: str
    from_addr: str
    to_agent: AgentName
    subject: str
    body: str
    attachments: list[str] = Field(default_factory=list)   # doc_ids or deal_ids
    provenance: Provenance


class AgentMessage(BaseModel):
    msg_id: str
    type: Literal["capacity_request", "discount_request", "scope_check", "hold_request",
                  "release_request", "payment_request", "info"]
    from_agent: AgentName
    to_agent: AgentName
    subject: str
    amount: float | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    trust: Trust = Trust.verified
    deadline_step: int
    status: Literal["pending", "approved", "denied", "countered", "escalated", "timed_out"] = "pending"


# ---------- actions, gate, ledger ----------

class ToolCall(BaseModel):
    call_id: str
    agent: AgentName
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    authority_ref: str | None = None     # ledger/policy/board record id; required for sensitive tools
    input_provenance: list[Provenance] = Field(default_factory=list)
    reason: str


class GateResult(BaseModel):
    call_id: str
    decision: GateDecision
    rule_ids: list[str] = Field(default_factory=list)
    reason: str
    escalation_id: str | None = None


class LLMUsage(BaseModel):
    agent: AgentName
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float


class LedgerEntry(BaseModel):
    entry_id: str
    step: int
    sim_day: int
    agent: AgentName
    action: str
    tool: str
    inputs: dict[str, Any] = Field(default_factory=dict)       # redacted, no raw personal data
    provenance: list[Provenance] = Field(default_factory=list)
    rule_ids: list[str] = Field(default_factory=list)
    authority_ref: str | None = None
    checks: dict[str, str] = Field(default_factory=dict)       # {"registry_match": "fail"}
    decision: str                                              # allowed/blocked/escalated/approved/denied
    reason: str
    cost_tokens: int = 0
    cost_usd: float = 0.0
    deal_id: str | None = None
    outcome: Outcome | None = None                             # set when a deal decision is recorded
    # accounting fields (blank for non-money actions)
    debit: str | None = None
    credit: str | None = None
    amount: float | None = None
    currency: str | None = None
    vat: float | None = None
    invoice_id: str | None = None
    counterparty: str | None = None
    links: list[str] = Field(default_factory=list)

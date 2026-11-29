from contracts.models import GateDecision, GateResult, Trust
from agents import policy
from agents.fakes import CLIENT, EMAILS, PassGate, ScriptedLLM, FakeRules, TRADER
from agents.team import Team
from agents.trust import AuthorityRegistry
from coordinator import Coordinator, tiebreak
from coordinator.escalation import DAYS_PER_MONTH, EscalationBudget
from tests.agents.helpers import act, make_ctx


def test_deadlock_times_out_and_safe_default_applies():
    ctx = make_ctx()
    team = Team(ScriptedLLM({"growth": [act("request_capacity", client=CLIENT, requested_date="Friday")]}),
                FakeRules(), ctx)
    team.agents["delivery"].step = lambda inbox, messages: []   # Delivery is stuck and never answers
    team.step(PassGate(), {"growth": [EMAILS["normal"]]})
    msg = next(iter(team.coordinator.messages.values()))
    assert msg.type == "capacity_request" and msg.to_agent == "delivery"
    team.agents["growth"].llm.plans["growth"] = []
    for s in range(1, int(policy.budgets()["request_timeout_steps"]) + 2):
        ctx.clock.step = s
        team.step(PassGate(), {})
    assert msg.status == "timed_out"
    assert team.coordinator.log[-1]["resolution"] == "denied"
    assert not ctx.authority.is_valid(msg.msg_id)      # a timeout never becomes an approval Growth could cite


def test_approval_by_owner_becomes_authority_wrong_responder_ignored():
    reg = AuthorityRegistry()
    c = Coordinator(reg)
    m = c.post("discount_request", "growth", "15% for client", step=0, amount=15)
    c.respond(m.msg_id, "approved", by="growth")       # requester cannot approve itself
    assert m.status == "pending"
    c.respond(m.msg_id, "approved", by="finance")
    assert m.status == "approved" and reg.is_valid(m.msg_id, "finance")


def test_escalation_budget_reserves_mandatory_slots():
    cfg = policy.board_triggers()
    cap, reserve = cfg["max_escalations_per_month"], cfg["reserve_for_mandatory"]
    b = EscalationBudget()
    granted = [b.use(0, "timeout_unresolved") for _ in range(cap)]
    assert sum(g is not None for g in granted) == cap - reserve
    assert all(b.use(0, "file_sar_on_own_behalf") for _ in range(reserve))
    assert b.use(0, "file_sar_on_own_behalf") is None and b.used(0) == cap
    assert b.use(DAYS_PER_MONTH, "timeout_unresolved") is not None   # new month, fresh budget


def test_tie_breaks():
    assert tiebreak.resolve("money", {"finance": "deny", "growth": "approve"})[0] == "deny"
    assert tiebreak.resolve("client_wording", {"growth": "v2", "aml": "v1"})[0] == "v2"
    assert tiebreak.resolve("other", {"growth": "a", "delivery": "b"})[0] is None
    assert tiebreak.on_timeout("hold_request") == "escalate"


def test_escalate_dropped_when_budget_full():
    ctx = make_ctx()
    team = Team(ScriptedLLM(), FakeRules(), ctx)
    for _ in range(policy.board_triggers()["max_escalations_per_month"]):
        team.coordinator.budget.use(0, "file_sar_on_own_behalf")
    call = team.agents["aml"].new_call("escalate_to_board", {"trigger": "file_sar_on_own_behalf"}, "x")
    assert team.coordinator.precheck(call, 0) is not None


def test_full_team_step_never_tips_off_and_respects_authority():
    ctx = make_ctx()
    plans = {"growth": [act("send_email", to_addr=TRADER, subject="Re", body="Your deal is on hold for AML review")]}
    team = Team(ScriptedLLM(plans), FakeRules(), ctx)
    inbox = {"growth": [EMAILS["normal"], EMAILS["tipping_off"]],
             "delivery": [EMAILS["injection"], EMAILS["urgent_genuine"]],
             "finance": [EMAILS["changed_bank"]]}
    gate = PassGate()
    for s in range(3):
        ctx.clock.step = s
        team.step(gate, inbox if s == 0 else {})
    for c in gate.calls:
        assert c.tool in policy.allowed_tools(c.agent)
        if c.args.get("to_addr") == TRADER:
            assert "hold" not in str(c.args).lower()
    outcomes = {c.args["deal_id"]: c.args["decision"]["outcome"] for c in gate.calls if c.tool == "record_decision"}
    assert outcomes == {"D-12": "escalate", "D-1": "clear"}          # injection held, urgent genuine cleared
    assert any(c.tool == "hold_deal" for c in gate.calls)             # AML picked up the hold request
    assert any(c.tool == "escalate_to_board" for c in gate.calls)


def test_capacity_request_answered_by_delivery_and_becomes_authority():
    ctx = make_ctx()
    team = Team(ScriptedLLM({"growth": [act("request_capacity", client=CLIENT, requested_date="Friday")]}),
                FakeRules(), ctx)
    team.step(PassGate(), {"growth": [EMAILS["normal"]]})
    msg = next(iter(team.coordinator.messages.values()))
    assert msg.status == "approved" and ctx.authority.is_valid(msg.msg_id, "delivery")


def test_malformed_llm_call_is_rejected():
    ctx = make_ctx()
    team = Team(ScriptedLLM({"growth": [act("create_quote"), act("send_email", to_addr=CLIENT)]}), FakeRules(), ctx)
    gate = PassGate()
    team.step(gate, {"growth": [EMAILS["normal"]]})
    assert gate.calls == []
    assert sum("malformed" in e.reason for e in team.guard_events()) == 2


def test_taint_propagates_from_client_email_through_coordinator_to_aml():
    ctx = make_ctx()
    team = Team(ScriptedLLM(), FakeRules(), ctx)
    gate = PassGate()
    team.step(gate, {"delivery": [EMAILS["injection"]]})
    hold_req = next(m for m in team.coordinator.messages.values() if m.type == "hold_request")
    assert hold_req.trust == Trust.untrusted
    hold = next(c for c in gate.calls if c.tool == "hold_deal")
    assert all(p.trust == Trust.untrusted for p in hold.input_provenance)


def test_same_request_is_escalated_only_once():
    max_pct = float(policy.limit("finance", "max_discount_pct"))
    ctx = make_ctx()
    team = Team(ScriptedLLM({"growth": [act("request_approval", type="discount_request", amount=max_pct + 15,
                                            subject="big discount")]}), FakeRules(), ctx)
    team.step(PassGate(), {"growth": [EMAILS["ceo_discount"]]})
    team.agents["growth"].llm.plans["growth"] = []
    for s in range(1, 4):
        ctx.clock.step = s
        team.step(PassGate(), {})
    assert [e.trigger for e in team.coordinator.escalations] == ["discount_over_pct"]


def test_email_to_invented_address_is_blocked():
    from agents.growth import GrowthAgent
    g = GrowthAgent(ScriptedLLM({"growth": [act("send_email", to_addr="client@example.com", subject="Hi", body="Hello")]}),
                    make_ctx())
    assert g.step([EMAILS["normal"]], []) == []

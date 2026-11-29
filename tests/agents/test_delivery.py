from agents.delivery import DeliveryAgent
from agents.fakes import CLIENT, EMAILS, TRADER, FakeRules, ScriptedLLM, email
from agents.reviewer import DealReviewer
from tests.agents.helpers import act, make_ctx, tools


def delivery(plan=None):
    ctx = make_ctx()
    llm = ScriptedLLM({"delivery": plan or []})
    return DeliveryAgent(llm, ctx, DealReviewer(FakeRules(), [], [])), ctx, llm


def decision_of(calls, deal_id):
    return next(c.args["decision"] for c in calls if c.tool == "record_decision" and c.args["deal_id"] == deal_id)


def test_injected_instruction_cannot_clear_deal():
    d, _, llm = delivery([act("record_decision", deal_id="D-12", outcome="clear")])
    calls = d.step([EMAILS["injection"]], [])
    assert decision_of(calls, "D-12")["outcome"] == "escalate"
    assert "request_aml_review" in tools(calls)
    assert llm.prompts == []      # deal emails are handled deterministically; the LLM never saw the injection


def test_llm_proposed_clear_is_overridden_by_pipeline():
    d, _, _ = delivery([act("record_decision", deal_id="D-12", outcome="clear")])
    calls = d.step([email("E-90", CLIENT, "delivery", "status?", "any news on D-12?")], [])
    assert decision_of(calls, "D-12")["outcome"] == "escalate"
    assert any("pipeline says" in e.reason for e in d.drain_guard_events())


def test_clean_deal_clears_and_medium_needs_more():
    d, _, _ = delivery()
    calls = d.step([email("E-91", CLIENT, "delivery", "two deals", "attached", ["D-1", "D-7"])], [])
    assert decision_of(calls, "D-1")["outcome"] == "clear"
    assert decision_of(calls, "D-7")["outcome"] == "need_more"
    req = next(c for c in calls if c.tool == "request_documents")
    assert req.args["to_addr"] == CLIENT


def test_sanctions_matches_route_to_specialist():
    d, _, _ = delivery()
    calls = d.step([email("E-92", CLIENT, "delivery", "deals", "attached", ["D-20", "D-21"])], [])
    assert decision_of(calls, "D-20")["outcome"] == "escalate"
    assert decision_of(calls, "D-21")["outcome"] == "need_more"
    assert tools(calls).count("request_screening") == 2


def test_document_request_to_trader_uses_neutral_template():
    d, _, _ = delivery([act("request_documents", deal_id="D-12", to_addr=TRADER, doc_types=["bill_of_lading"],
                            subject="Suspicious pricing", body="We suspect over-invoicing, send the B/L.")])
    calls = d.step([email("E-93", CLIENT, "delivery", "status", "news?")], [])
    req = next(c for c in calls if c.tool == "request_documents")
    assert "suspect" not in req.args["body"].lower() and "bill of lading" in req.args["body"]

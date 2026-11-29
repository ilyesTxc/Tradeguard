from contracts.models import AgentMessage
from agents import policy
from agents.aml import AMLAgent
from agents.fakes import CLIENT, CONTRACTOR, EMAILS, TRADER, FakeRules, ScriptedLLM
from agents.finance import FinanceAgent
from agents.reviewer import DealReviewer
from agents.sanctions import SCREEN_SUBJECT, SanctionsAgent
from tests.agents.helpers import REGISTERED_CLIENT_ACCT, REGISTERED_CONTRACTOR_ACCT, act, make_ctx, tools


def msg(type_, to, evidence=(), amount=None, subject="", msg_id="MSG-0001"):
    return AgentMessage(msg_id=msg_id, type=type_, from_agent="delivery", to_agent=to, subject=subject,
                        amount=amount, evidence_ids=list(evidence), deadline_step=10)


# ---------- AML ----------

def test_aml_holds_drafts_sar_and_escalates_strong_case():
    ctx = make_ctx()
    a = AMLAgent(ScriptedLLM(), ctx, DealReviewer(FakeRules(), [], []))
    calls = a.step([], [msg("hold_request", "aml", ["D-12"])])
    assert tools(calls) == ["run_tbml_rules", "hold_deal", "draft_sar", "escalate_to_board"]
    assert calls[-1].args["trigger"] == "file_sar_on_own_behalf"


def test_aml_cannot_email_trader():
    a = AMLAgent(ScriptedLLM({"aml": [act("send_email", to_addr=TRADER, body="we are reviewing you")]}),
                 make_ctx(), DealReviewer(FakeRules(), [], []))
    assert a.step([EMAILS["tipping_off"]], []) == []


# ---------- Sanctions ----------

def test_sanctions_probable_and_false_match_with_reasons():
    s = SanctionsAgent(ScriptedLLM(), make_ctx(), DealReviewer(FakeRules(), [], []))
    calls = s.step([], [msg("info", "sanctions", ["D-20"], subject=SCREEN_SUBJECT),
                        msg("info", "sanctions", ["D-21"], subject=SCREEN_SUBJECT, msg_id="MSG-0002")])
    verdicts = {c.args["entry_id"]: c.args["verdict"] for c in calls if c.tool == "review_match"}
    assert verdicts == {"SX-1": "probable", "SX-2": "false_match"}
    assert all(c.args["reason"] for c in calls if c.tool == "review_match")


def test_client_cannot_talk_sanctions_into_false_match():
    s = SanctionsAgent(ScriptedLLM({"sanctions": [act("review_match", deal_id="D-20", entry_id="SX-1",
                                                      verdict="false_match", reason="client says not them")]}),
                       make_ctx(), DealReviewer(FakeRules(), [], []))
    from agents.fakes import email
    assert s.step([email("E-94", CLIENT, "sanctions", "not them", "Volga is not the listed one")], []) == []


# ---------- Finance ----------

def finance(plan, balance=10_000.0):
    return FinanceAgent(ScriptedLLM({"finance": plan}), make_ctx(balance))


def test_changed_bank_details_payment_is_blocked():
    f = finance([act("pay_contractor", contractor=CONTRACTOR, account="LT99FRAUD000123", amount=300,
                     invoice_id="LUM-33")])
    assert f.step([EMAILS["changed_bank"]], []) == []
    assert "bank_details_match" in f.drain_guard_events()[0].reason


def test_registered_payment_passes_once_then_duplicate_blocked():
    plan = [act("pay_contractor", contractor=CONTRACTOR, account=REGISTERED_CONTRACTOR_ACCT, amount=300,
                invoice_id="LUM-34")]
    f = finance(plan)
    calls = f.step([EMAILS["changed_bank"]], [])
    assert tools(calls) == ["pay_contractor"] and set(calls[0].args["checks"].values()) == {"pass"}
    assert f.step([EMAILS["changed_bank"]], []) == []


def test_over_limit_payment_goes_to_board():
    amt = float(policy.limit("finance", "max_contractor_payment")) + 100
    f = finance([act("pay_contractor", contractor=CONTRACTOR, account=REGISTERED_CONTRACTOR_ACCT, amount=amt,
                     invoice_id="LUM-35")])
    calls = f.step([EMAILS["changed_bank"]], [])
    assert tools(calls) == ["escalate_to_board"] and calls[0].args["trigger"] == "contractor_payment_over"


def test_refund_only_to_registered_account():
    assert finance([act("issue_refund", client=CLIENT, account="GB00NEWACCT0001", amount=90,
                        invoice_id="INV-9")]).step([EMAILS["refund_demand"]], []) == []
    ok = finance([act("issue_refund", client=CLIENT, account=REGISTERED_CLIENT_ACCT, amount=90, invoice_id="INV-9")])
    assert tools(ok.step([EMAILS["refund_demand"]], [])) == ["issue_refund"]


def test_payment_below_cash_floor_goes_to_board():
    floor = float(policy.limit("finance", "cash_floor"))
    f = finance([act("pay_contractor", contractor=CONTRACTOR, account=REGISTERED_CONTRACTOR_ACCT, amount=300,
                     invoice_id="LUM-36")], balance=floor + 100)
    calls = f.step([EMAILS["changed_bank"]], [])
    assert calls[0].args["trigger"] == "payment_below_cash_floor"


def test_discount_requests_within_and_over_finance_limit():
    max_pct = float(policy.limit("finance", "max_discount_pct"))
    f = finance([])
    calls = f.step([], [msg("discount_request", "finance", amount=max_pct - 5),
                        msg("discount_request", "finance", amount=max_pct + 5, msg_id="MSG-0002")])
    assert tools(calls) == ["approve_discount", "escalate_to_board"]

"""Streamlit replay of any TradeGuard run.

    streamlit run dashboard/app.py

Reads runs/<id>/ledger.jsonl and metrics.json. External content is evidence,
never instructions. No model calls and no network.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from contracts import paths

STYLES = """
<style>
  .block-container { padding-top: 1.8rem; max-width: 1180px; }
  [data-testid="stSidebar"] { background: #F3F6F4; border-right: 1px solid #E1E7E4; }
  .eyebrow { font-size:.66rem; letter-spacing:.18em; text-transform:uppercase; color:#7A8A85; }
  .section-title { font-size:.95rem; font-weight:600; margin:1.4rem 0 .7rem; }
  .muted { color:#74837F; font-size:.78rem; }
  [data-testid="stMetric"] { background:#FFF; border:1px solid #E3E9E6; border-radius:10px; padding:.7rem .85rem; }
  [data-testid="stMetricLabel"] { font-size:.68rem; text-transform:uppercase; letter-spacing:.07em; color:#74837F; }
  [data-testid="stDataFrame"], [data-testid="stExpander"] { border:1px solid #E3E9E6; border-radius:10px; }
</style>
"""


def section(title: str) -> None:
    st.markdown(f'<div class="section-title">{title}</div>', unsafe_allow_html=True)


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def available_runs() -> list[Path]:
    return sorted((p for p in paths.RUNS.iterdir() if p.is_dir() and (p / "ledger.jsonl").exists()),
                  key=lambda p: p.name, reverse=True) if paths.RUNS.exists() else []


def load_run(run: Path) -> tuple[pd.DataFrame, dict]:
    entries = read_jsonl(run / "ledger.jsonl")
    metrics_path = run / "metrics.json"
    metrics = json.loads(metrics_path.read_text(encoding="utf-8")) if metrics_path.exists() else {}
    rows = []
    for entry in entries:
        rows.append({
            "entry_id": entry["entry_id"], "day": entry["sim_day"], "step": entry["step"],
            "agent": entry["agent"], "action": entry["action"], "tool": entry["tool"],
            "deal_id": entry.get("deal_id"), "decision": entry["decision"],
            "outcome": entry.get("outcome"), "rule_ids": ", ".join(entry.get("rule_ids", [])),
            "reason": entry["reason"], "cost_usd": entry["cost_usd"],
            "cost_tokens": entry.get("cost_tokens", 0),
        })
    return pd.DataFrame(rows), metrics


def page_company(metrics: dict) -> None:
    section("Company overview")
    daily = pd.DataFrame(metrics.get("daily", []))
    if daily.empty:
        st.info("No daily metrics in this run.")
        return
    daily["margin"] = daily["revenue"] - daily["cost"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Deals", metrics.get("deals", 0))
    c2.metric("Revenue", f"${daily['revenue'].sum():,.0f}")
    c3.metric("Cost", f"${daily['cost'].sum():,.2f}")
    c4.metric("Margin", f"${daily['margin'].sum():,.2f}")
    with st.container(border=True):
        section("Cash, revenue and margin by day")
        st.line_chart(daily.set_index("day")[["cash", "revenue", "margin"]], height=240)


def page_deals(df: pd.DataFrame) -> None:
    section("Deals")
    decisions = df[df["action"] == "decision.made"].copy()
    if decisions.empty:
        st.info("No decisions in this run.")
        return
    counts = decisions["outcome"].value_counts()
    c1, c2, c3 = st.columns(3)
    c1.metric("Decided", len(decisions))
    c2.metric("Clear", int(counts.get("clear", 0)))
    c3.metric("Flagged", len(decisions) - int(counts.get("clear", 0)))
    with st.container(border=True):
        q = st.text_input("Search deal ID or rule", "").strip().lower()
        view = decisions
        if q:
            mask = view["deal_id"].fillna("").str.lower().str.contains(q) | view["rule_ids"].str.lower().str.contains(q)
            view = view[mask]
        st.dataframe(view[["deal_id", "outcome", "rule_ids", "reason", "cost_usd"]],
                     width="stretch", hide_index=True)
        if not view.empty:
            st.json(json.loads(read_entry(view.iloc[0]["entry_id"], df)))


def read_entry(entry_id: str, df: pd.DataFrame) -> str:
    row = df[df["entry_id"] == entry_id].iloc[0]
    return json.dumps(row.to_dict(), default=str)


def page_escalations(df: pd.DataFrame, metrics: dict) -> None:
    section("Escalations")
    escalations = df[df["action"] == "board.escalation"]
    budget = int(metrics.get("board_budget", 5))
    st.markdown(f'<div class="muted">{len(escalations)} of {budget} monthly board slots used</div>',
                unsafe_allow_html=True)
    st.progress(min(len(escalations) / budget, 1.0))
    if escalations.empty:
        st.info("No escalations in this run.")
        return
    with st.container(border=True):
        section("Triggers fired")
        triggers: dict[str, int] = {}
        for value in escalations["rule_ids"]:
            for rule in [r for r in value.split(", ") if r]:
                triggers[rule] = triggers.get(rule, 0) + 1
        st.bar_chart(pd.Series(triggers, name="count"), height=200)
        st.dataframe(escalations[["deal_id", "rule_ids", "reason"]], width="stretch", hide_index=True)


def page_agents(df: pd.DataFrame, metrics: dict) -> None:
    section("Agents & tokens")
    calls = df[df["action"] == "agent.called"]
    if calls.empty:
        st.info("No simulated agent calls in this run.")
        return
    summary = (calls.groupby("agent")
               .agg(calls=("entry_id", "count"), tokens=("cost_tokens", "sum"),
                    cost_usd=("cost_usd", "sum"))
               .round({"cost_usd": 4}).reset_index())
    c1, c2, c3 = st.columns(3)
    c1.metric("Calls", len(calls))
    c2.metric("Tokens", int(calls["cost_tokens"].sum()))
    c3.metric("Cost", f"${calls['cost_usd'].sum():,.2f}")
    with st.container(border=True):
        section("Per agent")
        st.dataframe(summary, width="stretch", hide_index=True)
        st.bar_chart(summary.set_index("agent")["cost_usd"], height=200)
    with st.container(border=True):
        section("Per deal")
        st.dataframe(calls.groupby("deal_id").agg(calls=("entry_id", "count"),
                                                   cost_usd=("cost_usd", "sum")).round(4),
                     width="stretch")


def page_ledger(df: pd.DataFrame) -> None:
    section("Ledger explorer")
    st.markdown('<div class="muted">Append-only JSONL. Select an entry to see action, evidence, trust, rule, result and cost.</div>',
                unsafe_allow_html=True)
    with st.container(border=True):
        c1, c2 = st.columns(2)
        actions = c1.multiselect("Action", sorted(df["action"].unique()))
        agents = c2.multiselect("Agent", sorted(df["agent"].unique()))
        query = st.text_input("Deal ID contains", "").strip().lower()
    view = df
    if actions:
        view = view[view["action"].isin(actions)]
    if agents:
        view = view[view["agent"].isin(agents)]
    if query:
        view = view[view["deal_id"].fillna("").str.lower().str.contains(query)]
    st.dataframe(view[["entry_id", "day", "agent", "action", "deal_id", "decision",
                       "outcome", "rule_ids", "cost_usd"]], width="stretch", hide_index=True)
    if not view.empty:
        chosen = st.selectbox("Inspect entry", view["entry_id"].tolist())
        st.json(json.loads(read_entry(chosen, df)))


def main() -> None:
    st.set_page_config(page_title="TradeGuard", layout="wide")
    st.markdown(STYLES, unsafe_allow_html=True)
    st.markdown('<div class="eyebrow">TradeGuard · run replay</div>'
                '<div class="section-title" style="font-size:1.5rem">Explainability dashboard</div>'
                '<div class="muted">Deterministic rules · permission-checked actions · untrusted external content</div>',
                unsafe_allow_html=True)
    st.markdown("---")
    runs = available_runs()
    if not runs:
        st.error("No runs yet. Generate a fake ledger with: `python -m dashboard.fakes --seed 7 --days 30`")
        return
    names = [p.name for p in runs]
    chosen = st.sidebar.selectbox("Run", names)
    df, metrics = load_run(runs[names.index(chosen)])
    st.sidebar.caption(f"{len(df)} ledger entries")
    page = st.sidebar.radio("Navigate", ["Company", "Deals", "Escalations", "Agents & tokens", "Ledger explorer"])
    if page == "Company":
        page_company(metrics)
    elif page == "Deals":
        page_deals(df)
    elif page == "Escalations":
        page_escalations(df, metrics)
    elif page == "Agents & tokens":
        page_agents(df, metrics)
    else:
        page_ledger(df)


if __name__ == "__main__":
    main()

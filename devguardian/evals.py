"""Offline evaluation of RCA quality.

Each line of the dataset is one labelled incident:

    {"id": "...", "logs": ["<log line>", ...],
     "expected_runbook": "db-connection-pool.md",
     "expected_service": "payments-api",
     "must_mention": ["connection pool", "max_connections"]}

Metrics per incident:
* retrieval_hit   - expected runbook is in the retrieved set
* service_correct - expected service is in affected_services
* keyword_recall  - share of must_mention phrases found in the root cause + actions
* judge_score     - optional 1-5 grade from an LLM judge (normalised to 0-1)

An incident passes when retrieval hits, the service is right and keyword_recall >= 0.5.
Run this before shipping a prompt or model change and compare against the last run.
"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from . import anomaly
from .ingest import parse_lines
from .llm import LLM
from .rag import RunbookIndex
from .rca import analyze, build_query

JUDGE_PROMPT = """Grade this root-cause analysis for an incident from 1 (useless or wrong) to 5 (correct, specific, actionable).
Reference notes from the engineer who resolved it: {notes}
Analysis: {analysis}
Reply with JSON: {{"score": <1-5>, "reason": "<one sentence>"}}"""


def _judge(llm: LLM, notes: str, analysis: str) -> float | None:
    try:
        resp = llm.chat([{"role": "user", "content": JUDGE_PROMPT.format(notes=notes, analysis=analysis)}], json_mode=True)
        score = float(json.loads(resp.text)["score"])
        return (min(max(score, 1), 5) - 1) / 4
    except Exception:
        return None


def run_eval(dataset: str | Path, index: RunbookIndex, llm: LLM, judge: bool = False) -> dict:
    rows = [json.loads(l) for l in Path(dataset).read_text(encoding="utf-8").splitlines() if l.strip()]
    results = []
    for row in rows:
        records = list(parse_lines(row["logs"]))
        found = anomaly.detect(records, window=timedelta(seconds=row.get("window", 60)))
        retrieved = [c.source for c, _ in index.search_documents(build_query(found), k=3)] if found else []
        try:
            report, _ = analyze(found, index, llm)
        except Exception as e:  # count model failures as failures, don't crash the run
            results.append({"id": row["id"], "error": str(e), "passed": False})
            continue
        text = (report.probable_root_cause + " " + " ".join(report.recommended_actions)).lower()
        must = row.get("must_mention", [])
        recall = sum(m.lower() in text for m in must) / len(must) if must else 1.0
        res = {
            "id": row["id"],
            "anomalies": len(found),
            "retrieval_hit": row["expected_runbook"] in retrieved,
            "service_correct": row["expected_service"] in report.affected_services,
            "keyword_recall": round(recall, 2),
        }
        if judge and row.get("notes"):
            res["judge_score"] = _judge(llm, row["notes"], report.model_dump_json())
        res["passed"] = res["retrieval_hit"] and res["service_correct"] and recall >= 0.5
        results.append(res)

    n = len(results) or 1
    ok = [r for r in results if "error" not in r]
    summary = {
        "incidents": len(results),
        "pass_rate": round(sum(r["passed"] for r in results) / n, 3),
        "retrieval_hit_rate": round(sum(r["retrieval_hit"] for r in ok) / n, 3),
        "service_accuracy": round(sum(r["service_correct"] for r in ok) / n, 3),
        "mean_keyword_recall": round(sum(r["keyword_recall"] for r in ok) / n, 3),
        "errors": len(results) - len(ok),
        "results": results,
    }
    judged = [r["judge_score"] for r in ok if r.get("judge_score") is not None]
    if judged:
        summary["mean_judge_score"] = round(sum(judged) / len(judged), 3)
    return summary

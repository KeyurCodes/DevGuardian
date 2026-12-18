import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from devguardian import anomaly
from devguardian.ingest import load_logs
from devguardian.integrations.slack import build_payload
from devguardian.llm import LLMResponse, OfflineLLM
from devguardian.rag import RunbookIndex
from devguardian.rca import analyze

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def setup():
    records = load_logs(ROOT / "samples" / "payments-db-pool.log")
    return anomaly.detect(records), RunbookIndex.from_dir(ROOT / "runbooks")


def test_offline_pipeline_produces_valid_report(setup):
    found, idx = setup
    report, calls = analyze(found, idx, OfflineLLM())
    assert "payments-api" in report.affected_services
    assert report.runbook_refs[0] == "db-connection-pool.md"
    assert len(calls) == 1
    assert build_payload(report)["blocks"][0]["type"] == "header"


class FlakyLLM:
    """Returns broken JSON first, then a valid answer - exercises the repair loop."""

    def __init__(self):
        self.n = 0
        self.seen = []

    def chat(self, messages, **_):
        self.seen.append(messages)
        self.n += 1
        if self.n == 1:
            return LLMResponse('{"title": "x", "severity": "catastrophic"}')
        good = {
            "title": "DB pool exhausted", "severity": "high", "affected_services": ["payments-api"],
            "probable_root_cause": "Slow query", "recommended_actions": ["Cancel it"], "confidence": 0.7,
        }
        return LLMResponse("```json\n" + json.dumps(good) + "\n```")


def test_invalid_output_is_repaired(setup):
    found, idx = setup
    llm = FlakyLLM()
    report, calls = analyze(found, idx, llm)
    assert report.severity == "high" and len(calls) == 2
    assert "failed validation" in llm.seen[1][-1]["content"]


def test_gives_up_after_retries(setup):
    found, idx = setup

    class Broken:
        def chat(self, messages, **_):
            return LLMResponse("I am not JSON")

    with pytest.raises(ValidationError):
        analyze(found, idx, Broken(), max_retries=1)

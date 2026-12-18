from pathlib import Path

from devguardian.evals import run_eval
from devguardian.llm import OfflineLLM
from devguardian.rag import RunbookIndex

ROOT = Path(__file__).resolve().parent.parent


def test_eval_runs_on_dataset():
    summary = run_eval(ROOT / "evals" / "incidents.jsonl", RunbookIndex.from_dir(ROOT / "runbooks"), OfflineLLM())
    assert summary["incidents"] == 5
    assert summary["errors"] == 0
    # Retrieval and anomaly detection don't depend on the LLM, so these are deterministic.
    assert summary["retrieval_hit_rate"] == 1.0
    assert summary["service_accuracy"] == 1.0

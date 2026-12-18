from pathlib import Path

from devguardian.rag import RunbookIndex

RUNBOOKS = Path(__file__).resolve().parent.parent / "runbooks"


def test_retrieves_expected_runbook():
    idx = RunbookIndex.from_dir(RUNBOOKS)
    assert idx.search_documents("connection pool exhausted HikariPool", k=1)[0][0].source == "db-connection-pool.md"
    assert idx.search_documents("OOMKilled exit code 137", k=1)[0][0].source == "memory-oom.md"
    assert idx.search_documents("x509 certificate has expired", k=1)[0][0].source == "tls-certificates.md"


def test_document_results_include_remediation():
    idx = RunbookIndex.from_dir(RUNBOOKS)
    doc, _ = idx.search_documents("No space left on device", k=1)[0]
    assert "Remediation" in doc.text

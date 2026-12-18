from datetime import datetime, timedelta, timezone

from devguardian.anomaly import detect, detect_error_spikes, template
from devguardian.ingest import LogRecord

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def rec(sec, level="INFO", msg="ok", svc="api"):
    return LogRecord(T0 + timedelta(seconds=sec), level, msg, svc, f"{level} {msg}")


def test_template_masks_variable_parts():
    a = template("Timeout after 3000ms for user 42 from 10.0.0.1:8080")
    b = template("Timeout after 120ms for user 7 from 10.0.0.9:443")
    assert a == b


def test_spike_detected_only_in_bad_window():
    records = [rec(s) for s in range(0, 600, 2)]
    records += [rec(500 + i, "ERROR", "db down") for i in range(20)]
    records.sort(key=lambda r: r.timestamp)
    spikes = detect_error_spikes(records, timedelta(minutes=1))
    assert len(spikes) == 1 and spikes[0].service == "api"


def test_quiet_logs_have_no_anomalies():
    records = [rec(s) for s in range(0, 600, 2)]
    assert detect(records) == []


def test_new_signature_flagged_but_known_warning_is_not():
    records = [rec(s, "WARN", f"slow request {s}ms") for s in range(0, 300, 30)]
    records += [rec(400, "WARN", "slow request 999ms"), rec(450, "ERROR", "certificate has expired")]
    kinds = [(a.kind, a.summary) for a in detect(records)]
    assert any("certificate has expired" in s for _, s in kinds)
    assert not any("slow request" in s for _, s in kinds)

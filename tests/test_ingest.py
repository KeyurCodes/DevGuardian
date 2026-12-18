from devguardian.ingest import parse_line, parse_lines


def test_parses_text_line():
    r = parse_line("2026-05-01T10:00:03Z ERROR [payments-api] Timeout calling db after 3000ms")
    assert r.level == "ERROR" and r.service == "payments-api" and r.is_error
    assert r.message == "Timeout calling db after 3000ms"


def test_parses_json_line_and_normalises_level():
    r = parse_line('{"ts": "2026-05-01T10:00:03Z", "level": "warning", "msg": "slow", "service": "auth", "trace_id": "abc"}')
    assert r.level == "WARN" and r.service == "auth" and r.extra == {"trace_id": "abc"}


def test_stack_trace_lines_attach_to_previous_record():
    lines = [
        "2026-05-01T10:00:00Z ERROR [api] boom",
        "Traceback (most recent call last):",
        '  File "x.py", line 1',
        "2026-05-01T10:00:01Z INFO [api] ok",
    ]
    recs = list(parse_lines(lines))
    assert len(recs) == 2
    assert "Traceback" in recs[0].message


def test_garbage_is_skipped():
    assert parse_line("not a log line") is None
    assert parse_line("{broken json") is None

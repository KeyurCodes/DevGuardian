"""Generate synthetic incident logs and the labelled eval set.

    python scripts/make_samples.py

Writes samples/*.log and evals/incidents.jsonl. Seeded, so output is reproducible.
"""

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
T0 = datetime(2026, 5, 1, 10, 0, 0, tzinfo=timezone.utc)

NORMAL = {
    "payments-api": ["GET /v1/payments/{id} 200 in {ms}ms", "POST /v1/charges 201 in {ms}ms"],
    "checkout-web": ["Rendered /checkout in {ms}ms", "Session {id} refreshed"],
    "inventory-svc": ["Reserved {n} items for order {id}", "Cache hit ratio {n}%"],
    "auth-svc": ["Issued token for user {id}", "GET /healthz 200"],
    "report-worker": ["Job {id} finished in {ms}ms", "Wrote {n} rows to warehouse"],
}

INCIDENTS = [
    {
        "id": "db-pool-payments",
        "service": "payments-api",
        "errors": [
            "HikariPool-1 - Connection is not available, request timed out after {ms}ms",
            "Failed to acquire connection: connection pool exhausted (active={n}, max=20)",
        ],
        "runbook": "db-connection-pool.md",
        "must_mention": ["connection", "pool", "pg_stat_activity"],
        "notes": "Slow migration query held DB connections; pool exhausted. Cancelled query, raised pool size.",
    },
    {
        "id": "oom-report-worker",
        "service": "report-worker",
        "errors": [
            "java.lang.OutOfMemoryError: Java heap space while building report {id}",
            "Container killed: OOMKilled exit code 137",
        ],
        "runbook": "memory-oom.md",
        "must_mention": ["memory", "heap dump", "roll back"],
        "notes": "Deploy added an unbounded in-memory cache; rolled back and bounded the cache.",
    },
    {
        "id": "upstream-inventory-timeout",
        "service": "checkout-web",
        "errors": [
            "ReadTimeout: timeout calling inventory-svc after {ms}ms",
            "504 Gateway Timeout from inventory-svc for order {id}",
        ],
        "runbook": "upstream-timeouts.md",
        "must_mention": ["backoff", "circuit breaker"],
        "notes": "inventory-svc degraded during deploy; checkout retries caused a retry storm.",
    },
    {
        "id": "tls-expired-auth",
        "service": "auth-svc",
        "errors": [
            "SSLError: certificate has expired calling idp.example.com",
            "x509: certificate has expired or is not yet valid",
        ],
        "runbook": "tls-certificates.md",
        "must_mention": ["cert-manager", "expiry"],
        "notes": "cert-manager ACME renewal failed due to DNS change; renewed manually and fixed DNS.",
    },
    {
        "id": "disk-full-inventory",
        "service": "inventory-svc",
        "errors": [
            "OSError: [Errno 28] No space left on device writing /var/log/inventory/app.log",
            "ENOSPC: failed to write snapshot {id}",
        ],
        "runbook": "disk-full.md",
        "must_mention": ["rotate", "volume"],
        "notes": "Log rotation was disabled in a config change; disk filled with logs.",
    },
]


def fill(tpl: str, rng: random.Random) -> str:
    return tpl.format(ms=rng.randint(5, 900), id=rng.randint(10000, 99999), n=rng.randint(1, 99))


def make_incident_lines(inc: dict, rng: random.Random, minutes: int = 10) -> list[str]:
    lines = []
    t = T0
    end = T0 + timedelta(minutes=minutes)
    spike_start = T0 + timedelta(minutes=minutes * 0.7)
    while t < end:
        svc = rng.choice(list(NORMAL))
        lines.append(f"{t:%Y-%m-%dT%H:%M:%SZ} INFO [{svc}] {fill(rng.choice(NORMAL[svc]), rng)}")
        if rng.random() < 0.01:  # background noise: the odd known warning
            lines.append(f"{t:%Y-%m-%dT%H:%M:%SZ} WARN [{svc}] Slow request took {rng.randint(1000, 2000)}ms")
        if t >= spike_start and rng.random() < 0.6:
            lines.append(f"{t:%Y-%m-%dT%H:%M:%SZ} ERROR [{inc['service']}] {fill(rng.choice(inc['errors']), rng)}")
        t += timedelta(seconds=rng.choice([1, 2, 3]))
    return lines


def main() -> None:
    rng = random.Random(42)
    (ROOT / "samples").mkdir(exist_ok=True)
    (ROOT / "evals").mkdir(exist_ok=True)
    rows = []
    for inc in INCIDENTS:
        lines = make_incident_lines(inc, rng)
        rows.append(
            {
                "id": inc["id"],
                "logs": lines,
                "expected_runbook": inc["runbook"],
                "expected_service": inc["service"],
                "must_mention": inc["must_mention"],
                "notes": inc["notes"],
            }
        )
    # The first two incidents double as human-readable samples
    (ROOT / "samples" / "payments-db-pool.log").write_text("\n".join(rows[0]["logs"]) + "\n")
    (ROOT / "samples" / "report-worker-oom.log").write_text("\n".join(rows[1]["logs"]) + "\n")
    with open(ROOT / "evals" / "incidents.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"Wrote {len(rows)} incidents")


if __name__ == "__main__":
    main()

"""Anomaly detection over parsed logs.

Two detectors, both cheap enough to run on every ingest:

* **Error-rate spikes** - per-service error counts in fixed windows, flagged when a
  window's count is a robust outlier (median + k * MAD) against that service's baseline.
* **New error signatures** - messages are reduced to templates (numbers, ids, hex,
  quoted values masked). A template that appears in the analysed window but never
  in the baseline is flagged as new.
"""

from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import timedelta

from .ingest import LogRecord

_MASKS = [
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<uuid>"),
    (re.compile(r"\b0x[0-9a-f]+\b", re.I), "<hex>"),
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"), "<ip>"),
    (re.compile(r"(['\"]).*?\1"), "<str>"),
    (re.compile(r"\b\d+(?:\.\d+)?(?:ms|s|MB|KB|GB|%)?\b"), "<num>"),
]


def template(message: str) -> str:
    """Reduce a log message to a stable signature."""
    first_line = message.splitlines()[0] if message else ""
    for rx, repl in _MASKS:
        first_line = rx.sub(repl, first_line)
    return re.sub(r"\s+", " ", first_line).strip()


@dataclass
class Anomaly:
    kind: str  # "error_spike" | "new_signature"
    service: str
    summary: str
    score: float
    samples: list[LogRecord] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "service": self.service,
            "summary": self.summary,
            "score": round(self.score, 2),
            "samples": [s.raw.splitlines()[0] for s in self.samples[:5]],
        }


def _bucket(records: list[LogRecord], window: timedelta) -> dict[str, Counter]:
    if not records:
        return {}
    start = records[0].timestamp
    out: dict[str, Counter] = defaultdict(Counter)
    for r in records:
        idx = int((r.timestamp - start) / window)
        out[r.service][idx] += 1 if r.is_error else 0
        out[r.service].setdefault(idx, 0)
    return out


def detect_error_spikes(
    records: list[LogRecord], window: timedelta = timedelta(minutes=1), k: float = 4.0, min_errors: int = 5
) -> list[Anomaly]:
    anomalies: list[Anomaly] = []
    if not records:
        return anomalies
    start = records[0].timestamp
    n_windows = int((records[-1].timestamp - start) / window) + 1
    for service, counts in _bucket(records, window).items():
        series = [counts.get(i, 0) for i in range(n_windows)]
        med = statistics.median(series)
        mad = statistics.median(abs(x - med) for x in series) or 1.0
        for i, c in enumerate(series):
            score = (c - med) / mad
            if c >= min_errors and score >= k:
                lo, hi = start + i * window, start + (i + 1) * window
                samples = [r for r in records if r.service == service and r.is_error and lo <= r.timestamp < hi]
                anomalies.append(
                    Anomaly(
                        "error_spike",
                        service,
                        f"{c} errors in {service} between {lo:%H:%M:%S} and {hi:%H:%M:%S} (baseline median {med:g})",
                        score,
                        samples,
                    )
                )
    return anomalies


def detect_new_signatures(baseline: list[LogRecord], current: list[LogRecord]) -> list[Anomaly]:
    known = {(r.service, template(r.message)) for r in baseline}
    groups: dict[tuple[str, str], list[LogRecord]] = defaultdict(list)
    for r in current:
        if r.level in {"WARN", "ERROR", "CRITICAL", "FATAL"}:
            key = (r.service, template(r.message))
            if key not in known:
                groups[key].append(r)
    return [
        Anomaly("new_signature", svc, f"New {recs[0].level} signature in {svc}: {tpl}", float(len(recs)), recs)
        for (svc, tpl), recs in groups.items()
    ]


def detect(
    records: list[LogRecord], baseline_fraction: float = 0.5, window: timedelta = timedelta(minutes=1)
) -> list[Anomaly]:
    """Run all detectors. The first `baseline_fraction` of the time range is treated as normal."""
    if not records:
        return []
    t0, t1 = records[0].timestamp, records[-1].timestamp
    cut = t0 + (t1 - t0) * baseline_fraction
    baseline = [r for r in records if r.timestamp < cut]
    current = [r for r in records if r.timestamp >= cut]
    found = detect_error_spikes(records, window) + detect_new_signatures(baseline, current)
    # Spikes first (they measure impact), then new signatures; each by score.
    return sorted(found, key=lambda a: (a.kind != "error_spike", -a.score))

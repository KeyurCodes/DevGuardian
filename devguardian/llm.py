"""Minimal client for any OpenAI-compatible chat endpoint (OpenAI, Fireworks AI, Ollama, LiteLLM).

Uses only the standard library. Every call records prompt/completion tokens and latency
so cost and performance can be tracked per call.
"""

from __future__ import annotations

import json
import os
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    model: str = ""


@dataclass
class LLMResponse:
    text: str
    usage: Usage = field(default_factory=Usage)


class LLM(Protocol):
    def chat(self, messages: list[dict], *, json_mode: bool = False, temperature: float = 0.0) -> LLMResponse: ...


class OpenAICompatibleLLM:
    def __init__(self, base_url: str, model: str, api_key: str | None = None, timeout: float = 60.0):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self.calls: list[Usage] = []

    @classmethod
    def from_env(cls) -> "OpenAICompatibleLLM | None":
        base = os.getenv("DEVGUARDIAN_LLM_BASE_URL")
        model = os.getenv("DEVGUARDIAN_LLM_MODEL")
        if not base or not model:
            return None
        return cls(base, model, os.getenv("DEVGUARDIAN_LLM_API_KEY"))

    def chat(self, messages: list[dict], *, json_mode: bool = False, temperature: float = 0.0) -> LLMResponse:
        body: dict = {"model": self.model, "messages": messages, "temperature": temperature}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {})},
        )
        t0 = time.perf_counter()
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.load(resp)
        latency = (time.perf_counter() - t0) * 1000
        u = data.get("usage") or {}
        usage = Usage(u.get("prompt_tokens", 0), u.get("completion_tokens", 0), latency, data.get("model", self.model))
        self.calls.append(usage)
        return LLMResponse(data["choices"][0]["message"]["content"] or "", usage)


class OfflineLLM:
    """Deterministic stand-in used when no endpoint is configured (and in tests).

    It does not reason; it builds a structured answer from the evidence in the prompt so
    the rest of the pipeline (validation, Slack, GitHub, evals) can run end to end.
    """

    model = "offline-heuristic"

    def chat(self, messages: list[dict], *, json_mode: bool = False, temperature: float = 0.0) -> LLMResponse:
        prompt = messages[-1]["content"]
        evidence = json.loads(prompt.split("EVIDENCE_JSON:", 1)[1]) if "EVIDENCE_JSON:" in prompt else {}
        anomalies = evidence.get("anomalies", [])
        runbooks = evidence.get("runbooks", [])
        top = anomalies[0] if anomalies else {"service": "unknown", "summary": "No anomalies detected"}
        fix_lines = []
        if runbooks:
            for line in runbooks[0]["text"].splitlines():
                line = line.strip()
                if line[:1].isdigit() and ". " in line[:4]:  # numbered = remediation steps
                    fix_lines.append(line.split(" ", 1)[1])
        answer = {
            "title": f"{top['service']}: {top['summary']}"[:120],
            "severity": "high" if anomalies and anomalies[0].get("kind") == "error_spike" else ("medium" if anomalies else "low"),
            "affected_services": sorted({a["service"] for a in anomalies}) or ["unknown"],
            "probable_root_cause": (
                f"Evidence points to {top['service']}: {top['summary']}. "
                + (f"Matches runbook '{runbooks[0]['title']}'." if runbooks else "No matching runbook found.")
            ),
            "evidence": list(dict.fromkeys(s for a in anomalies[:3] for s in a.get("samples", [])[:2])),
            "recommended_actions": fix_lines[:5] or ["Investigate the sample log lines above."],
            "runbook_refs": [r["id"] for r in runbooks],
            "confidence": 0.4 if runbooks else 0.2,
        }
        return LLMResponse(json.dumps(answer), Usage(model=self.model))

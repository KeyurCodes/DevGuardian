# DevGuardian: AI-powered SRE assistant

DevGuardian reads application logs, flags anomalies, and drafts a root-cause analysis (RCA) for the incident. It finds the fix in your team's runbooks, posts a summary to Slack, and opens or updates a GitHub issue.

```
logs ──► parse ──► anomaly detection ──► runbook retrieval (BM25) ──► LLM RCA (schema-validated)
                    • error-rate spikes       • section search          • retries with the validation error
                    • new error signatures    • whole-runbook context   • token + latency tracking
                                                                              │
                                                    Slack summary ◄───────────┼──► GitHub issue
                                                                              ▼
                                                                    eval set gates prompt/model changes
```

## How it works

| Stage | Module | What it does |
|---|---|---|
| Ingest | `ingest.py` | Parses plain-text and JSON-lines logs. Stack-trace lines are joined to the record they belong to. |
| Detect | `anomaly.py` | **Error-rate spikes:** errors per service per time window, flagged against a robust baseline (median + k·MAD). **New signatures:** each message is reduced to a template (numbers, IDs, IPs and quoted strings masked). A warning or error template that was never seen in the baseline is flagged. |
| Retrieve | `rag.py` | Splits runbooks into sections and ranks them with BM25, then returns whole runbooks ranked by their best section. The symptoms section usually matches the logs, but the fix is in the remediation section. BM25 is used because runbooks are full of exact identifiers like `OOMKilled` and `pg_stat_activity`. |
| Analyse | `rca.py` | Sends the anomalies and runbooks to an LLM and validates the answer against a Pydantic `RCAReport` schema. Invalid output is sent back with the validation error so the model can correct it, up to 2 retries. |
| Notify | `integrations/` | Posts a Slack Block Kit message through a webhook. Opens a GitHub issue, or comments on the matching open issue if the incident recurs. |
| Evaluate | `evals.py` | Scores RCA quality on a labelled set of incidents: retrieval hit rate, service accuracy and keyword recall, plus an optional LLM-as-judge score. Run it before shipping a prompt or model change. CI also uses it as a gate. |

The LLM client works with any OpenAI-compatible endpoint (OpenAI, Fireworks AI, Ollama, a LiteLLM proxy). It records prompt and completion tokens and latency for every call.

## Quick start

```bash
pip install -e ".[dev]"

# Runs without an API key: offline mode builds the report straight from the retrieved runbook
devguardian analyze samples/payments-db-pool.log --runbooks runbooks/ --offline
```

To use a real model, copy `.env.example`, fill it in and export it:

```bash
export DEVGUARDIAN_LLM_BASE_URL=https://api.fireworks.ai/inference/v1
export DEVGUARDIAN_LLM_API_KEY=...
export DEVGUARDIAN_LLM_MODEL=accounts/fireworks/models/llama-v3p1-70b-instruct

devguardian analyze samples/ --runbooks runbooks/ --slack --github
```

| Flag | Purpose |
|---|---|
| `--json` | Print the report as JSON instead of Markdown |
| `--window 60` | Spike-detection window, in seconds |
| `-k 3` | Number of runbooks to retrieve |
| `--slack` | Post to `SLACK_WEBHOOK_URL` |
| `--github` | Open or update an issue in `GITHUB_REPO` using `GITHUB_TOKEN` |

## Evaluation

```bash
devguardian eval evals/incidents.jsonl --runbooks runbooks/            # with your configured model
devguardian eval evals/incidents.jsonl --runbooks runbooks/ --judge    # add LLM-as-judge scoring
devguardian eval evals/incidents.jsonl --offline --min-pass-rate 0.8   # CI gate
```

Each incident in `evals/incidents.jsonl` holds raw log lines, the expected runbook and service, phrases the RCA must mention, and the resolving engineer's notes (used by the judge). An incident passes when retrieval finds the right runbook, the right service is named, and at least half the required phrases appear.

> In `--offline` mode no model reasons about the logs, so the score measures anomaly detection and retrieval only. To measure a model or a prompt, run the eval with an LLM configured.

The incidents are synthetic. `scripts/make_samples.py` generates them from a fixed random seed, so they are reproducible. To regenerate:

```bash
python scripts/make_samples.py
```

## Adding runbooks

Drop Markdown files into `runbooks/`. Use `##` headings such as *Symptoms*, *Likely causes* and *Remediation*. Write remediation steps as a numbered list.

## Project layout

```
devguardian/
  ingest.py      log parsing
  anomaly.py     spike + new-signature detection
  rag.py         BM25 runbook index
  llm.py         OpenAI-compatible client + offline mode
  rca.py         prompt, schema, validation/repair loop
  evals.py       evaluation harness
  integrations/  slack.py, github.py
  cli.py
runbooks/        example runbooks
samples/         example incident logs
evals/           labelled incident set
scripts/         sample/eval data generator
tests/
```

## Tests

```bash
pytest -q
```

## Docker

```bash
docker build -t devguardian .
docker run --rm -v "$PWD/samples:/logs" devguardian analyze /logs --runbooks runbooks --offline
```

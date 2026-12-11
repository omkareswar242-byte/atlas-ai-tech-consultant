# ATLAS · AI Tech Consultant

ATLAS helps a directory software team answer product questions, review customer replies and turn client meetings into an approved proposal. Each answer links to its evidence. Both downstream workflows call the same Knowledge API.

## Run the review desk

Use Python 3.12 with this branch checked out. From the repository root:

```bash
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000**. The first start creates a local SQLite database and loads nine cited Brilliant Directories article summaries. The review desk requires no Node build. Open **/docs** for the API contract. The earlier React workspace remains in `frontend/`.

1. **Knowledge** — ask how to change the website logo, then try the unsupported question. Open the cited article or resolve the escalation.
2. **Inbox review** — select one of 50 sample emails. Generate a draft, edit it and approve it to the simulated local outbox.
3. **Scope builder** — analyze Cedar Guild's discovery meeting and approve v1. Select its follow-up to see the changed filters, removed mobile work, new analytics request and revised delivery target. Open the approved proposal to export its text.

## Optional live mode

Copy `.env.example` to `.env`. Set `AI_BACKEND=claude`, `CLAUDE_MODEL` and `ANTHROPIC_API_KEY`, then restart. Keys stay on the server. For a live ingestion trial run `python -m app.ingestion --limit 10`. Run `python -m app.ingestion --daily` for a full sync followed by daily checks while the process is running. For independent services set `KNOWLEDGE_API_URL` to the Knowledge Brain origin.

## Verify

```bash
python -m pip install pytest streamlit
python -m pytest -q
python -m evals.run_evals --retrieval hybrid
```

See [evaluation evidence](EVALS.md), [architecture](DESIGN.md), [AI development log](AI_LOG.md) and the [demo guide](DEMO_SCRIPT.md). The review desk is a local, single-operator application. The offline run reports local retrieval measurements. Commercial estimates cover the explicitly listed work and require a reviewer.

# EvalRelay

[![CI](https://github.com/Pacosalazar8403/evalrelay/actions/workflows/ci.yml/badge.svg)](https://github.com/Pacosalazar8403/evalrelay/actions/workflows/ci.yml)

A background job runner for AI evaluations, with PostgreSQL as the queue.

Evaluating a language model can take minutes, which is too long to keep an HTTP request
open. With EvalRelay, you submit an evaluation through an API, a worker runs it in the
background, and you check its status and result later.

I'm building it to run evaluations from
[TrustBench](https://github.com/Pacosalazar8403/trustbench), my regression gate for LLM
and RAG systems.

> **Status:** early development. The features under *Planned* are not built yet.

## What works today

- A FastAPI app connected to PostgreSQL
- `GET /health` says the API is running
- `GET /ready` says it can reach the database, and returns `503` if it can't

## Planned

- An API to submit, check, list, and cancel jobs, with idempotency keys
- Several workers at once, with no job claimed by two workers at the same time
- Retries with backoff, and recovery when a worker crashes in the middle of a job
- Hashed API keys, Prometheus metrics, and JSON logs
- Real TrustBench evaluations as jobs, and a load test with measured results
- A low-cost deployment on AWS

## Running it locally

You need [uv](https://docs.astral.sh/uv/) and Docker. This starts PostgreSQL and the API:

    uv sync --locked
    docker compose up -d --wait
    export EVALRELAY_DATABASE_URL=postgresql+psycopg://evalrelay:evalrelay@127.0.0.1:5432/evalrelay
    uv run uvicorn evalrelay.app:app --reload

Then open http://127.0.0.1:8000/docs, or check it from another terminal:

    curl http://127.0.0.1:8000/ready

## Configuration

| Variable | Required | What it is |
|---|---|---|
| `EVALRELAY_DATABASE_URL` | yes | PostgreSQL URL, starting with `postgresql+psycopg://` |

## Development

Install the hooks once with `uv run pre-commit install`. After that, every commit runs
ruff, mypy, and a few file checks.

The tests use a real PostgreSQL instead of SQLite or mocks, because the queue will depend
on PostgreSQL's own locking. Start it first, then run everything:

    docker compose up -d --wait
    SKIP=no-commit-to-branch uv run pre-commit run --all-files
    uv run pytest

CI runs the same checks and tests on every pull request. `main` is protected, so changes
only land through pull requests that pass.

## License

[MIT](LICENSE)

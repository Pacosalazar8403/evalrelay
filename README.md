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
- `POST /jobs` submits a job, with an optional idempotency key
- `GET /jobs/{id}` shows a job's status and result
- `GET /jobs` lists jobs, newest first, with an optional `status` filter
- `POST /jobs/{id}/cancel` cancels a job

The query that hands jobs to workers is done too. The worker that runs them comes next, so
for now submitted jobs stay `queued`.

## Planned

- A worker that runs jobs in the background, with several running at once
- Retries with backoff, and recovery when a worker crashes in the middle of a job
- Hashed API keys, Prometheus metrics, and JSON logs
- Real TrustBench evaluations as jobs, and a load test with measured results
- A low-cost deployment on AWS

## Submitting a job

The only job type so far is `sleep`, which just waits. I'll use it to test the queue before
adding real evaluations. With the API running (see [Running it locally](#running-it-locally)):

    curl -i http://127.0.0.1:8000/jobs \
      -H 'Content-Type: application/json' \
      -H 'Idempotency-Key: my-first-job' \
      -d '{"job_type": "sleep", "payload": {"seconds": 5}}'

The key makes retries safe. If a request times out, you can't tell if the job was saved, so
you send it again with the same key:

| Request | Response |
|---|---|
| A new key, or no key | `201` with the new job |
| The same key and the same job | `200` with the first job |
| The same key and a different job | `409`, because it's probably a bug in the caller |

A unique constraint in PostgreSQL decides which request wins, so this also works when two of
them arrive at the same moment.

## Listing jobs

    curl 'http://127.0.0.1:8000/jobs?status=queued&limit=20'

The response has a `next_before` id. Send it back as `before` to get the next page. When it's
`null`, there are no more. I page by id instead of by page number, so new jobs arriving
between two requests don't shift the pages and make you see a job twice.

## Canceling a job

    curl -X POST http://127.0.0.1:8000/jobs/<id>/cancel

| The job is | What happens |
|---|---|
| `queued` | it becomes `canceled` right away |
| `running` | it becomes `canceling`, and its worker has to stop it |
| `canceling` or `canceled` | nothing changes, so canceling twice is safe |
| `completed`, `failed`, or `dead` | `409`, because it already finished |

## How workers take jobs

Several workers will ask for the next job at the same time, and no two can get the same one.
PostgreSQL handles this with one query:

    UPDATE jobs
    SET status = 'running', worker_id = :worker_id, started_at = now()
    WHERE id = (
        SELECT id FROM jobs
        WHERE status = 'queued'
        ORDER BY priority DESC, created_at
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
    RETURNING *

- `FOR UPDATE` locks the job, so no other worker can take it.
- `SKIP LOCKED` makes other workers skip a locked job and take the next one. Without it,
  they'd all line up behind the same job.
- The lock only lasts for this query. After that, `status` is what says the job is taken.

A test starts 8 workers on 200 jobs and checks that every job is taken exactly once.

## The jobs table

One table holds every job, and it's also the queue. A job is always in one of these states:

| Status | Meaning |
|---|---|
| `queued` | waiting for a worker |
| `running` | a worker has it |
| `canceling` | someone canceled it while it was running, and the worker still has to stop |
| `completed` | it finished. A regression found by TrustBench is still `completed`, because finding it was the job |
| `failed` | it hit an error that a retry wouldn't fix |
| `dead` | it kept failing until it ran out of attempts |
| `canceled` | it was canceled |

Some choices I made:

- **The database enforces the rules.** Check constraints reject unknown states and finished
  jobs without a finish time. The API and the workers will both write to this table, so I
  don't want to depend on each of them getting it right.
- **Ids are UUIDv7.** They start with a timestamp, so sorting by id lists jobs by age
  without another index. This needs PostgreSQL 18.
- **The queue index only covers queued jobs.** It stays small no matter how many finished
  jobs pile up.

## Running it locally

You need [uv](https://docs.astral.sh/uv/) and Docker. This starts PostgreSQL, creates the
tables, and runs the API:

    uv sync --locked
    docker compose up -d --wait
    export EVALRELAY_DATABASE_URL=postgresql+psycopg://evalrelay:evalrelay@127.0.0.1:5432/evalrelay
    uv run alembic upgrade head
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
on PostgreSQL's own locking. They create their own database, `evalrelay_test`, and drop it
on every run, so they never touch your development data. Start PostgreSQL first, then run
everything:

    docker compose up -d --wait
    SKIP=no-commit-to-branch uv run pre-commit run --all-files
    uv run pytest

CI runs the same checks and tests on every pull request. `main` is protected, so changes
only land through pull requests that pass.

## License

[MIT](LICENSE)

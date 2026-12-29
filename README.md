# EvalRelay

A background job runner for AI evaluations, with PostgreSQL as the queue.

Evaluating a language model can take minutes, which is too long to keep an HTTP request
open. With EvalRelay, you submit an evaluation through an API, a worker runs it in the
background, and you check its status and result later.

I'm building it to run evaluations from
[TrustBench](https://github.com/Pacosalazar8403/trustbench), my regression gate for LLM
and RAG systems.

> **Status:** early development. The features under *Planned* are not built yet.

## Planned

- An API to submit, check, list, and cancel jobs, with idempotency keys
- Several workers at once, with no job claimed by two workers at the same time
- Retries with backoff, and recovery when a worker crashes in the middle of a job
- Hashed API keys, Prometheus metrics, and JSON logs
- Real TrustBench evaluations as jobs, and a load test with measured results
- A low-cost deployment on AWS

## License

[MIT](LICENSE)

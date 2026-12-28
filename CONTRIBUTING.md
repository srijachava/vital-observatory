# Contributing

Run commands from the repository root. Use Python 3.12 and Node.js 22 or newer. Follow `agent.md` and the README setup. Keep changes focused and explain their effect on replay, patient identity and acknowledgment behavior.

```sh
make test
npm ci --prefix web
make web-build
make web-cloud-build
```

Cloud builds need browser-safe values from ignored `web/.env.cloud.local` or host environment settings. No deployment credentials, real patient data or broker are needed for synthetic CI. GitHub Actions runs Python tests plus local and cloud-mode frontend compilation. A cloud build without values checks compilation only, not hosted authentication.

Before pushing, inspect `git diff --cached`. Do not commit `.env` values, `data/`, `outputs/`, `Small_data.csv`, raw recordings, trusted model files, screenshots containing private details, thesis/résumé PDFs or server keys. Use only blank `.env.example` files. Do not upload real patient data to test failures or issue templates.

Model or preprocessing changes need deterministic synthetic tests. Check temporal behavior across batches and preserve held-out cases. Full replay parity checks require a complete held-out replay and matching model version; truncated all-patient demonstrations are not parity benchmarks. Report thesis references separately from measured results.

Pushes to `main` deploy the website automatically. Use a branch/pull request for review when changing behavior. The database schema is managed separately; document migration order and never apply destructive schema changes as part of a frontend build.

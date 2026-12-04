# fde-04-2: Dockerfiles, Health Checks & Release Pipelines

Reference implementation for **FDE Module 04.2 (Dockerfiles, Health Checks & Release Pipelines)**.

## What This Covers

- **Health and readiness probes:** Exposes `/health` for liveness, `/ready` (`200` when ready, `503` when not ready) for readiness, and `/` for a lightweight operator status UI.
- **Multi-stage non-root container:** Builds dependencies cleanly and runs the service as a non-root user (`appuser`).
- **Release pipeline:** Runs `pytest` and validates `docker build` in GitHub Actions.

## Setup & Running Tests

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
cp .env.example .env
python -m pytest -v
docker build -t fde-04-2:local .

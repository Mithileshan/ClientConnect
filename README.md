# ClientConnect

An onboarding team needs to reconcile customer accounts and tickets from incompatible partner APIs. This FastAPI service imports three simulated sources, previews mapping changes and lets operators replay a failed delivery without asking the sender to resubmit.

```mermaid
flowchart LR
  OAuth[Mock OAuth and REST] --> Adapter[HTTPX adapter]
  Adapter --> Mapping[Versioned Pydantic rules]
  Mapping --> PG[(PostgreSQL)]
  Hooks[Signed webhooks] --> Gateway[FastAPI]
  Gateway --> PG
  PG --> Worker
  Worker --> Mapping
  Dashboard --> Gateway
```

## Design

Python 3.10, SQLAlchemy Core, psycopg and Alembic drive a PostgreSQL 17 inbox. An immutable mapping version travels with each accepted event. The worker holds its row lock through validation and upsert. The external event key absorbs repeat delivery. A separate business key prevents duplicate tickets across imports.

The adapter in app/ caches OAuth tokens, renews on expiry, paginates and backs off on transient errors. Profiles in configs/ use references to server-side secrets. The synchronous importer holds a transaction across page fetches, so keep batches bounded. Move longer imports to leased jobs before scaling.

## Run the isolated demo

From the repository root with Python 3.10 and Docker Compose v2 installed, run the following in PowerShell or Bash. On Windows with the Python launcher substitute `py -3.10` for `python`. Start with a fresh project database. The setup script generates random local credentials once and refuses to replace an existing file.

```sh
python scripts/setup.py
docker compose up --build --wait
```

For the automated demonstration and benchmark use a disposable local stack. These scripts interrupt services and write synthetic records. From a fresh Python environment run

```sh
python -m pip install -r requirements.lock
python -m playwright install chromium
python -m benchmarks.run
docker compose down
```

The shutdown command keeps the database volume. Never commit the generated environment or share its contents. The runner writes synthetic screenshots and JSON to ignored `evidence/`. See [operations and design](docs/operations.md), [measured results](benchmarks/results.json) and [verification](docs/verification.md).

## Walkthrough

Open http://127.0.0.1:18100/docs to create customers and integrations. Use the generated token on the dashboard at the same origin. Select a feed, preview a sample and run a sync. The benchmark exercises all three feeds, stops and restarts the worker and corrects a failed mapping. Use a fresh stack for repeatable first-request mock errors. For unit tests run `python -m pytest`. Exact package versions live in requirements.lock. See the [onboarding, troubleshooting and AWS deployment runbook](docs/operations.md).

![Mapping preview](docs/screenshots/preview.png)
![Recovered delivery](docs/screenshots/recovery.png)

## Boundaries

Use loopback for this demo. A tenant token grants mapping and replay rights across its customer. Provisioning requires administrator access. Credentials are returned once. PostgreSQL stores raw webhook data for recovery, so review retention and access before handling real records. Private Fargate templates are validated locally and have never been deployed. Future work includes key rotation with overlapping signatures, per-role permissions and scheduled imports.

## Measured results

Four unit tests and the Compose acceptance scenario passed. At six concurrent clients the worker processed 60 of 60 measured webhooks across two runs at 27.5–28.4 events/s. End-to-end p95 was 234–249 ms including polling (final run at `dc55bcb`).

## Connector verification

Use POST /api/v1/integrations/{id}/check-auth as administrator for an uncached authentication and first-page access check. It contacts the configured upstream without importing records. The mapping dry run remains offline. Retry timing and quarantine are described in [operations](docs/operations.md). On a disposable Compose stack run python -m pytest tests/compose_checks.py before the benchmark. Terraform prepares ECS services against existing dependencies. No AWS resources were provisioned.

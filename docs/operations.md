# Integration operations

## Onboarding and API

Use Swagger at http://127.0.0.1:18100/docs with the generated ADMIN_KEY in Authorize. All business paths start with /api/v1. Lists support limit (1–200) and offset.

1. POST /customers with a unique name. Store the one-time bearer token in the customer's secret store. Administrators alone can register, enable or pause customers via PATCH /customers/{id}, or create and change profiles.
2. Agree on identifiers, payload retention and timestamp offsets. POST a file from configs/ to /customers/{id}/integrations. Protect the returned webhook key separately. Repeat with a new name for another feed. A uses OAuth client credentials, B header authentication, C Basic with nested fields. All three upstreams are simulations in mock_services.
3. POST /integrations/{id}/dry-run with payload and optional draft mapping. Check missing fields, enum conversions, defaults, UTC normalization and canonical IDs. Treat previews as sensitive. Only use synthetic samples in the dashboard. POST approved rules to /integrations/{id}/mappings. The row lock serializes version assignment. POST /integrations/{id}/profiles to rotate source configuration.
4. POST /integrations/{id}/sync. Compare /runs and /records. Each source must return an items array and a next boolean for page numbers starting at one. A failed page adds a failure and preserves earlier valid rows. Repeating sync upserts by integration, kind and external ID. The newer source timestamp wins.
5. For POST /webhooks/{id} send X-Event, X-Timestamp (Unix seconds), X-Signature (hex HMAC-SHA256 using the returned string as key over timestamp, dot, event ID, dot and unmodified body). Allow five minutes of clock skew. Keep the external ID stable across retries. Only acknowledge after the transaction commits. GET /events/{id} returns status and attempts. Tenant bearer tokens can only access their active customer. GET /customers/{id}/audit for change history.

```mermaid
sequenceDiagram
 participant Partner
 participant API
 participant PostgreSQL
 participant Worker
 Partner->>API: Signed JSON
 API->>PostgreSQL: Commit unique envelope with mapping version
 API-->>Partner: 202 and event ID
 Worker->>PostgreSQL: Lock queued row SKIP LOCKED
 Worker->>PostgreSQL: Commit record or failure and attempt together
```

## Storage and recovery

```mermaid
erDiagram
 CUSTOMERS ||--o{ INTEGRATIONS : owns
 CUSTOMERS ||--o{ AUDIT : changes
 INTEGRATIONS ||--o{ PROFILES : configures
 INTEGRATIONS ||--o{ MAPPINGS : versions
 INTEGRATIONS ||--o{ RUNS : executes
 INTEGRATIONS ||--o{ RECORDS : imports
 MAPPINGS ||--o{ EVENTS : validates
 EVENTS ||--o{ ATTEMPTS : tracks
```

The integration FK defines ownership. Events reference a mapping using both integration and version. JSONB preserves the source shape. The queue index supports oldest-first claims. Status, attempt and business writes roll back together after interruption. Check /ready, docker compose ps, worker logs and the correlation header. For 401 verify clock and exact bytes. For 403 check tenant and activation. Inspect failed field names, test corrected rules and POST /events/{id}/retry. Only failed events may be queued again, using the latest mapping. The raw payload stays private in PostgreSQL. Restrict database access and apply a retention policy before handling personal data. For a prolonged upstream outage check timeouts and Retry-After before repeating sync. A hung worker or poison database row needs operator attention.

## Deployment

Compose runs Alembic before serving. Back up before migrations. The initial downgrade drops the demo tables. Restart worker independently with docker compose restart worker. In production separate migration permissions, use TLS ingress with request size limits, encrypt and restrict RDS, rotate keys and enforce outbound allowlists. Use HTTPS for the fixed upstream base. Set UPSTREAM_A etc. from Secrets Manager instead of MOCK_ROOT. Never send the simulator's keys to a real API.

The optional infrastructure/aws Terraform module defines private Fargate tasks and services, ECR and CloudWatch. Supply existing cluster, private subnets with outbound access, security group, execution role, image digest and secret ARNs for DATABASE_URL (private PostgreSQL with TLS), ADMIN_KEY, WEBHOOK_ROOT and each upstream. Build and publish to ECR separately. Run the migrate task first, then enable start_services and route through an internal TLS load balancer. Roll back to a compatible image digest. RDS, IAM, networking and load balancing are external prerequisites. Terraform 1.11.4 fmt, init -backend=false and validate succeeded locally. No plan, apply, AWS emulator or AWS deployment was performed.

## Recovery budget

Migration 002 adds attempts in the current cycle and the next eligible time. A savepoint rolls back partial writes. Mapping errors and invalid records fail immediately. Other processing exceptions retry after 1, 2 and 4 seconds before quarantine on the fourth attempt. A lost database connection rolls back the claim. After repair, retry a failed event to reset its budget with the latest mapping. Attempt history persists. The auth check is an admin-only upstream read, distinct from the offline payload preview.

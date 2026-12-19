# Verification and benchmark report

[Hosted workflow](https://github.com/Mithileshan/ClientConnect/actions/runs/50426441476) on 2026-12-19T01:39:30.748829+00:00 at `fd5f9446acb8996da7a62418586842dc0a123755`. Linux-7.0.0-1024-azure-x86_64-with-glibc2.43, INTEL(R) XEON(R) PLATINUM 8573C, 4 logical CPUs, MemTotal:       16365588 kB. Python driver 3.10.22.

Python 3.10.22 API, one worker, Compose defaults. Four pytest cases passed. One end-to-end scenario exercised three two-page feeds, OAuth, 429 and 503 recovery, cross-tenant denial, dry-run safety, stale and invalid signatures, duplicate acceptance, worker downtime and failed delivery replay after mapping revision. Chromium captured [configuration](screenshots/configuration.png), [preview](screenshots/preview.png), [recovery](screenshots/recovery.png) and [Swagger](screenshots/swagger.png). After a warmup the driver measured signed submission through observed completion with 150 ms polling. Two runs per level. Final SQL-backed API counts matched all distinct events and records. The first advisory scan flagged the Python 3.10 audit tool's filelock dependency. CI now installs audit tooling separately on Python 3.12.

| Scenario | Requests | Clients | Operations/s | p50 ms | p95 ms | OK | Rejected | Errors |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| webhook to processed | 30 | 1 | 5.91 | 168.57 | 171.18 | 30 | 0 | 0 |
| webhook to processed | 30 | 1 | 6.03 | 168.86 | 176.19 | 30 | 0 | 0 |
| webhook to processed | 30 | 6 | 26.7 | 212.64 | 258.79 | 30 | 0 | 0 |
| webhook to processed | 30 | 6 | 26.64 | 218.88 | 260.91 | 30 | 0 | 0 |

Each row is a separate closed-loop run on a shared CI machine. Latency includes the driver and loopback HTTP. These small samples cannot predict production traffic. See [machine-readable results](../benchmarks/results.json) and [reproduction instructions](../README.md#run-the-isolated-demo).

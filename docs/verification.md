# Verification and benchmark report

[Hosted workflow](https://github.com/Mithileshan/ClientConnect/actions/runs/50582959731) on 2026-12-20T04:54:13.903745+00:00 at `dc55bcb02223930f54300b92f0cbc2c1d4bb1970`. Linux-7.0.0-1024-azure-x86_64-with-glibc2.43, INTEL(R) XEON(R) PLATINUM 8573C, 4 logical CPUs, MemTotal:       16365588 kB. Python driver 3.10.22.

Python 3.10.22 API, one worker, Compose defaults. Four pytest cases passed. One end-to-end scenario exercised three two-page feeds, OAuth, 429 and 503 recovery, cross-tenant denial, dry-run safety, stale and invalid signatures, duplicate acceptance, worker downtime and failed delivery replay after mapping revision. Chromium captured [configuration](screenshots/configuration.png), [preview](screenshots/preview.png), [recovery](screenshots/recovery.png) and [Swagger](screenshots/swagger.png). After a warmup the driver measured signed submission through observed completion with 150 ms polling. Two runs per level. Final SQL-backed API counts matched all distinct events and records. The first advisory scan flagged the Python 3.10 audit tool's filelock dependency. CI now installs audit tooling separately on Python 3.12.

| Scenario | Requests | Clients | Operations/s | p50 ms | p95 ms | OK | Rejected | Errors |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| webhook to processed | 30 | 1 | 5.91 | 167.02 | 173.58 | 30 | 0 | 0 |
| webhook to processed | 30 | 1 | 6.17 | 166.60 | 169.01 | 30 | 0 | 0 |
| webhook to processed | 30 | 6 | 27.54 | 210.75 | 249.13 | 30 | 0 | 0 |
| webhook to processed | 30 | 6 | 28.39 | 205.16 | 234.15 | 30 | 0 | 0 |

Each row is a separate closed-loop run on a shared CI machine. Latency includes the driver and loopback HTTP. These small samples cannot predict production traffic. See [machine-readable results](../benchmarks/results.json) and [reproduction instructions](../README.md#run-the-isolated-demo).

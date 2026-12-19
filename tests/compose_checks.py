"""Explicit integration suite for a freshly migrated disposable Compose stack."""

import subprocess
from pathlib import Path


def test_postgres_retry_isolation():
    subprocess.run(
        ["docker", "compose", "exec", "-T", "api", "python", "-"],
        input=Path("tests/worker_scenario.py").read_bytes(),
        timeout=40,
        check=True,
    )

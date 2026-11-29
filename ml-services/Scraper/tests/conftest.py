import sys
from pathlib import Path

# lets `pytest` find the packages in src/ even before the project is installed
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest


@pytest.fixture(autouse=True)
def no_logo_requests(monkeypatch):
    """Tests must not use the internet: logo lookups return a fixed URL."""
    from grpc_server.services import job_service

    async def fake(names):
        return {n: f"https://logo.test/{n}.png" for n in names if n}

    monkeypatch.setattr(job_service, "find_logos", fake)

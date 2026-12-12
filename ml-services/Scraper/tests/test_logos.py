import asyncio
from collections import OrderedDict

from scraper import logos


def test_each_company_is_looked_up_once_and_failures_are_skipped(monkeypatch):
    calls = []

    async def fake(session, name, sem):
        calls.append(name)
        if name == "Broken":
            raise RuntimeError("blocked")
        return {"logo": None if name == "Unknown" else f"https://x/{name}"}

    monkeypatch.setattr(logos, "get_company_logo", fake)
    monkeypatch.setattr(logos, "_cache", OrderedDict())
    names = ["WSO2", "WSO2", "Unknown", "Broken", None, ""]
    assert asyncio.run(logos.find_logos(names)) == {"WSO2": "https://x/WSO2"}
    assert sorted(calls) == ["Broken", "Unknown", "WSO2"]

    calls.clear()                      # verified results and misses are cached, exceptions retried
    asyncio.run(logos.find_logos(names))
    assert calls == ["Broken"]

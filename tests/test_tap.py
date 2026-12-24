import asyncio

import pytest

from iphone_usb_mcp import server


@pytest.mark.parametrize("args, hold", [
    ({}, .15),
    ({"seconds": .3}, .3),
    ({"seconds": 0}, .05),
    ({"seconds": 2}, .4),
])
def test_tap_duration(monkeypatch, args, hold):
    taps = []

    async def allow(x, y):
        pass

    async def tap(x, y, hold):
        taps.append((x, y, hold))

    monkeypatch.setattr(server, "guard_tap", allow)
    monkeypatch.setattr(server.phone, "tap", tap)
    asyncio.run(server.iphone_tap(.2, .3, **args))
    assert taps == [(.2, .3, hold)]

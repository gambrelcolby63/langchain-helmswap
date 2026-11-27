from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langchain_helmswap.helmswap_client import HelmswapApi, HelmswapApiError
from langchain_helmswap.tools import build_swap, quote_swap


SAMPLE_QUOTE = {
    "ok": True,
    "dryRun": True,
    "broadcast": False,
    "quoteTicket": {"sig": "ticket", "quotedOutNet": "149250000", "expiresAt": 1},
    "quote": {"netOutAmount": "149250000", "minNetOutAmount": "148500000", "fee": {"disclosed": True, "feeBps": 25}},
    "fee": {"disclosed": True, "feeBps": 25, "feeAmount": "750000"},
    "priceImpactPct": 0.2,
}

SAMPLE_BUILD = {
    "ok": True,
    "tx": {"to": "0xrouter", "data": "0xabc", "value": "0x0", "chainId": 8453},
    "approvals": [],
    "fee": {"disclosed": True, "feeBps": 25, "feeAmount": "750000"},
}


class FakeResponse(io.BytesIO):
    def __init__(self, payload, status=200):
        super().__init__(json.dumps(payload).encode())
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_quote_swap_json():
    def opener(req):
        assert "/api/v1/quote" in req.full_url
        assert "chainId=8453" in req.full_url
        return FakeResponse(SAMPLE_QUOTE)

    raw = quote_swap(
        "ETH",
        "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
        "10000000000000000",
        chain="base",
        api=HelmswapApi(base_url="https://helmswap.com", opener=opener),
    )
    data = json.loads(raw)
    assert data["ok"] is True
    assert data["netOutAmount"] == "149250000"
    assert data["minOutAmount"] == "148500000"
    assert data["fee"]["feeBps"] == 25
    assert "never broadcasts" in data["note"]


def test_build_swap_returns_unsigned_tx():
    calls = []

    def opener(req):
        calls.append(req.full_url)
        if req.get_method() == "GET":
            return FakeResponse(SAMPLE_QUOTE)
        body = json.loads(req.data.decode())
        assert body["recipient"] == "0x1111111111111111111111111111111111111111"
        assert body["quoteTicket"]["sig"] == "ticket"
        return FakeResponse(SAMPLE_BUILD)

    raw = build_swap(
        "ETH",
        "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
        "10000000000000000",
        recipient="0x1111111111111111111111111111111111111111",
        chain="base",
        api=HelmswapApi(base_url="https://helmswap.com", opener=opener),
    )
    data = json.loads(raw)
    assert data["tx"]["to"] == "0xrouter"
    assert data["tx"]["data"] == "0xabc"
    assert len(calls) == 2


def test_build_swap_requires_recipient_and_solana_key():
    try:
        build_swap("ETH", "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", "1", recipient=" ", chain="base")
        raise AssertionError("expected error")
    except HelmswapApiError as err:
        assert err.code == "NO_RECIPIENT"

    def opener(req):
        if req.get_method() == "GET":
            return FakeResponse(SAMPLE_QUOTE)
        raise AssertionError("should not build without a key")

    try:
        build_swap(
            "SOL",
            "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
            "10000000",
            recipient="11111111111111111111111111111111",
            chain="solana",
            api=HelmswapApi(base_url="https://helmswap.com", opener=opener),
        )
        raise AssertionError("expected error")
    except HelmswapApiError as err:
        assert err.code == "API_KEY_REQUIRED"

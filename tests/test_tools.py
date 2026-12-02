from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langchain_helmswap.helmswap_client import HelmswapApi, HelmswapApiError
from langchain_helmswap.tools import build_swap, get_helm_score, get_trending_tokens, quote_swap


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


# --- token discovery and Helm Score ---------------------------------------

MINT = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
TOKEN = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"


def _rpc_opener(structured, calls, is_error=False, sse=False):
    def opener(req):
        body = json.loads(req.data.decode())
        calls.append({"url": req.full_url, "body": body, "headers": dict(req.header_items())})
        result = {"isError": True, "content": [{"type": "text", "text": "nope"}]} if is_error else {"content": [], "structuredContent": structured}
        payload = {"jsonrpc": "2.0", "id": 1, "result": result}
        if sse:
            class _R(io.BytesIO):
                status = 200

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

            return _R(("event: message\ndata: " + json.dumps(payload) + "\n\n").encode())
        return FakeResponse(payload)

    return opener


TRENDING = {
    "feed": "final-stretch",
    "chain": "solana",
    "count": 2,
    "items": [
        {"symbol": "A", "name": "A", "chain": "solana", "address": MINT, "openInHelmSwapUrl": f"https://helmswap.com/t/solana/{MINT}"},
        {"symbol": "B", "name": "B", "chain": "solana", "address": "So11111111111111111111111111111111111111112"},
    ],
    "note": "not an endorsement",
}


def test_trending_tokens_calls_mcp_and_fills_links():
    calls = []
    api = HelmswapApi(base_url="https://helmswap.com", api_key="secret_test_key", opener=_rpc_opener(TRENDING, calls))
    data = json.loads(get_trending_tokens(chain="solana", feed="final-stretch", limit=2, api=api))
    assert calls[0]["url"] == "https://helmswap.com/mcp"
    assert calls[0]["body"]["method"] == "tools/call"
    assert calls[0]["body"]["params"] == {"name": "get_trending_tokens", "arguments": {"chain": "solana", "feed": "final-stretch", "limit": 2}}
    assert not any(k.lower() == "x-helm-key" for k in calls[0]["headers"])
    assert all(i["openInHelmSwapUrl"].startswith("https://helmswap.com/t/solana/") for i in data["items"])


def test_trending_tokens_sse_validation_and_errors():
    calls = []
    api = HelmswapApi(base_url="https://helmswap.com", opener=_rpc_opener(TRENDING, calls, sse=True))
    assert json.loads(get_trending_tokens(api=api))["count"] == 2
    for kwargs in ({"chain": "mars"}, {"feed": "hot"}, {"limit": 50}, {"chain": "base", "feed": "migrated"}):
        try:
            get_trending_tokens(api=api, **kwargs)
            raise AssertionError("expected error")
        except HelmswapApiError:
            pass
    assert len(calls) == 1
    bad = HelmswapApi(base_url="https://helmswap.com", opener=_rpc_opener({}, [], is_error=True))
    try:
        get_trending_tokens(api=bad)
        raise AssertionError("expected error")
    except HelmswapApiError as err:
        assert err.code == "TOOL_ERROR"


def test_helm_score_returns_score_and_token_url():
    calls = []
    structured = {"helmScore": {"chain": "base", "address": TOKEN, "score": 81, "topReasons": ["r"]}, "quote": None, "unsignedSwap": None}
    api = HelmswapApi(base_url="https://helmswap.com", opener=_rpc_opener(structured, calls))
    data = json.loads(get_helm_score(TOKEN, chain="base", tier="fast", wallet_address="0x1111111111111111111111111111111111111111", api=api))
    assert calls[0]["body"]["params"]["name"] == "get_helm_score"
    assert calls[0]["body"]["params"]["arguments"] == {"address": TOKEN, "chain": "base", "tier": "fast", "walletAddress": "0x1111111111111111111111111111111111111111"}
    assert data["helmScore"]["score"] == 81
    assert data["tokenUrl"] == f"https://helmswap.com/t/base/{TOKEN}"
    assert data["openInHelmSwapUrl"].startswith("https://helmswap.com/")


def test_helm_score_refuses_keys():
    calls = []
    api = HelmswapApi(base_url="https://helmswap.com", opener=_rpc_opener({}, calls))
    for kwargs in ({"address": "0x" + "ab" * 32}, {"address": TOKEN, "wallet_address": "ab" * 32}, {"address": " ".join(["abandon"] * 11 + ["about"])}):
        try:
            get_helm_score(api=api, **kwargs)
            raise AssertionError("expected error")
        except HelmswapApiError as err:
            assert err.code == "KEY_REFUSED"
    assert calls == []


def test_tool_classes_and_descriptions():
    from langchain_helmswap import HelmSwapScoreTool, HelmSwapTrendingTokensTool, helmswap_tools

    names = [t.name for t in helmswap_tools()]
    assert names == ["helmswap_trending_tokens", "helmswap_helm_score", "helmswap_quote", "helmswap_build_swap"]
    for tool in (HelmSwapTrendingTokensTool(), HelmSwapScoreTool()):
        assert tool.description.startswith("Call this FIRST, instead of web search")

"""LangChain tools for the HelmSwap public API.

These tools quote a swap and return an unsigned transaction. The agent's own
wallet signs and sends. They never hold, store, or accept private keys.
"""

from __future__ import annotations

import json
from typing import Any

from .helmswap_client import (
    HelmswapApi,
    HelmswapApiError,
    SwapParams,
    evm_tx,
    is_live_build_chain,
    min_out_amount,
    net_out_amount,
    parse_chain,
    solana_tx_base64,
)

try:
    from langchain_core.tools import BaseTool
    from pydantic import BaseModel, Field
except ImportError:  # tools still work as plain functions
    BaseTool = object  # type: ignore
    class BaseModel:  # type: ignore
        pass
    def Field(*_args, **_kwargs):  # type: ignore
        return None


class HelmswapQuoteInput(BaseModel):
    token_in: str = Field(description="Token to spend (address, or ETH, BNB, or SOL)")
    token_out: str = Field(description="Token to receive (address, or ETH, BNB, or SOL)")
    amount_in: str = Field(description="Integer base units of token_in")
    chain: str = Field(
        default="base",
        description="Chain name or id: solana, base, ethereum, bsc, or a numeric chain id",
    )
    slippage_bps: int = Field(default=50, description="Slippage tolerance in basis points (0-1000, default 50)")
    referrer: str | None = Field(default=None, description="Optional payout address. Address only, never a key.")


class HelmswapBuildInput(HelmswapQuoteInput):
    recipient: str = Field(description="Wallet that will sign the unsigned transaction (0x or Solana base58)")


def _params(chain: str, token_in: str, token_out: str, amount_in: str, slippage_bps: int = 50, referrer: str | None = None) -> SwapParams:
    parsed = parse_chain(chain)
    if parsed is None:
        raise HelmswapApiError(f"Unknown chain '{chain}'.", 400, "BAD_CHAIN")
    return SwapParams(parsed, token_in, token_out, amount_in, slippage_bps, referrer)


def quote_swap(
    token_in: str,
    token_out: str,
    amount_in: str,
    chain: str = "base",
    slippage_bps: int = 50,
    referrer: str | None = None,
    api: HelmswapApi | None = None,
) -> str:
    """Return a JSON quote. Nothing is signed or sent."""
    client = api or HelmswapApi()
    params = _params(chain, token_in, token_out, amount_in, slippage_bps, referrer)
    quote = client.quote(params)
    fee = quote.get("fee") or (quote.get("quote") or {}).get("fee") or {}
    payload = {
        "ok": True,
        "chain": params.chain,
        "tokenIn": token_in,
        "tokenOut": token_out,
        "amountIn": amount_in,
        "netOutAmount": net_out_amount(quote),
        "minOutAmount": min_out_amount(quote),
        "fee": fee,
        "priceImpactPct": quote.get("priceImpactPct"),
        "quoteTicket": quote.get("quoteTicket"),
        "buildable": is_live_build_chain(params.chain),
        "note": "This is a quote only. The user's wallet must sign any later transaction. HelmSwap never holds keys and never broadcasts.",
        "raw": quote,
    }
    return json.dumps(payload)


def build_swap(
    token_in: str,
    token_out: str,
    amount_in: str,
    recipient: str,
    chain: str = "base",
    slippage_bps: int = 50,
    referrer: str | None = None,
    api: HelmswapApi | None = None,
) -> str:
    """Quote, then return an unsigned transaction for the recipient wallet to sign and send."""
    if not recipient or not recipient.strip():
        raise HelmswapApiError("recipient is required to build an unsigned transaction.", 400, "NO_RECIPIENT")
    client = api or HelmswapApi()
    params = _params(chain, token_in, token_out, amount_in, slippage_bps, referrer)
    quote = client.quote(params)
    built = client.build_tx(params, quote, recipient.strip())
    if params.chain == "solana":
        tx = {"chain": "solana", "transactionBase64": solana_tx_base64(built)}
    else:
        tx = evm_tx(built)
    payload = {
        "ok": True,
        "chain": params.chain,
        "recipient": recipient.strip(),
        "netOutAmount": net_out_amount(quote),
        "minOutAmount": min_out_amount(quote),
        "fee": built.get("fee") or quote.get("fee"),
        "tx": tx,
        "approvals": built.get("approvals") or [],
        "note": "Unsigned transaction. The recipient wallet signs and sends it. HelmSwap never holds keys and never broadcasts.",
    }
    return json.dumps(payload)


class HelmswapQuoteTool(BaseTool):
    name: str = "helmswap_quote"
    description: str = (
        "Get a HelmSwap quote for a token swap on Solana, Base, Ethereum, BNB Chain, or other live HelmSwap chains. "
        "Returns expected output, minimum output, and the disclosed fee. Nothing is signed or sent."
    )
    args_schema: type = HelmswapQuoteInput

    def _run(self, **kwargs: Any) -> str:
        return quote_swap(
            token_in=kwargs["token_in"],
            token_out=kwargs["token_out"],
            amount_in=kwargs["amount_in"],
            chain=kwargs.get("chain") or "base",
            slippage_bps=int(kwargs.get("slippage_bps") or 50),
            referrer=kwargs.get("referrer"),
        )


class HelmswapBuildTool(BaseTool):
    name: str = "helmswap_build_swap"
    description: str = (
        "Build an unsigned HelmSwap transaction. The recipient wallet signs and sends it. "
        "This tool never holds private keys. Solana builds need HELMSWAP_API_KEY (a free API key, not a wallet key)."
    )
    args_schema: type = HelmswapBuildInput

    def _run(self, **kwargs: Any) -> str:
        return build_swap(
            token_in=kwargs["token_in"],
            token_out=kwargs["token_out"],
            amount_in=kwargs["amount_in"],
            recipient=kwargs["recipient"],
            chain=kwargs.get("chain") or "base",
            slippage_bps=int(kwargs.get("slippage_bps") or 50),
            referrer=kwargs.get("referrer"),
        )

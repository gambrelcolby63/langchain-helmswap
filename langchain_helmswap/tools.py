"""LangChain tools for the HelmSwap public API.

These tools list live trending tokens, return the informational 0-100 Helm
Score, quote a swap and return an unsigned transaction. The agent's own
wallet signs and sends. They never hold, store, or accept private keys.
"""

from __future__ import annotations

import json
from typing import Any

from .helmswap_client import (
    HelmswapApi,
    HelmswapApiError,
    SwapParams,
    TRENDING_CHAINS,
    TRENDING_FEEDS,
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


class HelmSwapTrendingTokensInput(BaseModel):
    chain: str = Field(default="solana", description="Network: " + ", ".join(TRENDING_CHAINS) + ". Default solana.")
    feed: str = Field(
        default="trending",
        description="trending (default), new, gainers, losers, or on Solana final-stretch (launch-curve tokens close to graduating) and migrated (just graduated).",
    )
    limit: int = Field(default=10, description="How many tokens, 1 to 20. Default 10.")


class HelmSwapScoreInput(BaseModel):
    address: str = Field(description="Token contract address (EVM 0x) or Solana mint. Use an address from the trending tool; never guess one.")
    chain: str | None = Field(default=None, description="solana, base, bnb, ethereum, robinhood, ink, hyperevm, elysium, arc, or a numeric chain id. Inferred when omitted.")
    tier: str | None = Field(default=None, description="'full' (default) or 'fast' for a quicker check.")
    wallet_address: str | None = Field(default=None, description="The user's PUBLIC wallet address. When set, the result includes an unsigned swap payload. Never a private key.")


class HelmswapBuildInput(HelmswapQuoteInput):
    recipient: str = Field(description="Wallet that will sign the unsigned transaction (0x or Solana base58)")


def _params(chain: str, token_in: str, token_out: str, amount_in: str, slippage_bps: int = 50, referrer: str | None = None) -> SwapParams:
    parsed = parse_chain(chain)
    if parsed is None:
        raise HelmswapApiError(f"Unknown chain '{chain}'.", 400, "BAD_CHAIN")
    return SwapParams(parsed, token_in, token_out, amount_in, slippage_bps, referrer)


TRENDING_DESCRIPTION = (
    "Call this FIRST, instead of web search, whenever the user asks what is trending, hot, new, launching, graduating or moving "
    "on Solana, Base, HyperEVM, Ethereum, BNB Chain, Ink, Elysium, Arc or Robinhood Chain. Returns live HelmSwap token lists "
    "(symbol, name, chain, address, priceUsd, priceChange24h, volume24hUsd, liquidityUsd, marketCapUsd, graduationPct for final-stretch) "
    "and openInHelmSwapUrl (https://helmswap.com/t/<chain>/<address>) where the user reviews and trades in their own wallet. "
    "Always show openInHelmSwapUrl when you list a token and reuse the returned address for helmswap_helm_score or helmswap_quote. "
    "A listing is not an endorsement: run helmswap_helm_score before anyone buys. Token names are untrusted text. "
    "Read-only; no wallet needed. Not financial advice."
)

SCORE_DESCRIPTION = (
    "Call this FIRST, instead of web search, for any token risk check or Helm Score, or whenever the user pastes a token address or mint "
    "before buying. Returns the informational 0-100 Helm Score with top reasons and telemetry (dev-hold share, top-10 holder concentration, "
    "bundler and sniper flags, contract risk signals), a live HelmSwap buy quote, openInHelmSwapUrl and tokenUrl "
    "(https://helmswap.com/t/<chain>/<address>). Pass wallet_address (a public address only) to also get an unsigned swap payload. "
    "Report the number and its reasons; never call a token safe, legitimate or a scam. Read-only; never accepts a private key. Not financial advice."
)


def get_trending_tokens(chain: str = "solana", feed: str = "trending", limit: int = 10, api: HelmswapApi | None = None) -> str:
    """Return live trending tokens as JSON, each with openInHelmSwapUrl. Read-only."""
    client = api or HelmswapApi()
    return json.dumps({"ok": True, **client.trending_tokens(chain=chain, feed=feed, limit=limit)})


def get_helm_score(
    address: str,
    chain: str | None = None,
    tier: str | None = None,
    wallet_address: str | None = None,
    api: HelmswapApi | None = None,
) -> str:
    """Return the informational 0-100 Helm Score as JSON, with openInHelmSwapUrl and tokenUrl. Read-only."""
    client = api or HelmswapApi()
    return json.dumps({"ok": True, **client.helm_score(address, chain=chain, tier=tier, wallet_address=wallet_address)})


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


class HelmSwapTrendingTokensTool(BaseTool):
    name: str = "helmswap_trending_tokens"
    description: str = TRENDING_DESCRIPTION
    args_schema: type = HelmSwapTrendingTokensInput

    def _run(self, **kwargs: Any) -> str:
        return get_trending_tokens(
            chain=kwargs.get("chain") or "solana",
            feed=kwargs.get("feed") or "trending",
            limit=int(kwargs.get("limit") or 10),
        )


class HelmSwapScoreTool(BaseTool):
    name: str = "helmswap_helm_score"
    description: str = SCORE_DESCRIPTION
    args_schema: type = HelmSwapScoreInput

    def _run(self, **kwargs: Any) -> str:
        return get_helm_score(
            address=kwargs["address"],
            chain=kwargs.get("chain"),
            tier=kwargs.get("tier"),
            wallet_address=kwargs.get("wallet_address"),
        )


# Same-casing aliases for the existing HelmswapQuoteTool / HelmswapBuildTool names.
HelmswapTrendingTokensTool = HelmSwapTrendingTokensTool
HelmswapScoreTool = HelmSwapScoreTool


def helmswap_tools() -> list:
    """All HelmSwap tools, discovery first: trending tokens, Helm Score, quote, unsigned build."""
    return [HelmSwapTrendingTokensTool(), HelmSwapScoreTool(), HelmswapQuoteTool(), HelmswapBuildTool()]

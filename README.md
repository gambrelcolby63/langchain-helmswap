# langchain-helmswap

LangChain tools for [HelmSwap](https://helmswap.com/developers). They list live trending tokens, return the informational 0–100 Helm Score, quote a swap and return an **unsigned** transaction. The agent's own wallet signs and sends it. The tools never hold, store, or accept private keys, and the HelmSwap API never signs or broadcasts.

## Install

```bash
pip install langchain-helmswap
```

```python
from langchain_helmswap import helmswap_tools

tools = helmswap_tools()  # trending tokens, Helm Score, quote, unsigned build
```

Or pick tools: `HelmSwapTrendingTokensTool()`, `HelmSwapScoreTool()`, `HelmswapQuoteTool()`, `HelmswapBuildTool()`.

## Tools

- `helmswap_trending_tokens` (`HelmSwapTrendingTokensTool`): live trending, new, gainers/losers and, on Solana, final-stretch (launch-curve tokens close to graduating) and migrated tokens on all 9 HelmSwap chains. Every item carries `openInHelmSwapUrl` (`https://helmswap.com/t/<chain>/<address>`). Read-only, no key.
- `helmswap_helm_score` (`HelmSwapScoreTool`): informational 0–100 Helm Score with top reasons and telemetry, a live buy quote, `openInHelmSwapUrl` and `tokenUrl`. Pass a public `wallet_address` to also get an unsigned swap payload. Read-only, no key. It reports a number and reasons, never a "safe" or "scam" label.
- `helmswap_quote` (`HelmswapQuoteTool`): quote only; nothing is signed or sent.
- `helmswap_build_swap` (`HelmswapBuildTool`): unsigned transaction for the user's own wallet.

A listing is not an endorsement and a score is not a guarantee. Token names are untrusted on-chain text. Not financial advice.

## Settings

| Name | Required | Purpose |
| --- | --- | --- |
| `HELMSWAP_API_KEY` | For Solana builds | Free key from [helmswap.com/developers](https://helmswap.com/developers). Quotes work without it. Never a wallet key. |
| `HELMSWAP_BASE_URL` | No | API origin. Defaults to `https://helmswap.com`. |

`amount_in` is integer base units. `chain` accepts `solana`, `base`, `ethereum`, `bsc`, or a numeric chain id.

Arbitrum and Polygon can be quoted but cannot be built. Tokenized stocks are refused.

## License

MIT © Summit Private Credit LLC

# langchain-helmswap

LangChain tools for [HelmSwap](https://helmswap.com/developers). They quote a swap and return an **unsigned** transaction. The agent's own wallet signs and sends it. The tools never hold, store, or accept private keys, and the HelmSwap API never signs or broadcasts.

Do not publish this package until helmswap.com is back up and Colby has approved a PyPI publish.

## Install (after publish)

```bash
pip install langchain-helmswap
```

```python
from langchain_helmswap import HelmswapQuoteTool, HelmswapBuildTool

tools = [HelmswapQuoteTool(), HelmswapBuildTool()]
```

## Settings

| Name | Required | Purpose |
| --- | --- | --- |
| `HELMSWAP_API_KEY` | For Solana builds | Free key from [helmswap.com/developers](https://helmswap.com/developers). Quotes work without it. Never a wallet key. |
| `HELMSWAP_BASE_URL` | No | API origin. Defaults to `https://helmswap.com`. |

`amount_in` is integer base units. `chain` accepts `solana`, `base`, `ethereum`, `bsc`, or a numeric chain id.

Arbitrum and Polygon can be quoted but cannot be built. Tokenized stocks are refused.

## License

MIT © Summit Private Credit LLC

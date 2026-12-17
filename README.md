# korea-data-mcp
[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-hyungseok2051-korea-data-mcp-367ac314/badge.svg)](https://www.tensorblock.co/mcp/servers/github-hyungseok2051-korea-data-mcp-367ac314)


**Korean public data for AI agents — one MCP server, seven tools, official sources.**

Korea publishes a lot of high-value data for free (startup grants, apartment sale
prices, tourism, real-time music charts), but it is scattered across a dozen
data.go.kr services in XML, Korean-only labels and one-key-per-dataset forms.
This server turns four of those feeds into clean, English-labelled MCP tools any
agent can call, with three paid tools for bulk and comparison work.

- **Free, no key** for the four entry tools — they work the moment the server runs.
- **Official sources only**: Apple Music Marketing Tools RSS and data.go.kr
  OpenAPI (K-Startup, 기업마당, 국토교통부, 소상공인시장진흥공단, 한국관광공사).
- **Pro ($15/month via an MCPize subscription or Polar.sh)** adds bulk export,
  eligibility matching and
  district comparison. Unlicensed calls return a friendly upgrade message, never
  an error.
- **Markdown answers** with source and fetch time, so an agent can quote them.

```
korea_kpop_top_charts        Apple Music Korea real-time chart
korea_startup_grants_search  newest K-Startup + 기업마당 announcements
korea_realestate_trades      apartment sale prices + commercial mix
korea_tourism_search         official English attractions & festivals
──────────────────────────── Pro ────────────────────────────
korea_data_bulk_export       up to 100 rows per domain, one report
korea_startup_grants_match   eligibility filter, deadline-first order
korea_realestate_compare     district vs district price comparison
```

## Try it before you install

[![korea-data-mcp MCP server – quality and maintenance score on Glama](https://glama.ai/mcp/servers/hyungseok2051/korea-data-mcp/badges/score.svg)](https://glama.ai/mcp/servers/hyungseok2051/korea-data-mcp)

- Browse the tools and the quality score on [Glama](https://glama.ai/mcp/servers/hyungseok2051/korea-data-mcp) (maintainer verified)
- Try the hosted endpoint without installing anything: `npx add-mcp 'https://korea-data-mcp.mcpize.run'`, Pro from $15/month on [MCPize](https://mcpize.com/mcp/korea-data-mcp)
- Listed in the [official MCP Registry](https://registry.modelcontextprotocol.io) as `io.github.hyungseok2051/korea-data-mcp` and on [mcpservers.org](https://mcpservers.org/servers/hyungseok2051/korea-data-mcp)

---

## Quick start

### 1. Run locally (stdio)

```bash
git clone https://github.com/hyungseok2051/korea-data-mcp.git
cd korea-data-mcp

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

export DATA_GO_KR_API_KEY=...      # free key, see below
python -m korea_data_mcp           # speaks MCP over stdio
```

### 2. Add to an MCP client

Claude Desktop (`~/Library/Application Support/Claude/claude_desktop_config.json`
on macOS, `%APPDATA%\Claude\claude_desktop_config.json` on Windows):

```json
{
  "mcpServers": {
    "korea-data": {
      "command": "python",
      "args": ["-m", "korea_data_mcp"],
      "cwd": "/absolute/path/to/korea-data-mcp",
      "env": {
        "PYTHONPATH": "/absolute/path/to/korea-data-mcp/src",
        "DATA_GO_KR_API_KEY": "your-data-go-kr-key",
        "POLAR_LICENSE_KEY": "optional-pro-license"
      }
    }
  }
}
```

Cursor / VS Code / any HTTP-capable client:

```json
{ "mcpServers": { "korea-data": { "url": "https://<your-host>/mcp" } } }
```

### 3. Run the HTTP transport (what hosting platforms use)

```bash
MCP_TRANSPORT=http MCP_PORT=8000 python -m korea_data_mcp
# → http://localhost:8000/mcp
```

### 4. Docker

```bash
docker build -t korea-data-mcp .
docker run -p 8000:8000 -e DATA_GO_KR_API_KEY=... korea-data-mcp
```

`docker build` was not run in the build environment (no Docker daemon there);
the image definition is standard `python:3.12-slim` + `pip install -r requirements.txt`.

---

## Getting the data.go.kr key (free, ~5 minutes)

1. Sign up at <https://www.data.go.kr> (Korean phone or foreigner ID accepted).
2. Search each dataset and press **활용신청** (apply for use) — approval is automatic
   for these five:
   - `15125364` 창업진흥원 K-Startup 지원사업 공고
   - `15157820` 중소벤처기업부 기업마당 지원사업 공고
   - `15126468` 국토교통부 아파트 매매 실거래가
   - `15012005` 소상공인시장진흥공단 상가(상권)정보
   - `15101753` 한국관광공사 영문 관광정보
3. **마이페이지 → 데이터활용 → 인증키 발급** — copy the 64-character
   *Encoding* key into `DATA_GO_KR_API_KEY`.

One key covers every service once each dataset is approved. The key is read from
the environment only: it is never written to a response, a log line, or this
repository (`http.scrub()` also strips it from upstream error messages).

---

## Tools

### Free tier — no key, no license

| Tool | What it returns | Parameters |
| --- | --- | --- |
| `korea_kpop_top_charts` | Apple Music Korea most-played songs or albums with rank, artist, genre, release date, link | `limit` 1–25 (default 10), `chart` `songs`\|`albums`, `kpop_only` |
| `korea_startup_grants_search` | Newest open grant announcements from K-Startup + 기업마당: title, organizer, target, region, deadline, D-day, official link | `keyword`, `region`, `limit` ≤5, `include_closed` |
| `korea_realestate_trades` | Reported apartment sale prices for one district/month (억 + KRW), optional shop-count and industry mix | `region` (`강남구` or `11680`), `month` `YYYYMM`, `limit` ≤5, `include_commercial` |
| `korea_tourism_search` | Official English attractions, festivals, culture, shopping, dining, lodging with coordinates | `keyword`, `region`, `content_type`, `limit` ≤5 |

Sample output (real data, 2026-12-08):

```
## Startup & SME grant announcements
scanned 700 announcements

1. **2026 예비창업패키지 INU 창업준비 아카데미(2기) 교육생 모집공고**
   - 국립대학법인 인천대학교 · K-Startup
   - Target: 창업을 준비하는 경인권(경기도, 인천) 예비창업자 … Category: 사업화 · Region: 인천
   - Deadline: 2026-12-27 (D-19) (open)
   - https://www.k-startup.go.kr/web/contents/bizpbanc-ongoing.do?schM=view&pbancSn=179935
```

### Pro tier — MCPize subscription or Polar.sh license key, $15/month

| Tool | What it returns | Parameters |
| --- | --- | --- |
| `korea_data_bulk_export` | One structured report: chart + grants + trades + tourism, up to 100 rows per domain, with availability counts | `license_key`, `domains` (subset), `limit` ≤100, `region`, `keyword` |
| `korea_startup_grants_match` | Open announcements filtered by target/region/keywords, sorted by closing date with D-day | `license_key`, `target`, `region`, `keywords[]`, `limit` ≤100, `only_open` |
| `korea_realestate_compare` | District vs district: trade count, median/average price, price per m², median change, top complexes, monthly trend | `license_key`, `districts[]`, `months` 1–6 |

**Two ways in, no configuration needed:**

- **On MCPize** (https://korea-data-mcp.mcpize.run) a paid subscription to this
  server is enough. The MCPize gateway adds `X-MCPize-Subscription-ID` to every
  request from a subscriber and clients cannot set those headers themselves, so
  the Pro tools open with no key at all. A signed-out or unsubscribed caller
  still gets the free tools plus the upgrade link.
- **Anywhere else**, a Polar.sh license key (`license_key` argument or
  `POLAR_LICENSE_KEY`).

Unlicensed Pro call (exactly what the agent receives — no exception):

```
### korea_data_bulk_export is a Pro tool

No license key was found, so this call was answered as a free user. Pro unlocks
this tool and the other two Pro tools for $15/month.

**Included in Pro ($15/month):** …
**Free tools you can use right now:** …
Upgrade: https://polar.sh/YOUR-STORE/korea-data-mcp
```

### Free vs Pro

| | Free | Pro ($15/mo) |
| --- | --- | --- |
| K-Pop chart | 25 entries | 100 rows per export |
| Grant search | 5 newest | 100 matching, deadline-sorted |
| Real estate | 5 trades, 1 district | 100 trades, 6 districts compared over 6 months |
| Tourism | 5 places | 100 places |
| Commercial district mix | 1 district | included per export |
| API key | data.go.kr (free) | data.go.kr (free) + MCPize subscription or Polar license |

---

## Configuration

| Variable | Required | Purpose |
| --- | --- | --- |
| `DATA_GO_KR_API_KEY` | yes (except charts) | data.go.kr OpenAPI key |
| `POLAR_ORGANIZATION_ID` | for Pro | Your Polar.sh organization id; scopes license validation to your store |
| `POLAR_BENEFIT_ID` | recommended | License-key benefit id, so a key for another product cannot unlock this server |
| `POLAR_LICENSE_KEY` | optional | Single-tenant deployments can bake the key in; otherwise clients pass `license_key` |
| `POLAR_CHECKOUT_URL` | optional | Upgrade link shown in the free-tier message |
| `POLAR_API_BASE` | optional | Defaults to `https://api.polar.sh`; also used by the test mock |
| `MCP_TRANSPORT` | optional | `stdio` (default) or `http` (streamable HTTP) |
| `MCP_HOST` / `MCP_PORT` / `PORT` | optional | HTTP bind address, default `0.0.0.0:8000` |
| `CACHE_TTL_*` | optional | Not exposed; tuning lives in `config.CACHE_TTL` |

**Pro validation**, in this order:

1. `X-MCPize-Subscription-ID` on the request — instant, no network call, no key.
2. `POST https://api.polar.sh/v1/customer-portal/license-keys/validate`
   with `{"key", "organization_id", "benefit_id"}`. `200` = valid, `404` = invalid,
   anything else fails closed. Results are cached in-process (10 min valid, 2 min
   invalid, 30 s on network failure) so a chat session does not re-validate on
   every call.

---

## Deployment

### Smithery (registry + hosted stdio)

`smithery.yaml` is included and uses the stdio `startCommand` format with a
`configSchema`, so Smithery collects the keys and injects them as environment
variables. Steps that need your account:

1. Push this repository to GitHub (see the checklist at the end of this file).
2. Sign in at <https://smithery.ai> with GitHub → **Add Server** → pick the repo.
3. Smithery reads `smithery.yaml`; paste `DATA_GO_KR_API_KEY` (and
   `POLAR_ORGANIZATION_ID` once Polar exists) in the configuration step.
4. Publish. The listing URL becomes `https://smithery.ai/server/<owner>/korea-data-mcp`.

### MCPize (hosted HTTP, free tier: 1 server, 250K requests/month)

`mcpize.yaml` is included (`runtime: python`, `startCommand: http`).

```bash
npm i -g mcpize          # or: npx mcpize
mcpize login
mcpize deploy            # from the repository root
# → https://korea-data-mcp.mcpize.run/mcp
```

Free plan allows **one secret per server** — store `DATA_GO_KR_API_KEY` there and
let Pro users pass `license_key` per call, or add `POLAR_ORGANIZATION_ID` as the
single secret after upgrading to Starter ($9).

### Fly.io / Render (own container, always-on)

```bash
# Fly.io
fly launch --no-deploy --name korea-data-mcp
fly secrets set DATA_GO_KR_API_KEY=... POLAR_ORGANIZATION_ID=...
fly deploy

# Render: connect the repo → New Web Service → Docker → port 8000
#         env: DATA_GO_KR_API_KEY, POLAR_ORGANIZATION_ID
```

`fly.toml` and `render.yaml` are included with placeholders. Both free tiers sleep
when idle; the first request after a sleep takes a few seconds.

### Polar.sh (Pro billing) — account steps

Only you can create this account; the code is already wired for it.

1. Sign in at <https://polar.sh> (GitHub login works) → create an **Organization**.
2. **Settings → Identifiers**: copy the organization id →
   `POLAR_ORGANIZATION_ID`.
3. **Products → New product**: name `Korea Data MCP Pro`, price **$15/month**,
   type **Subscription**.
4. **Benefits → New benefit → License keys** on that product. Copy its id →
   `POLAR_BENEFIT_ID`. Keep activation limit permissive (5+): MCP clients restart
   often.
5. Copy the product checkout link → `POLAR_CHECKOUT_URL`.
6. **Finance → Payouts**: connect a Korean bank account or Payoneer. Polar pays in
   KRW-converted USD; individual sellers need 사업자등록 or a confirmed tax
   interview for KR payouts — Polar's onboarding asks for this once.
7. Redeploy with the new variables, buy a test license (or use Polar's sandbox at
   `https://sandbox-api.polar.sh` via `POLAR_API_BASE`), then call
   `korea_data_bulk_export` with `license_key` set.

---

## Testing

```bash
pip install -r requirements.txt pytest pytest-asyncio

# Offline: parsing, district lookup, license gating, HTTP transport
PYTHONPATH=src pytest tests/test_units.py tests/test_http_transport.py -q

# Live: real data.go.kr + Apple Music calls through the real MCP server
DATA_GO_KR_API_KEY=... PYTHONPATH=src:tests pytest tests/test_free_tools.py -q

# Pro gating against a local Polar mock (valid / invalid / missing key, caching)
DATA_GO_KR_API_KEY=... PYTHONPATH=src:tests pytest tests/test_pro_gating.py -q

# Regenerate the sample outputs in tests/outputs/
DATA_GO_KR_API_KEY=... PYTHONPATH=src:tests python tests/render_samples.py
```

`tests/mock_polar.py` serves `/v1/customer-portal/license-keys/validate` locally;
`TEST-VALID-KEY-0001` returns `200 granted`, anything else `404`.

---

## Data sources, attribution and limits

| Tool | Dataset | Provider |
| --- | --- | --- |
| charts | Apple Music Marketing Tools RSS (`rss.marketingtools.apple.com`) | Apple |
| grants | 15125364, 15157820 | 창업진흥원, 중소벤처기업부 |
| real estate | 15126468, 15012005 | 국토교통부, 소상공인시장진흥공단 |
| tourism | 15101753 | 한국관광공사 |

All datasets are 공공데이터포털 open data (공공누리 제1유형, source attribution
required — every response names its source). The MOLIT trade feed lags about one
month; `korea_realestate_trades` automatically falls back to the newest month with
reported trades. Announcements are deduplicated by their original id and never
include contact e-mail addresses or phone numbers.

Not included on purpose: resident registration data, anything needing a
user-scoped login, and any personal data. The server is read-only.

## License

MIT — see `LICENSE`.

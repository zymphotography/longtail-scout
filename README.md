# LongTail Scout

**Autonomous long-tail Solana token scout — Superteam × CoinGecko "Long Tail" hackathon, AI agents track.**

LongTail Scout finds and monitors low market-cap ("long-tail") Solana tokens using **live CoinGecko data**. It scores every candidate with transparent, explainable rules, flags risks, raises alerts (new liquid pool, volume spike, sharp price move), and publishes a ranked watchlist as Markdown + JSON + a self-contained HTML report you can open in any browser.

No API key required. No fake data — if the CoinGecko API is unreachable, the run fails loudly instead of inventing tokens.

*Data by CoinGecko API.*

## How the CoinGecko API is used

All four sources are CoinGecko endpoints. Two modes, and they must not be
mixed up:

| Mode | Host | Key header |
|---|---|---|
| **Keyless** (no `COINGECKO_API_KEY`) | `api.coingecko.com/api/v3` | none |
| **Keyed** (`COINGECKO_API_KEY` set) | `pro-api.coingecko.com/api/v3` | `x-cg-pro-api-key` |

The Analyst key is a **Pro** key: it belongs on the Pro host with the Pro
header. An earlier version of the client sent it as `x-cg-demo-api-key` to
`api.coingecko.com`, which the Pro key is rejected on — fixed 2026-12-03.
The key is read from the `COINGECKO_API_KEY` env var only (never a flag, a
file, or a hardcoded value), travels only in the request header, and is
never printed or stored by the scout. The endpoints are the same in both
modes:

| Endpoint | What it provides |
|---|---|
| `GET /coins/markets?category=solana-ecosystem&order=market_cap_asc` | Lowest market-cap Solana-ecosystem coins (price, volume, mcap, FDV, 24h change) |
| `GET /onchain/networks/solana/new_pools` | Newest Solana DEX pools (reserve/liquidity, volume, FDV, pool age, txns) |
| `GET /onchain/networks/solana/trending_pools` | Hottest Solana DEX pools right now |
| `GET /search/trending` | Trending coins (context for the `TRENDING` alert) |
| `GET /news?coin_id=<id>` *(PRO-only)* | Latest news for a coin — context for the top-5 tokens that have a CoinGecko coin id (up to 3 each) |
| `GET /insights?coin_id=<id>` *(PRO-only)* | Latest insights for a coin — same top-5 context as `/news` |

**News & insights context.** After ranking, the scout fetches up to 3 news items and 3 insights per top-5 token that has a CoinGecko `coin_id`, and shows them in a "News & insights (top 5)" section of the report. Two honest limits: `/news` and `/insights` are PRO-only endpoints (verified 2026-12-03: keyless they answer HTTP 401, error 10005; with an Analyst key they return HTTP 200), so keyless runs skip them gracefully and say so under "Source warnings" — the run still completes. And pool-only tokens have no `coin_id`, so news can't be filtered for them; the report notes that per token. In the 2026-12-02 runs all top-5 tokens were pool-only, so the section records the gap instead of inventing context.

**Data sources / evidence.** The report has a "Data sources / evidence" section mapping every reported figure to the exact API request(s) behind it — full URLs with query strings, plus the HTTP status of each call. The API key, if any, travels only in the request header and never appears in a URL.

## How Solana is used

Every candidate is a Solana-ecosystem token: either listed in CoinGecko's `solana-ecosystem` category or traded in a Solana DEX pool (base token vs SOL/USDC). Pool entries link to their GeckoTerminal Solana pool page, and pool addresses are Solana addresses. The long-tail ceiling (default $10M market cap / FDV) is what makes this a *long-tail* scout, not a top-100 list.

## How the score works (0–100, transparent)

| Component | Points | Rule |
|---|---|---|
| Liquidity | 0–25 | Log scale of pool reserve. If no reserve is reported, 24h volume is used as a proxy but capped at 12 so volume can't count twice. |
| Volume | 0–25 | Log scale of 24h trading volume. |
| Momentum | 0–20 | 24h price change. A move over +300% in a day scores only 5 — that's pump risk, not quality. |
| Size band | 0–15 | Full marks for $100k–$10M market cap / FDV. |
| Activity | 0–15 | Unique 24h traders (pools) or volume/market-cap ratio (market rows). |

Risk flags (warnings, not exclusions): `LOW_LIQUIDITY`, `NO_VOLUME`, `EXTREME_MOVE`, `STEEP_DROP`, `BRAND_NEW_POOL` / `NEW_POOL_24H`, `HIGH_FDV_VS_MCAP`, `NO_TRADERS_24H`, `UNKNOWN_SIZE`.

Alerts: `NEW_POOL_LIQUID` (pool < 24h old with real liquidity/volume), `VOLUME_SPIKE` (24h volume ≥ 3× liquidity), `SHARP_MOVE` (|24h change| ≥ 100%), `TRENDING` (in CoinGecko trending top 15).

## Setup

Python 3.9+.

```bash
git clone <repo-url> long-tail && cd long-tail
pip install -r requirements.txt   # only dependency: requests
```

No account, no key, no config file needed for the core.

## Run

```bash
python scout.py
```

One command. Writes to `./output/`:

- `watchlist.md` — ranked watchlist with alerts and scoring explainer
- `watchlist.json` — full machine-readable result (scores, breakdowns, flags, API audit trail)
- `report.html` — self-contained HTML report; open it in a browser for the demo

### Options

```bash
python scout.py --limit 30 --min-liquidity 5000 --max-market-cap 5000000
python scout.py --output-dir evidence/2026-12-02T15-26Z
python scout.py --watch 3600        # re-run every hour (Ctrl-C to stop)
```

| Flag | Default | Meaning |
|---|---|---|
| `--limit` | 20 | Watchlist size |
| `--min-liquidity` | 1000 | Min pool reserve (USD) to keep a pool |
| `--min-volume` | 100 | Min 24h volume (USD) to keep a candidate |
| `--max-market-cap` | 10,000,000 | Long-tail ceiling: max market cap / FDV (USD) |
| `--output-dir` | `output` | Where the three report files go |
| `--watch SECONDS` | 0 (once) | Repeat every N seconds |

### Optional API key

A free CoinGecko **Analyst** plan key raises the rate limits and makes the onchain endpoints reliable. Get one from the free-access form on CoinGecko's API page, then:

```bash
export COINGECKO_API_KEY=CG-xxxxxxxxxxxxxxxx
python scout.py
```

With a key set, the scout switches to the Pro host (`pro-api.coingecko.com`)
and sends the key as the `x-cg-pro-api-key` header; without a key it stays on
the public demo host with no key header. The key is read from the env var
only and is never written to a file by the scout — keep it out of the repo
(`.env` is gitignored; only `.env.example` is committed). Verified
2026-12-03: all four core endpoints return HTTP 200 on the Pro host with the
Analyst key, checked through the stored credential (see `SUBMISSION_CHECKLIST.md`
for the honest status — a full keyed `scout.py` run was not executed, because
the key cannot leave the secure vault).

Without a key the core works, but note the known limitation below.

## Sample output

Live run, 2026-12-02 15:26 UTC (see `evidence/` for the full files):

```
1. mihao    — score 81.1 — solid 24h volume $909,956; deep liquidity $288,652; -5.3% / 24h; pool 37.9d old
2. Warren   — score 77.8 — heavy 24h volume $7,237,741; liquidity $79,438; +1830.9% / 24h; pool 16.2h old; risk: EXTREME_MOVE, NEW_POOL_24H
3. Jellykit — score 76.6 — heavy 24h volume $3,899,193; liquidity $68,853; +2353.5% / 24h; pool 7.7h old; risk: EXTREME_MOVE, NEW_POOL_24H
Alerts (32): 18× NEW_POOL_LIQUID, 9× VOLUME_SPIKE, 4× SHARP_MOVE, 1× TRENDING
```

560 raw candidates scored, 83 passed the filters, 79 unique tokens, top 20 published.

Post-upgrade re-run, 2026-12-02 17:56 UTC (news/insights + evidence sections added): same 560 raw candidates, 85 after filters, top 3 identical — mihao 80.0, Warren 78.7, Jellykit 76.7 — 35 alerts. Scoring rules unchanged; the small moves are live data, not code changes.

Post-fix re-run, 2026-12-02 17:59 UTC (keyed-mode fix: Pro host + `x-cg-pro-api-key` header when a key is set, keyless unchanged): 560 raw candidates, 89 after filters, top 3 identical in the same order — mihao 80.0, Warren 78.7, Jellykit 76.8 — 37 alerts, all 6 API calls HTTP 200, no source warnings. Keyless behaviour unchanged by the fix.

## Known limitations

- **Keyless onchain endpoints are flaky.** `/onchain/.../new_pools` and `/trending_pools` intermittently answer HTTP 401 without a key under load (verified 2026-12-02: the identical call 401s, then returns 200 seconds later). The scout retries once after 15s; if it still 401s, that source is skipped, the gap is recorded in the report under "Source warnings", and the run continues on the sources that work. A free Analyst API key removes this entirely. Endpoints confirmed key-gated (not used): `/onchain/networks/solana/pools` (list), `/onchain/networks/solana/pools/{address}`, `/coins/list/new` (PRO only).
- **News & insights are PRO-only.** `/news` and `/insights` answer HTTP 401 (error 10005) without a key, so keyless runs skip them gracefully — one "Source warnings" entry per endpoint — instead of failing. With an Analyst key they return HTTP 200 (verified live 2026-12-03). They are only fetched for top-5 tokens that have a CoinGecko `coin_id`; pool-only tokens have none, so the report records that per token instead of guessing.
- **Rate limits.** The free demo tier is rate-limited; the scout waits 2s between calls, retries 429/5xx with backoff, and honours `Retry-After`. A full run makes 6 API calls and takes ~35–45s.
- **Tokens with unknown market cap** (CoinGecko reports none) pass the long-tail ceiling — the scout refuses to exclude what it can't measure — and carry the `UNKNOWN_SIZE` flag.
- **Same token, several pools** is collapsed to one watchlist row (best-scoring pool).
- This is a research tool, not financial advice. Long-tail tokens are extremely risky; verify any token on-chain (GeckoTerminal link in the JSON) before acting.

## Project layout

```
scout.py            # the whole agent: fetch, score, alert, report
requirements.txt    # requests only
README.md           # this file
DEMO_NOTES.md       # exact commands for a 3-minute demo video
evidence/           # real live runs (timestamped watchlist.md/json/html + TEST_LOG.md)
```

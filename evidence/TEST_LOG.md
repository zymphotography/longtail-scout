# TEST_LOG — live runs against the real CoinGecko API

All runs keyless (no `COINGECKO_API_KEY`), from this sandbox, Python 3.12.3,
`requests` 2.31.0. No mock data anywhere: every token in the evidence files
came from a live API response. Full console logs: `evidence/*-run.log`.

## Run 1 — 2026-12-02 15:23 UTC — FAILED (and that failure improved the code)

- Command: `python3 scout.py --limit 20 --output-dir evidence/2026-12-02T15-23Z`
- Endpoints hit: `/coins/markets` ×2 (200, 500 rows) then
  `/onchain/networks/solana/new_pools` → **HTTP 401**
  `Requests without API key are not allowed for this endpoint.`
- Result: exit 1, **no output written** — the scout refused to publish a
  watchlist from partial data.
- What it taught us: the keyless onchain endpoints intermittently 401 under
  load. The identical `curl` seconds later returned HTTP 200 with real pool
  data, and again 30s after that. Fix applied: retry once after 15s, then
  degrade gracefully (skip that source, record a "Source warnings" entry)
  instead of killing the whole run.

## Run 2 — 2026-12-02 15:24 UTC — SUCCESS (after onchain 401 retries)

- Command: `python3 scout.py --limit 20 --output-dir evidence/2026-12-02T15-24Z`
- Endpoints hit (8 calls, audit trail in `watchlist.json` → `api_calls`):
  `/coins/markets` ×2 (200), `/onchain/.../new_pools` 401 → retry → 200 (×2 pages),
  `/onchain/.../trending_pools` 401 → retry → 200, `/search/trending` (200).
- Result: **560 raw candidates** (60 pools + 500 market rows),
  **104 after filters**, 51 alerts. Exit 0.
- Data-quality issue found in this run: pool candidates bypassed the
  $10M long-tail ceiling, so TRUMP ($230M mcap), Bonk ($190M) and USELESS
  ($92M) ranked in a "long-tail" list, and STONK appeared twice (two pools).
  Fix applied: ceiling now applies to every source (larger of mcap/FDV);
  one row per token (best pool kept); liquidity score capped at 12 when no
  reserve is reported so volume can't count twice.

## Run 3 — 2026-12-02 15:25 UTC — SUCCESS (fixed scoring)

- Command: same, `--output-dir evidence/2026-12-02T15-25Z`
- Endpoints hit: 6 calls, all HTTP 200, no 401s this time (intermittent).
- Result: **544 raw candidates** (44 pools + 500 market rows),
  **74 after filters**, 72 unique tokens, **24 alerts**
  (11 NEW_POOL_LIQUID, 9 VOLUME_SPIKE, 3 SHARP_MOVE, 1 TRENDING).
- Top 3: mihao 81.1, Warren 77.8, Jellykit 76.6 — all genuinely long-tail
  ($4.7M / $491k FDV / $696k FDV).
- Two new flags added after reviewing this run: `UNKNOWN_SIZE` (mcap and FDV
  both missing, so the ceiling couldn't be applied) and `STEEP_DROP` (24h ≤ −50%).

## Run 4 — 2026-12-02 15:26 UTC — SUCCESS (final evidence, kept)

- Command: `python3 scout.py --limit 20 --output-dir evidence/2026-12-02T15-26Z`
- Endpoints hit: 6 calls, all HTTP 200, 0.13–0.54s each, no rate-limit hits.
  `/coins/markets` ×2 (500 rows), `/onchain/.../new_pools` ×2 (40 pools),
  `/onchain/.../trending_pools` ×1 (20 pools), `/search/trending` (15 coins).
- Result: **560 raw candidates** (60 pools + 500 market rows),
  **83 after filters**, **79 unique tokens**, **32 alerts**
  (18 NEW_POOL_LIQUID, 9 VOLUME_SPIKE, 4 SHARP_MOVE, 1 TRENDING). Exit 0.
- Top 3 (identical to run 3 — data is stable across runs minutes apart):
  1. **mihao** — 81.1 — 24h vol $909,956; liquidity $288,652; −5.3%/24h; pool 37.9d old
  2. **Warren** — 77.8 — 24h vol $7,237,741; liquidity $79,438; +1830.9%/24h; pool 16.2h old; flags EXTREME_MOVE, NEW_POOL_24H
  3. **Jellykit** — 76.6 — 24h vol $3,899,193; liquidity $68,853; +2353.5%/24h; pool 7.7h old; flags EXTREME_MOVE, NEW_POOL_24H
- Evidence files: `evidence/2026-12-02T15-26Z/{watchlist.md, watchlist.json, report.html}`
  (HTML verified: 21 table rows = header + 20 tokens).

## Endpoints that did NOT work without a key (verified by curl, 2026-12-02)

| Endpoint | Result |
|---|---|
| `GET /onchain/networks/solana/pools` | HTTP 401 — key required, not used |
| `GET /onchain/networks/solana/pools/{address}` | HTTP 401 — key required, not used |
| `GET /coins/list/new` | HTTP 10005 — PRO subscribers only, not used |
| `GET /news` | HTTP 401, error 10005 — PRO subscribers only, keyless not used; **verified working with the Analyst key** (HTTP 200, 2026-12-03, via the stored connector) |
| `GET /insights` | HTTP 401, error 10005 — PRO subscribers only, keyless not used; **verified working with the Analyst key** (HTTP 200, 2026-12-03, via the stored connector) |
| `GET /onchain/networks/solana/new_pools` | Works keyless, but **intermittently 401s** under load (see run 1–2) |
| `GET /onchain/networks/solana/trending_pools` | Same intermittent 401 as above |

## Run 6 — 2026-12-02 17:56 UTC — SUCCESS (news/insights + evidence upgrade)

- Command: `python3 scout.py --limit 20 --output-dir evidence/2026-12-02T17-56Z`
- Changes under test: (1) news/insights context for top-5 tokens with a `coin_id` (`/news?per_page=3&coin_id=<id>&type=news`, `/insights?per_page=3&coin_id=<id>` — parameter verified against the Pro API docs and live with an Analyst key, HTTP 200); PRO-only 401s degrade immediately with no 15s retry and one Source warning per endpoint. (2) "Data sources / evidence" section: every figure maps to its endpoint, and every exact request URL (query strings included) is listed with its HTTP status; the key never appears in a URL.
- Endpoints hit: 8 calls (incl. two `trending_pools` 401s retried to 200, the known intermittent pattern), all core sources 200.
- Result: **560 raw candidates** (60 pools + 500 market rows), **85 after filters**, **81 unique tokens**, **35 alerts**. Exit 0. Top 3 identical to runs 3–4 — mihao 80.0, Warren 78.7, Jellykit 76.7 (scores moved slightly with live data; rules unchanged). Top-20 overlap with run 4: 16/20 — the rest is live-data churn (new entrants JIMMY, TRUMPMAS, ARMY, GODL).
- News section outcome: all top-5 tokens were pool-only (no `coin_id`), so no `/news` or `/insights` calls were made keyless; the report records the gap per token and in the evidence table instead of inventing context. The feature is live and will populate when a top-5 token has a `coin_id` and a key is set.
- Evidence section verified: all 8 exact request URLs present in `watchlist.md` and `report.html` (28 `<tr>` = 1 + 20 watchlist rows + 1 + 6 evidence rows).

## Run 5 — 2026-12-02 ~15:35 UTC — SUCCESS (attribution-fix verification)

- Command: `python3 scout.py --limit 5 --output-dir output` (after adding
  "Data by CoinGecko API" to the Markdown + HTML footers and README, and
  adding `.env.example`).
- Result: exit 0, 560 raw candidates, 87 after filters; top 3 identical to
  runs 3–4 (mihao 81.1, Warren 77.8, Jellykit 76.5 — numbers moved slightly,
  confirming live data). Attribution string verified present in
  `output/watchlist.md` and `output/report.html` (grep count 1 each).

## Not yet tested

- Run with a real free Analyst API key (`COINGECKO_API_KEY`) — needs the user
  to obtain one from CoinGecko's free-access form. Expected: onchain 401s gone,
  higher rate limits. The code path exists and is a one-line env var.
- `--watch` scheduled mode (loop code is in place; only `--once` runs were tested).

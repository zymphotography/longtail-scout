# DEMO_NOTES — 3-minute demo video script

Total: ~3 minutes. Record terminal + browser. No key, no account, no setup
beyond the one `pip install` line.

## 0:00–0:20 — The problem (terminal, show README)

> "Long-tail Solana tokens move fast and most of them are noise. LongTail
> Scout is an autonomous agent that watches live CoinGecko data, scores every
> low-cap Solana token on transparent rules, and hands you a ranked watchlist
> with the reason for each rank."

Show: `cat README.md | head -20` (or just the repo on screen).

## 0:20–1:20 — One command, live data (terminal)

Run, live, no edits:

```bash
pip install -r requirements.txt
python scout.py
```

What the viewer sees:

- `No API key — using keyless CoinGecko demo endpoints.`
- Four live fetches scrolling past: `/coins/markets` (500 Solana-ecosystem
  rows), `/onchain/.../new_pools` (40 pools), `/trending_pools` (20 pools),
  `/search/trending` (15 coins).
- `560 raw candidates … 83 after filters` and the top 5 printed with scores
  and one-line reasons, e.g. `mihao — score 81.1 — solid 24h volume $909,956;
  deep liquidity $288,652`.
- `Alerts (32): VOLUME_SPIKE:mihao; NEW_POOL_LIQUID:Warren; …`
- Three files written: `watchlist.md`, `watchlist.json`, `report.html`.

Runtime is ~35–45s. If an onchain call 401s on camera (it happens
intermittently without a key), say so out loud — the scout retries after 15s
and keeps going; that is the rate-limit handling working, not a crash.

## 1:20–2:20 — The HTML report (browser)

```bash
open output/report.html        # macOS
xdg-open output/report.html    # Linux
```

What the viewer sees:

- The **Alerts** box at the top: new liquid pools (Warren, Jellykit, CatBoy —
  all under 24h old), volume spikes, sharp moves (+1830%, +2353%).
- The ranked table: score bars with the L/V/M/S/A breakdown (Liquidity /
  Volume / Momentum / Size / Activity), price, 24h volume, liquidity,
  market cap, 24h %, risk flags (`EXTREME_MOVE`, `NEW_POOL_24H`), and the
  one-line reason per token.
- Click a token name: it opens its live GeckoTerminal Solana pool page (or
  CoinGecko coin page) — proof the data is real and verifiable.
- Scroll to the bottom: the **News & insights (top 5)** section (context for
  top-5 tokens with a CoinGecko coin id; keyless runs record honestly when it
  is unavailable) and the **Data sources / evidence** section (every figure
  mapped to the exact API request behind it).

## 2:20–2:50 — Why the scores are honest (terminal, show the JSON)

```bash
python -c "import json; d=json.load(open('output/watchlist.json')); print(d['watchlist'][1])"
```

Show Warren's full record: score 77.8 with breakdown, `risk_flags:
[EXTREME_MOVE, NEW_POOL_24H]`, pool address, pool age. Point out the
design choice: a +1830% day scores only 5/20 on momentum — the agent treats
a vertical pump as risk, not quality.

## 2:50–3:00 — Close

> "One file, one command, no key, no fake data. `python scout.py` — and if
> the API is down, it fails loudly instead of inventing tokens."

Optional extra shot (if time): `python scout.py --watch 3600` to show the
scheduled/monitoring mode, then Ctrl-C.

## If something goes wrong live

- **HTTP 401 on an onchain endpoint:** wait — the scout retries after 15s.
  If it persists, the run continues on the other sources and the report says
  so under "Source warnings". A free CoinGecko Analyst key
  (`export COINGECKO_API_KEY=...`) removes this entirely.
- **HTTP 429:** the scout backs off automatically; just let it finish.
- **No network / API down:** the run exits non-zero with a clear error and
  writes nothing. Say that on camera — it's a feature, not a bug.

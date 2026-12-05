# Demo video script — LongTail Scout (≤ 3:00)

**Format:** screen recording + voice-over only. **No face on camera.**
**Target length:** ~2:50 (leaves 10s of slack). Voice-over ≈ 300 words at ~150 wpm ≈ 2:00 of talking; the rest is pauses, clicks, and letting the live run scroll.
**Record in:** terminal (scout run) + browser (report.html). Record at 1080p if possible.
**Before recording:** `cd ~/workspace/long-tail` (or the cloned repo dir), terminal font large enough to read on video, browser open on a blank tab.

---

## 0:00–0:20 — The problem (screen: README.md open in terminal/editor)

> "Every day, hundreds of new tokens launch on Solana. Most of them are noise — thin liquidity, no volume, gone in a week. LongTail Scout is an autonomous agent that watches live CoinGecko data, scores every low-cap Solana token on transparent rules, and hands you a ranked watchlist with the reason for each rank."

## 0:20–1:15 — One command, live data (screen: terminal)

Type and run, live, no edits:

```bash
pip install -r requirements.txt
python scout.py
```

Say while it runs (the run takes ~35–45 seconds, so don't rush):

> "One file, one command, no API key. It pulls four live CoinGecko feeds: the lowest market-cap Solana tokens, the newest Solana DEX pools, the trending pools, and trending coins. No account, no fake data — if the API is down, it fails loudly instead of inventing tokens."

When the top 5 prints, read the first two lines:

> "Five hundred sixty candidates in, eighty-seven pass the filters. Top of the list: mihao, score 81 — solid volume, deep liquidity. Second: Warren, score 78 — heavy volume, but up eighteen hundred percent in a day, flagged extreme move, pool only sixteen hours old."

## 1:15–2:15 — The HTML report (screen: browser, open `output/report.html`)

> "This is the report it writes. Alerts first: new liquid pools — Warren, Jellykit, CatBoy, all less than a day old — plus volume spikes and sharp moves. Then the ranked table: every token with its score broken into liquidity, volume, momentum, size and activity, and a risk flag where it matters. Click any token and it opens its live pool page, so you can verify every number yourself. Data by CoinGecko API."

*Let the screen breathe here: scroll slowly, click two token names to show the live pool pages. Then scroll to the new "Data sources / evidence" section at the bottom — every number in the report links to the exact API call behind it.*

## 2:15–2:45 — Why the scores are honest (screen: terminal, show the JSON record)

```bash
python -c "import json; d=json.load(open('output/watchlist.json')); print(d['watchlist'][1])"
```

> "And the scores are honest. Warren is up eighteen hundred percent in a day — and the agent still flags it extreme move, new pool, and scores momentum only five out of twenty. A vertical pump is treated as risk, not quality. That's the whole point: the agent doesn't chase green candles, it ranks what's actually worth watching."

## 2:45–3:00 — Close (screen: terminal showing the repo / README)

> "One file, one command, live data. LongTail Scout — built for the Long Tail hackathon, AI agents track. The code and the full report are in the repo linked below."

---

## Recording checklist

- [ ] Terminal font large; run `python scout.py` fresh (don't reuse a stale recording — live data proves it's real).
- [ ] Browser: `output/report.html`, scroll slowly, click 2 token links.
- [ ] Voice-over only; no face, no webcam.
- [ ] Total ≤ 3:00 — if over, cut the 1:15–2:15 scroll, not the live run.
- [ ] Say "Data by CoinGecko API" out loud at least once (it's also written in the report footer).

## If something goes wrong live

- **HTTP 401 on an onchain endpoint:** say so out loud — the scout retries after 15s and keeps going; that is the rate-limit handling working, not a crash.
- **HTTP 429:** the scout backs off automatically; just let it finish.
- **No network / API down:** the run exits non-zero with a clear error and writes nothing. Say that on camera — it's a feature, not a bug. (Re-record the run later; don't fake it.)

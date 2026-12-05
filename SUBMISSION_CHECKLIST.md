# Submission checklist — LongTail Scout → Superteam Earn, "Long Tail" hackathon

**Track:** AI agents — agents that research, monitor, decide and act on live CoinGecko data.
**Deadline:** Dec 15, 2026, 23:59 UTC (= Dec 16, 07:59 CST). Results Dec 22, 12:00 UTC.
**Listing:** https://superteam.fun/earn/hackathon/long-tail
**Builder Kit:** https://gcko.io/ao8aje5

## Form fields (draft text — copy into the Superteam Earn form)

| Field | Draft | Status |
|---|---|---|
| Project name | LongTail Scout | ✅ ready |
| Track | AI agents | ✅ ready |
| Public GitHub repository | https://github.com/zymphotography/longtail-scout (suggested name) | ⏳ TO DO — repo not created yet; push `~/workspace/long-tail/` to a **public** repo |
| Demo video (≤ 3 min) | Script ready: `DEMO_SCRIPT.md` (~2:50, screen + voice-over, no face) | ⏳ TO DO — record + upload |
| Role of the CoinGecko API | "LongTail Scout runs entirely on live CoinGecko API data: `/coins/markets` (Solana-ecosystem, lowest market cap first), `/onchain/networks/solana/new_pools` and `/trending_pools` (newest/hottest Solana DEX pools), and `/search/trending`. Every score, flag and alert is computed from these live responses — no static lists, no mock data. For the top-5 tokens that have a CoinGecko coin id, `/news` and `/insights` (PRO-only) add news/insight context; the report's 'Data sources / evidence' section maps every figure to the exact API request behind it. Data by CoinGecko API." | ✅ ready |
| How the project uses Solana | "Every candidate is a Solana-ecosystem token: either listed in CoinGecko's solana-ecosystem category or traded in a Solana DEX pool (base token vs SOL/USDC). Pool entries carry Solana pool addresses and link to their live GeckoTerminal Solana pool pages. The long-tail ceiling (max $10M market cap / FDV) keeps the focus on low-cap Solana tokens." | ✅ ready |
| Team members' X names | @zzzphotozzz | ✅ ready |

## Pre-submit checks

- [ ] Repo is **public** on GitHub; README renders; `pip install -r requirements.txt && python scout.py` works from a fresh clone.
- [ ] **No API key committed.** `.env` is gitignored; only `.env.example` (empty placeholder) is in the repo. A leaked key disqualifies the entry.
- [ ] "Data by CoinGecko API" attribution appears in README, `watchlist.md`, and `report.html` footer. ✅ (fixed + verified 2026-12-02, see `evidence/TEST_LOG.md`)
- [ ] Demo video ≤ 3:00, shows the live run + the HTML report, voice-over only, no face.
- [ ] Video link + repo link pasted in the form; track = AI agents.
- [ ] Optional but recommended: obtain the free CoinGecko Analyst key and re-run once with `COINGECKO_API_KEY` set, so the submitted evidence run used the key. **Status 2026-12-03: key obtained, stored in the secure vault, and the keyed path verified — but NOT ticked, honestly.** The keyed mode was fixed 2026-12-03 (keyed runs now use `pro-api.coingecko.com` with the `x-cg-pro-api-key` header; keyless stays on `api.coingecko.com` with no key header), and all four core endpoints were verified HTTP 200 on the Pro host through the stored credential (`/coins/markets` with the scout's parameters, `/onchain/networks/solana/new_pools`, `/onchain/networks/solana/trending_pools`, `/search/trending`). A full keyed `scout.py` run was **not** executed, because the key cannot leave the vault — do not claim one happened. The latest full run (2026-12-02 17:59 UTC) is keyless, exit 0, top 3 identical in order (mihao 80.0, Warren 78.7, Jellykit 76.8).

## Blockers / items needing the user (or parent agent)

1. **CoinGecko Analyst free access — DONE 2026-12-03.** Form submitted, key received in the 163 mailbox and stored in the secure vault (connector `custom.coingecko`); verified working on the Pro host. Free until Dec 31, 2026. See the keyed-mode note in "Evidence of a working product" for what was and was not run with the key.
2. **GitHub repo creation + push** — not done by the build agent. Create a public repo (suggested: `longtail-scout` under zymphotography) and push `~/workspace/long-tail/`.
3. **Demo video recording** — script is ready; needs a human to record screen + voice-over (no face).
4. **Superteam Earn submission** — parent agent handles with the user (login + form). **Do not submit from this build.**
5. **Unverified — needs a live-browser read of the listing FAQ before submitting:** China eligibility, age minimum, team-size/solo rules, prior-work rules, multi-track/multi-project rules, judging criteria, and the per-place prize split (1st–5th USDC + which API plan each place gets). Text fetch could not read the JS-rendered FAQ/prize table.

## Evidence of a working product

- `evidence/TEST_LOG.md` — 4 live runs, 2026-12-02 15:23–15:26 UTC (1 fail-loud, 3 success).
- Final evidence run: 6 API calls, all HTTP 200, 560 raw candidates → 83 after filters → 79 unique tokens → top-20 watchlist, 32 alerts. Top 3 stable across runs: mihao 81.1, Warren 77.8, Jellykit 76.6.
- Verification re-run after the attribution fix (2026-12-02 ~15:35 UTC, `--limit 5`): exit 0, same top 3, attribution present in `output/watchlist.md` and `output/report.html`.
- Post-upgrade re-run, 2026-12-02 17:56 UTC (`evidence/2026-12-02T17-56Z/`): news/insights + evidence sections added. Exit 0, 560 raw candidates → 85 after filters → 81 unique tokens → top-20, 35 alerts; top 3 identical to runs 3–4 (mihao 80.0, Warren 78.7, Jellykit 76.7). Top-5 were all pool-only tokens (no coin id), so the news section honestly records the gap instead of inventing context; `/news` and `/insights` were not called keyless (PRO-only). Evidence section lists all 8 exact request URLs with statuses.
- Post-fix re-run, 2026-12-02 17:59 UTC (`evidence/2026-12-02T17-59Z/`): keyless, exit 0, 6 API calls all HTTP 200, 560 raw candidates → 89 after filters → 84 unique tokens → top-20, 37 alerts; top 3 identical in order to the 17:56 run (mihao 80.0, Warren 78.7, Jellykit 76.8); no source warnings.
- **Keyed mode — fixed and endpoint-verified, full keyed run not executed.** The open question from the last round is resolved: `scout.py` used to send the key as `x-cg-demo-api-key` to `api.coingecko.com`, but the Analyst key is a Pro key (Pro host `pro-api.coingecko.com`, header `x-cg-pro-api-key`). Fixed 2026-12-03: keyless mode stays on `api.coingecko.com` with no key header; keyed mode (key from the `COINGECKO_API_KEY` env var only) uses the Pro host and header. All four core endpoints verified HTTP 200 on the Pro host with the stored credential via the `custom.coingecko` connector (`/coins/markets` with the scout's parameters — 250 rows; `/onchain/networks/solana/new_pools` — 20 pools; `/onchain/networks/solana/trending_pools` — 20 pools; `/search/trending` — 15 coins), and `/news` and `/insights` were verified working with the Analyst key the same way (HTTP 200, 2026-12-03). A full keyed `scout.py` run was **not** executed, because the key cannot leave the secure vault — do not claim one happened. The keyless re-run after the fix (2026-12-02 17:59 UTC, `evidence/2026-12-02T17-59Z/`) completed with exit 0 and the top 3 in the same order as the previous run.

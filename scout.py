#!/usr/bin/env python3
"""
LongTail Scout — autonomous long-tail Solana token scout (Superteam x CoinGecko "Long Tail" hackathon, AI agents track).

What it does
------------
1. Pulls LIVE data from the CoinGecko API — keyless from the public
   endpoints (api.coingecko.com), or, when COINGECKO_API_KEY is set, from
   the Pro API (pro-api.coingecko.com) with the x-cg-pro-api-key header.
   No API key is required for the core:
     * /coins/markets  (category=solana-ecosystem, ascending market cap)
     * /onchain/networks/solana/new_pools      (newest Solana DEX pools)
     * /onchain/networks/solana/trending_pools (hottest Solana DEX pools)
     * /search/trending                        (trending coins, alert context)
     * /news and /insights (PRO-only)          (news/insight context for the
       top-5 tokens that have a CoinGecko coin_id; keyless runs skip these
       gracefully — see "Source warnings")
2. Scores every candidate 0-100 with transparent, explainable rules
   (liquidity depth, 24h volume, price momentum, market-cap/FDV band,
   on-chain activity) and attaches machine-readable risk flags.
3. Emits alerts (new liquid pool, volume spike, sharp price move) and a
   ranked watchlist as Markdown + JSON + a self-contained HTML report.
4. Records the exact API request URL behind every figure in a "Data
   sources / evidence" section of the report, so each number traces to the
   call that produced it.

Solana angle: every candidate is a Solana-ecosystem token (CoinGecko
`solana-ecosystem` category) or a token traded in a Solana DEX pool
(base token vs SOL/USDC on Solana). Pool addresses are Solana addresses.

No key, no fake data: if the CoinGecko API is unreachable the run fails
loudly (non-zero exit, clear error) instead of inventing tokens. One
exception: the keyless onchain endpoints intermittently answer 401 under
load (verified 2026-12-02) — those degrade gracefully to the sources that
work, and the gap is recorded in the report. An optional free CoinGecko
API key (Analyst plan) can be supplied via the COINGECKO_API_KEY env var;
it raises rate limits and unlocks a few extra endpoints,
but the core works without it.

Usage:
    python scout.py                     # one run, writes ./output/
    python scout.py --limit 30 --min-liquidity 5000
    python scout.py --watch 3600        # re-run every hour
    python scout.py --output-dir evidence/2026-12-02T15-30Z

Python 3.9+. Only dependency: requests  (pip install -r requirements.txt).
"""

import argparse
import html
import json
import math
import os
import sys
import time
from urllib.parse import urlencode
from datetime import datetime, timezone

try:
    import requests
except ImportError:  # pragma: no cover
    print("ERROR: the 'requests' library is required. Run: pip install -r requirements.txt",
          file=sys.stderr)
    sys.exit(2)

BASE_URL = "https://api.coingecko.com/api/v3"
PRO_BASE_URL = "https://pro-api.coingecko.com/api/v3"
NETWORK = "solana"

# --- tunables (also exposed as CLI flags) -----------------------------------
DEFAULT_LIMIT = 20
DEFAULT_MIN_LIQUIDITY_USD = 1_000.0   # pool reserve_in_usd
DEFAULT_MIN_VOLUME_USD = 100.0        # 24h volume
DEFAULT_MAX_MARKET_CAP_USD = 10_000_000.0  # long-tail ceiling (FDV/mcap)
REQUEST_DELAY_S = 2.0                 # politeness delay between API calls
MAX_RETRIES = 3
# CoinGecko's keyless onchain endpoints intermittently answer 401 under load
# (verified 2026-12-02: same call 401s, then returns 200 seconds later).
# A 401 there is therefore retried once after a pause, and if it persists the
# run degrades gracefully to the sources that DO work instead of dying —
# the output still comes only from live data, and the gap is recorded.
ONCHAIN_401_RETRY_DELAY_S = 15.0


# --------------------------------------------------------------------------
# CoinGecko client (keyless demo endpoints + optional API key, backoff)
# --------------------------------------------------------------------------
class CoinGeckoClient:
    """Minimal client for the CoinGecko public API with rate-limit handling."""

    def __init__(self, api_key=None):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "LongTail-Scout/1.0 (Superteam x CoinGecko Long Tail hackathon)",
            "Accept": "application/json",
        })
        # Two modes, and they must not be mixed up:
        #   keyless -> public demo endpoints (api.coingecko.com), no key header
        #   keyed   -> Pro API (pro-api.coingecko.com), x-cg-pro-api-key header
        # The Analyst key is a Pro key: sending it as x-cg-demo-api-key to
        # api.coingecko.com is rejected (fixed 2026-12-03). The key value is
        # held only in the session header; it is never printed or stored.
        self.keyed = bool(api_key)
        self.base_url = PRO_BASE_URL if self.keyed else BASE_URL
        if self.keyed:
            self.session.headers["x-cg-pro-api-key"] = api_key
        self.calls = []     # (endpoint, status, seconds) audit trail for TEST_LOG
        self.warnings = []  # sources that were unavailable this run

    def get(self, path, params=None, allow_degraded=False, plan_gated=False):
        """GET with retries on 429/5xx, honouring Retry-After. Raises on failure.

        With allow_degraded=True (onchain endpoints only), a persistent
        401/403 returns None instead of raising: the caller records a source
        warning and continues with the sources that work. The run still fails
        loudly if *every* source is unavailable.

        With plan_gated=True (documented PRO-only endpoints such as /news
        and /insights), a 401/403 returns None immediately: the plan gate
        cannot be retried away, so the 15s retry is skipped and the caller
        records the gap once.
        """
        url = f"{self.base_url}{path}"
        full_url = url + ("?" + urlencode(params, doseq=True) if params else "")
        last_exc = None
        for attempt in range(1, MAX_RETRIES + 1):
            t0 = time.time()
            try:
                resp = self.session.get(url, params=params, timeout=25)
            except requests.RequestException as exc:  # network down, DNS, timeout
                last_exc = exc
                wait = 2 ** attempt
                print(f"  ! network error ({exc}), retry {attempt}/{MAX_RETRIES} in {wait}s",
                      file=sys.stderr)
                time.sleep(wait)
                continue
            elapsed = time.time() - t0
            self.calls.append((path, full_url, resp.status_code, round(elapsed, 2)))
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (429, 500, 502, 503, 504):
                retry_after = resp.headers.get("Retry-After")
                wait = float(retry_after) if retry_after else 2 ** attempt * 5
                print(f"  ! HTTP {resp.status_code} on {path} "
                      f"(rate limit/server), retry {attempt}/{MAX_RETRIES} in {wait:.0f}s",
                      file=sys.stderr)
                time.sleep(wait)
                continue
            if resp.status_code in (401, 403) and plan_gated:
                # Documented PRO-only endpoint: the keyless 401 is a plan
                # gate (error 10005), not load — no retry can fix it.
                print(f"  ! {path} is PRO-only (HTTP {resp.status_code} without a key) — "
                      f"skipping this source (recorded in the report).",
                      file=sys.stderr)
                return None
            if resp.status_code in (401, 403) and allow_degraded:
                # Keyless onchain endpoints intermittently 401 under load;
                # one slow retry, then degrade instead of dying.
                if attempt < MAX_RETRIES:
                    print(f"  ! HTTP {resp.status_code} on {path} (keyless onchain "
                          f"endpoint), retrying once after "
                          f"{ONCHAIN_401_RETRY_DELAY_S:.0f}s...", file=sys.stderr)
                    time.sleep(ONCHAIN_401_RETRY_DELAY_S)
                    continue
                print(f"  ! {path} still HTTP {resp.status_code} without a key — "
                      f"continuing without this source (recorded in the report).",
                      file=sys.stderr)
                return None
            # 401/403/404 etc: endpoint not available on this plan — fail loudly
            # with the API's own message so the user knows exactly why.
            try:
                detail = resp.json().get("status", {}).get("error_message", resp.text[:200])
            except Exception:
                detail = resp.text[:200]
            raise RuntimeError(f"CoinGecko {path} returned HTTP {resp.status_code}: {detail}")
        raise RuntimeError(f"CoinGecko {path} unreachable after {MAX_RETRIES} retries: {last_exc}")

    # -- data sources -------------------------------------------------------
    def solana_markets(self, pages=2, per_page=250):
        """Lowest market-cap Solana-ecosystem coins (long tail first)."""
        out = []
        for page in range(1, pages + 1):
            data = self.get("/coins/markets", {
                "vs_currency": "usd",
                "category": "solana-ecosystem",
                "order": "market_cap_asc",
                "per_page": per_page,
                "page": page,
                "price_change_percentage": "24h",
            })
            if not data:
                break
            out.extend(data)
            time.sleep(REQUEST_DELAY_S)
        return out

    def new_pools(self, pages=2):
        """Newest DEX pools on Solana (GeckoTerminal onchain data)."""
        out = []
        for page in range(1, pages + 1):
            data = self.get(f"/onchain/networks/{NETWORK}/new_pools",
                            {"page": page}, allow_degraded=True)
            if data is None:  # keyless onchain access refused this run
                self.warnings.append(
                    "new_pools unavailable without an API key this run "
                    "(HTTP 401 persisted); new-pool alerts disabled. "
                    "Set COINGECKO_API_KEY to restore it.")
                return out
            pools = data.get("data", [])
            if not pools:
                break
            out.extend(pools)
            time.sleep(REQUEST_DELAY_S)
        return out

    def trending_pools(self, pages=1):
        """Hottest DEX pools on Solana right now."""
        out = []
        for page in range(1, pages + 1):
            data = self.get(f"/onchain/networks/{NETWORK}/trending_pools",
                            {"page": page}, allow_degraded=True)
            if data is None:
                self.warnings.append(
                    "trending_pools unavailable without an API key this run "
                    "(HTTP 401 persisted). Set COINGECKO_API_KEY to restore it.")
                return out
            pools = data.get("data", [])
            if not pools:
                break
            out.extend(pools)
            time.sleep(REQUEST_DELAY_S)
        return out

    def trending_coins(self):
        """Trending coins (used only for the TRENDING alert flag)."""
        data = self.get("/search/trending")
        return [c["item"] for c in data.get("coins", [])]

    def news_for_coin(self, coin_id, per_page=3):
        """Latest news for one coin (PRO-only: None keyless, no retry).

        Verified 2026-12-03 against the CoinGecko Pro API docs (/news takes
        a `coin_id` query param) and live with an Analyst key (HTTP 200).
        Keyless it answers HTTP 401 (error 10005) and degrades to None.
        """
        data = self.get("/news",
                        {"per_page": per_page, "coin_id": coin_id, "type": "news"},
                        plan_gated=True)
        if data is None:
            return None
        return [{"title": n.get("title"), "url": n.get("url"),
                 "source": n.get("source_name"), "posted_at": n.get("posted_at")}
                for n in data if n.get("title")]

    def insights_for_coin(self, coin_id, per_page=3):
        """Latest insights for one coin (PRO-only: None keyless, no retry).

        Verified 2026-12-03 the same way as news_for_coin: docs list a
        `coin_id` param, and an Analyst key returns HTTP 200 with items
        carrying title, description and posted_at (no URL field).
        """
        data = self.get("/insights",
                        {"per_page": per_page, "coin_id": coin_id},
                        plan_gated=True)
        if data is None:
            return None
        return [{"title": i.get("title"), "description": i.get("description"),
                 "posted_at": i.get("posted_at")}
                for i in data if i.get("title")]


# --------------------------------------------------------------------------
# Scoring — transparent, explainable, 0-100
# --------------------------------------------------------------------------
def _log_score(value, divisor_log, cap=25.0):
    """Log-scale 0..cap score: value $1 -> ~0, $10^divisor_log -> cap."""
    if not value or value <= 0:
        return 0.0
    return cap * min(1.0, math.log10(value + 1) / divisor_log)


def score_candidate(c):
    """Score one candidate dict. Returns (score, breakdown dict)."""
    vol24 = c.get("volume_24h_usd") or 0.0
    liq = c.get("liquidity_usd") or 0.0
    chg24 = c.get("price_change_24h_pct")
    mcap = c.get("market_cap_usd") or c.get("fdv_usd")
    fdv = c.get("fdv_usd")

    # 1. Liquidity depth (0-25): pool reserve. When no reserve is reported
    #    (markets endpoint has no liquidity field) 24h volume is used as a
    #    proxy but capped at 12, so volume cannot count twice.
    liq = c.get("liquidity_usd")
    if liq:
        liquidity = _log_score(liq, 6.7, 25.0)
    else:
        liquidity = min(12.0, _log_score(vol24, 6.7, 25.0))

    # 2. 24h volume (0-25): real trading interest.
    volume = _log_score(vol24, 7.0, 25.0)

    # 3. Momentum (0-20): healthy rise scores; dumps score low; a >300%
    #    one-day move is treated as pump risk, not quality.
    if chg24 is None:
        momentum = 10.0
    elif chg24 > 300:
        momentum = 5.0
    elif chg24 >= 0:
        momentum = 20.0 * min(chg24, 150.0) / 150.0
    else:
        momentum = 10.0 * max(0.0, 1.0 + chg24 / 100.0)

    # 4. Size band (0-15): long-tail sweet spot $100k-$10M FDV/mcap.
    if mcap is None:
        size = 7.0
    elif 100_000 <= mcap <= 10_000_000:
        size = 15.0
    elif 10_000 <= mcap < 100_000 or 10_000_000 < mcap <= 50_000_000:
        size = 10.0
    else:
        size = 5.0

    # 5. Activity (0-15): unique traders (pools) or volume/mcap ratio (markets).
    traders = c.get("unique_traders_24h")
    if traders is not None:
        activity = 15.0 if traders >= 100 else 10.0 if traders >= 20 else 5.0 if traders >= 5 else 2.0
    elif mcap and vol24:
        ratio = vol24 / mcap
        activity = 15.0 if ratio >= 0.5 else 10.0 if ratio >= 0.1 else 5.0 if ratio >= 0.02 else 2.0
    else:
        activity = 5.0

    total = round(liquidity + volume + momentum + size + activity, 1)
    breakdown = {
        "liquidity": round(liquidity, 1),
        "volume": round(volume, 1),
        "momentum": round(momentum, 1),
        "size_band": round(size, 1),
        "activity": round(activity, 1),
    }
    return total, breakdown


def risk_flags(c, now):
    """Human-readable risk flags. A flag is a warning, not an exclusion."""
    flags = []
    liq = c.get("liquidity_usd") or 0.0
    vol24 = c.get("volume_24h_usd") or 0.0
    chg24 = c.get("price_change_24h_pct")
    mcap = c.get("market_cap_usd")
    fdv = c.get("fdv_usd")

    if liq and liq < 5_000:
        flags.append("LOW_LIQUIDITY")
    if vol24 < 100:
        flags.append("NO_VOLUME")
    if chg24 is not None and abs(chg24) > 300:
        flags.append("EXTREME_MOVE")
    if chg24 is not None and chg24 <= -50:
        flags.append("STEEP_DROP")
    if mcap is None and fdv is None:
        flags.append("UNKNOWN_SIZE")  # ceiling filter could not be applied
    if c.get("pool_created_at"):
        age_h = (now - c["pool_created_at"]).total_seconds() / 3600
        if age_h < 1:
            flags.append("BRAND_NEW_POOL")
        elif age_h < 24:
            flags.append("NEW_POOL_24H")
    if mcap and fdv and fdv > 10 * mcap:
        flags.append("HIGH_FDV_VS_MCAP")
    if c.get("unique_traders_24h") == 0:
        flags.append("NO_TRADERS_24H")
    return flags


def one_line_reason(c):
    """Explain the rank in one line: the strongest signal + the top risk."""
    parts = []
    vol24 = c.get("volume_24h_usd") or 0.0
    liq = c.get("liquidity_usd") or 0.0
    chg24 = c.get("price_change_24h_pct")
    if vol24 >= 1_000_000:
        parts.append(f"heavy 24h volume ${vol24:,.0f}")
    elif vol24 >= 10_000:
        parts.append(f"solid 24h volume ${vol24:,.0f}")
    elif vol24:
        parts.append(f"thin 24h volume ${vol24:,.0f}")
    if liq >= 100_000:
        parts.append(f"deep liquidity ${liq:,.0f}")
    elif liq:
        parts.append(f"liquidity ${liq:,.0f}")
    if chg24 is not None:
        parts.append(f"{chg24:+.1f}% / 24h")
    if c.get("pool_created_at"):
        age_h = (datetime.now(timezone.utc) - c["pool_created_at"]).total_seconds() / 3600
        parts.append(f"pool {age_h:.1f}h old" if age_h < 48 else f"pool {age_h / 24:.1f}d old")
    if c.get("risk_flags"):
        parts.append("risk: " + ", ".join(c["risk_flags"]))
    return "; ".join(parts) if parts else "insufficient live data"


# --------------------------------------------------------------------------
# Normalise the two CoinGecko shapes into one candidate shape
# --------------------------------------------------------------------------
def _f(x):
    try:
        return float(x) if x is not None else None
    except (TypeError, ValueError):
        return None


def pool_to_candidate(pool):
    a = pool.get("attributes", {})
    name = a.get("name", "?")                      # "TOKEN / SOL"
    base = name.split(" / ")[0].strip()
    created = a.get("pool_created_at")
    try:
        created_dt = datetime.fromisoformat(created.replace("Z", "+00:00")) if created else None
    except ValueError:
        created_dt = None
    tx = (a.get("transactions") or {}).get("h24") or {}
    return {
        "name": base,
        "pair": name,
        "source": "onchain_pool",
        "pool_address": a.get("address"),
        "pool_url": f"https://www.geckoterminal.com/solana/pools/{a.get('address')}",
        "price_usd": _f(a.get("base_token_price_usd")),
        "liquidity_usd": _f(a.get("reserve_in_usd")),
        "volume_24h_usd": _f((a.get("volume_usd") or {}).get("h24")),
        "price_change_24h_pct": _f((a.get("price_change_percentage") or {}).get("h24")),
        "market_cap_usd": _f(a.get("market_cap_usd")),
        "fdv_usd": _f(a.get("fdv_usd")),
        "unique_traders_24h": tx.get("unique_traders"),
        "txns_24h": (tx.get("buys") or 0) + (tx.get("sells") or 0),
        "pool_created_at": created_dt,
    }


def market_to_candidate(coin):
    return {
        "name": coin.get("name"),
        "symbol": (coin.get("symbol") or "").upper(),
        "source": "market",
        "coin_id": coin.get("id"),
        "coin_url": f"https://www.coingecko.com/en/coins/{coin.get('id')}",
        "price_usd": _f(coin.get("current_price")),
        "liquidity_usd": None,                     # markets endpoint has no liquidity
        "volume_24h_usd": _f(coin.get("total_volume")),
        "price_change_24h_pct": _f(coin.get("price_change_percentage_24h")),
        "market_cap_usd": _f(coin.get("market_cap")) or None,
        "fdv_usd": _f(coin.get("fully_diluted_valuation")),
        "unique_traders_24h": None,
        "txns_24h": None,
        "pool_created_at": None,
    }


# --------------------------------------------------------------------------
# Alerts
# --------------------------------------------------------------------------
def build_alerts(cands, trending_symbols, min_liquidity, now):
    alerts = []
    for c in cands:
        vol24 = c.get("volume_24h_usd") or 0.0
        liq = c.get("liquidity_usd") or 0.0
        chg24 = c.get("price_change_24h_pct")
        age_h = None
        if c.get("pool_created_at"):
            age_h = (now - c["pool_created_at"]).total_seconds() / 3600
        if age_h is not None and age_h < 24 and (liq >= min_liquidity or vol24 >= 10_000):
            alerts.append({"type": "NEW_POOL_LIQUID", "token": c["name"],
                           "detail": f"pool {age_h:.1f}h old, liquidity ${liq:,.0f}, "
                                     f"24h vol ${vol24:,.0f}", "score": c["score"]})
        if vol24 >= 100_000 and liq and vol24 / liq >= 3:
            alerts.append({"type": "VOLUME_SPIKE", "token": c["name"],
                           "detail": f"24h vol ${vol24:,.0f} is {vol24 / liq:.1f}x liquidity "
                                     f"(${liq:,.0f})", "score": c["score"]})
        if chg24 is not None and abs(chg24) >= 100:
            alerts.append({"type": "SHARP_MOVE", "token": c["name"],
                           "detail": f"{chg24:+.1f}% in 24h at ${c.get('price_usd')}",
                           "score": c["score"]})
        sym = (c.get("symbol") or c["name"]).upper()
        if sym in trending_symbols:
            alerts.append({"type": "TRENDING", "token": c["name"],
                           "detail": "in CoinGecko trending top 15 right now",
                           "score": c["score"]})
    # de-dupe by (type, token), keep highest-score first
    seen, unique = set(), []
    for a in sorted(alerts, key=lambda x: -x["score"]):
        if (a["type"], a["token"]) not in seen:
            seen.add((a["type"], a["token"]))
            unique.append(a)
    return unique


# --------------------------------------------------------------------------
# News & insights context (top-5 tokens) + evidence mapping
# --------------------------------------------------------------------------
NEWS_PER_COIN = 3


def fetch_news_context(client, watchlist):
    """News + insights for the top-5 watchlist tokens that have a coin_id.

    /news and /insights are PRO-only endpoints (verified 2026-12-03: keyless
    they answer HTTP 401, error 10005; with an Analyst key they return 200).
    Keyless runs therefore skip them gracefully — one Source warning per
    endpoint — and the report says so. Pool-only tokens have no CoinGecko
    coin_id, so there is nothing to filter by; they are noted, not failed.

    Returns (items, notes, warnings): items is one entry per top-5 token
    with a coin_id (news/insights are lists, or None when the endpoint was
    unavailable); notes are per-token explanations shown in the News
    section; warnings are endpoint-level gaps for the Source warnings
    section.
    """
    items, notes, warnings = [], [], []
    news_dead = insights_dead = False
    for c in watchlist[:5]:
        coin_id = c.get("coin_id")
        if not coin_id:
            notes.append(f"{c['name']}: no CoinGecko coin_id (pool-only token) — "
                         "news/insights cannot be filtered by coin.")
            continue
        entry = {"token": c["name"], "coin_id": coin_id, "news": None, "insights": None}
        if not news_dead:
            try:
                entry["news"] = client.news_for_coin(coin_id, NEWS_PER_COIN)
            except RuntimeError as exc:
                news_dead = True
                warnings.append(f"/news failed this run ({exc}) — news context disabled.")
            if entry["news"] is None and not news_dead:
                news_dead = True
                warnings.append("/news is a PRO-only endpoint (HTTP 401 without an API key) — "
                                "no news context this run. Set COINGECKO_API_KEY to enable it.")
            time.sleep(REQUEST_DELAY_S)
        if not insights_dead:
            try:
                entry["insights"] = client.insights_for_coin(coin_id, NEWS_PER_COIN)
            except RuntimeError as exc:
                insights_dead = True
                warnings.append(f"/insights failed this run ({exc}) — insights disabled.")
            if entry["insights"] is None and not insights_dead:
                insights_dead = True
                warnings.append("/insights is a PRO-only endpoint (HTTP 401 without an API key) — "
                                "no insights this run. Set COINGECKO_API_KEY to enable it.")
            time.sleep(REQUEST_DELAY_S)
        items.append(entry)
    return items, notes, warnings


FIGURE_SOURCES = [
    ("Price, 24h volume, market cap / FDV, 24h change (market rows)",
     "/coins/markets"),
    ("Price, liquidity (reserve), 24h volume, FDV, pool age, 24h traders (newest pools)",
     "/onchain/networks/solana/new_pools"),
    ("Price, liquidity (reserve), 24h volume, FDV, pool age, 24h traders (hottest pools)",
     "/onchain/networks/solana/trending_pools"),
    ("TRENDING alert — in CoinGecko trending top 15 right now",
     "/search/trending"),
    ("News context for top-5 tokens (title, source, link, posted time)",
     "/news"),
    ("Insights context for top-5 tokens (title, summary, posted time)",
     "/insights"),
]


def build_evidence(client):
    """Map every reported figure to the exact API request(s) behind it.

    Each entry lists the full request URLs actually called this run (query
    strings included; no keys — the key only ever travels in the request
    header, never in a URL). An endpoint that was not called gets an
    explicit note instead of a URL, so the report never implies a figure
    came from a call that did not happen.
    """
    by_path = {}
    for path, url, status, secs in client.calls:
        by_path.setdefault(path, []).append(
            {"url": url, "status": status, "seconds": secs})
    evidence = []
    for figure, path in FIGURE_SOURCES:
        calls = by_path.get(path, [])
        if calls:
            last_status = calls[-1]["status"]
            note = (f"{len(calls)} request(s), last HTTP {last_status}"
                    if last_status == 200 else
                    f"{len(calls)} request(s), last HTTP {last_status} — see Source warnings")
        elif path in ("/news", "/insights"):
            note = ("not requested this run: /news and /insights are PRO-only "
                    "(HTTP 401 without an API key), or no top-5 token had a "
                    "coin_id to filter by")
        else:
            note = "not requested this run — see Source warnings"
        evidence.append({"figure": figure, "endpoint": f"GET {path}",
                         "requests": calls, "note": note})
    return evidence


# --------------------------------------------------------------------------
# One full scout run
# --------------------------------------------------------------------------
def run_once(client, args):
    now = datetime.now(timezone.utc)
    print(f"[{now.isoformat()}] LongTail Scout — fetching live CoinGecko data...")

    print("  -> /coins/markets (solana-ecosystem, market_cap asc)")
    markets = client.solana_markets(pages=2)
    print(f"     {len(markets)} market rows")
    print("  -> /onchain/networks/solana/new_pools")
    new_pools = client.new_pools(pages=2)
    print(f"     {len(new_pools)} new pools")
    print("  -> /onchain/networks/solana/trending_pools")
    trend_pools = client.trending_pools(pages=1)
    print(f"     {len(trend_pools)} trending pools")
    print("  -> /search/trending")
    trending = client.trending_coins()
    trending_symbols = {(t.get("symbol") or "").upper() for t in trending}
    print(f"     {len(trending)} trending coins")
    if not markets and not new_pools and not trend_pools:
        # Every source failed: refuse to invent output.
        raise RuntimeError("all CoinGecko sources failed this run; no live data, no output")

    # Normalise + de-dupe pools by address (new vs trending overlap).
    cands, seen_pools = [], set()
    for pool in new_pools + trend_pools:
        addr = (pool.get("attributes") or {}).get("address")
        if addr in seen_pools:
            continue
        seen_pools.add(addr)
        cands.append(pool_to_candidate(pool))
    for coin in markets:
        cands.append(market_to_candidate(coin))
    print(f"  {len(cands)} raw candidates "
          f"({len(seen_pools)} pools + {len(markets)} market rows)")

    # Filters: long-tail ceiling + minimum activity, applied to EVERY source
    # (a $200M token in a hot pool is not long-tail). Size is the larger of
    # market cap / FDV when known; unknown size passes (flagged in scoring).
    kept = []
    for c in cands:
        mcap = c.get("market_cap_usd") or 0
        fdv = c.get("fdv_usd") or 0
        size = max(mcap, fdv) or None
        if size is not None and size > args.max_market_cap:
            continue
        if (c.get("volume_24h_usd") or 0) < args.min_volume:
            continue
        if c["source"] == "onchain_pool" and c.get("liquidity_usd"):
            if c["liquidity_usd"] < args.min_liquidity:
                continue
        kept.append(c)
    print(f"  {len(kept)} candidates after filters "
          f"(max mcap ${args.max_market_cap:,.0f}, min vol ${args.min_volume:,.0f}, "
          f"min pool liquidity ${args.min_liquidity:,.0f})")

    for c in kept:
        c["score"], c["breakdown"] = score_candidate(c)
        c["risk_flags"] = risk_flags(c, now)
        c["reason"] = one_line_reason(c)
    kept.sort(key=lambda x: (-x["score"], -(x.get("volume_24h_usd") or 0)))
    # One row per token: the same token can appear in several pools
    # (e.g. STONK in two pools); keep its best-scoring pool.
    deduped, seen_names = [], set()
    for c in kept:
        key = (c["name"] or "").strip().lower()
        if key in seen_names:
            continue
        seen_names.add(key)
        deduped.append(c)
    watchlist = deduped[: args.limit]
    alerts = build_alerts(kept, trending_symbols, args.min_liquidity, now)
    news_items, news_notes, news_warnings = fetch_news_context(client, watchlist)
    client.warnings.extend(news_warnings)
    evidence = build_evidence(client)

    return {
        "generated_at_utc": now.isoformat(),
        "data_source": ("CoinGecko Pro API (pro-api.coingecko.com), Analyst key"
                        if client.keyed else
                        "CoinGecko public API (api.coingecko.com), no key required"),
        "network": "solana",
        "params": {"limit": args.limit, "min_liquidity_usd": args.min_liquidity,
                   "min_volume_usd": args.min_volume,
                   "max_market_cap_usd": args.max_market_cap},
        "stats": {"raw_candidates": len(cands), "after_filters": len(kept),
                  "unique_tokens": len(deduped),
                  "pools_seen": len(seen_pools), "market_rows": len(markets),
                  "alerts": len(alerts)},
        "api_calls": [{"endpoint": p, "url": u, "status": s, "seconds": t}
                      for p, u, s, t in client.calls],
        "source_warnings": list(client.warnings),
        "news_context": {"top_tokens": 5, "items": news_items, "notes": news_notes},
        "evidence": evidence,
        "alerts": alerts,
        "watchlist": [serialise(c) for c in watchlist],
    }


def serialise(c):
    """JSON-safe copy of a candidate (datetimes -> ISO strings)."""
    out = dict(c)
    if out.get("pool_created_at"):
        out["pool_created_at"] = out["pool_created_at"].isoformat()
    return out


# --------------------------------------------------------------------------
# Outputs: Markdown + JSON + self-contained HTML
# --------------------------------------------------------------------------
def _fmt_usd(x):
    if x is None:
        return "—"
    if x >= 1_000_000:
        return f"${x / 1_000_000:.2f}M"
    if x >= 1_000:
        return f"${x / 1_000:.1f}k"
    return f"${x:,.0f}"


def _fmt_pct(x):
    return f"{x:+.1f}%" if x is not None else "—"


def write_markdown(result, path):
    lines = [
        "# LongTail Scout — Solana long-tail watchlist",
        "",
        f"Generated (UTC): **{result['generated_at_utc']}**  |  "
        f"Source: {result['data_source']}  |  Network: Solana",
        "",
        "Data by CoinGecko API.",
        "",
        f"Scored **{result['stats']['after_filters']}** candidates "
        f"({result['stats']['pools_seen']} onchain pools + "
        f"{result['stats']['market_rows']} market rows); "
        f"showing top {len(result['watchlist'])}.",
        "",
    ]
    if result.get("source_warnings"):
        lines.append("## Source warnings")
        lines.append("")
        for w in result["source_warnings"]:
            lines.append(f"- {w}")
        lines.append("")
    lines += [
        "## Alerts",
        "",
    ]
    if result["alerts"]:
        for a in result["alerts"]:
            lines.append(f"- **{a['type']}** — {a['token']}: {a['detail']}")
    else:
        lines.append("- No alerts this run.")
    lines += ["", "## Watchlist", "",
              "| # | Token | Score | Price | 24h vol | Liquidity | MCap / FDV | 24h % | Flags | Reason |",
              "|---|-------|------:|------:|--------:|----------:|-----------:|------:|-------|--------|"]
    for i, c in enumerate(result["watchlist"], 1):
        link = c.get("pool_url") or c.get("coin_url") or ""
        name = f"[{c['name']}]({link})" if link else c["name"]
        lines.append(
            f"| {i} | {name} | **{c['score']}** | "
            f"{_fmt_usd(c.get('price_usd'))} | {_fmt_usd(c.get('volume_24h_usd'))} | "
            f"{_fmt_usd(c.get('liquidity_usd'))} | "
            f"{_fmt_usd(c.get('market_cap_usd') or c.get('fdv_usd'))} | "
            f"{_fmt_pct(c.get('price_change_24h_pct'))} | "
            f"{', '.join(c.get('risk_flags') or ['—'])} | {c['reason']} |")
    lines += ["", "## News & insights (top 5)", ""]
    nc = result.get("news_context", {})
    if nc.get("items"):
        for item in nc["items"]:
            lines.append(f"### {item['token']}")
            lines.append("")
            if item.get("news") is None:
                lines.append("- News unavailable this run (PRO-only endpoint — see Source warnings).")
            elif not item["news"]:
                lines.append("- No recent news found for this coin.")
            else:
                for n in item["news"]:
                    posted = (n.get("posted_at") or "")[:10]
                    src = f" — {n['source']}" if n.get("source") else ""
                    link = f"[{n['title']}]({n['url']})" if n.get("url") else n["title"]
                    lines.append(f"- **News:** {link}{src} ({posted})")
            if item.get("insights") is None:
                lines.append("- Insights unavailable this run (PRO-only endpoint — see Source warnings).")
            elif not item["insights"]:
                lines.append("- No recent insights found for this coin.")
            else:
                for ins in item["insights"]:
                    posted = (ins.get("posted_at") or "")[:10]
                    desc = f" — {ins['description']}" if ins.get("description") else ""
                    lines.append(f"- **Insight:** {ins['title']}{desc} ({posted})")
            lines.append("")
    else:
        lines.append("No top-5 token had a CoinGecko coin_id this run, so news/insights "
                     "could not be filtered by coin (all top-5 tokens came from onchain "
                     "pools).")
        lines.append("")
    for note in nc.get("notes", []):
        lines.append(f"- {note}")
    if nc.get("notes"):
        lines.append("")
    lines += ["", "## Data sources / evidence", "",
              "Every number in this report comes from a live CoinGecko API response — "
              "no static lists, no mock data. Each figure maps to the exact request(s) "
              "that produced it (full URLs, query strings included; the API key, if "
              "any, travels only in the request header and never appears in a URL).",
              "",
              "| Figure | Source endpoint | Requests |",
              "|--------|---------------|----------|"]
    for e in result.get("evidence", []):
        lines.append(f"| {e['figure']} | `{e['endpoint']}` | {e['note']} |")
    lines += ["", "Exact requests this run:", ""]
    for e in result.get("evidence", []):
        for r in e["requests"]:
            lines.append(f"- `{r['url']}` — HTTP {r['status']}, {r['seconds']}s")
    lines += ["",
              "## How the score works (0-100, transparent)",
              "",
              "- **Liquidity 0-25** — log scale of pool reserve (or 24h volume as proxy).",
              "- **Volume 0-25** — log scale of 24h trading volume.",
              "- **Momentum 0-20** — 24h price change; >300% in a day scores 5 (pump risk).",
              "- **Size band 0-15** — full marks for $100k-$10M market cap / FDV.",
              "- **Activity 0-15** — unique 24h traders (pools) or volume/mcap ratio.",
              "",
              "Flags are warnings, not exclusions. Verify any token on-chain "
              "(GeckoTerminal link in the JSON) before acting — this is research, "
              "not financial advice.",
              ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def write_html(result, path):
    rows = []
    for i, c in enumerate(result["watchlist"], 1):
        link = c.get("pool_url") or c.get("coin_url") or "#"
        flags = ", ".join(c.get("risk_flags") or ["—"])
        rows.append(
            f"<tr><td>{i}</td>"
            f"<td><a href='{html.escape(link)}' target='_blank' rel='noopener'>"
            f"{html.escape(str(c['name']))}</a><br><small>{c['source']}</small></td>"
            f"<td><b>{c['score']}</b><div class='bar'><div style='width:{c['score']}%'></div></div>"
            f"<small>L{c['breakdown']['liquidity']} V{c['breakdown']['volume']} "
            f"M{c['breakdown']['momentum']} S{c['breakdown']['size_band']} "
            f"A{c['breakdown']['activity']}</small></td>"
            f"<td>{_fmt_usd(c.get('price_usd'))}</td>"
            f"<td>{_fmt_usd(c.get('volume_24h_usd'))}</td>"
            f"<td>{_fmt_usd(c.get('liquidity_usd'))}</td>"
            f"<td>{_fmt_usd(c.get('market_cap_usd') or c.get('fdv_usd'))}</td>"
            f"<td>{_fmt_pct(c.get('price_change_24h_pct'))}</td>"
            f"<td>{html.escape(flags)}</td>"
            f"<td>{html.escape(c['reason'])}</td></tr>")
    alerts_html = "".join(
        f"<li><b>{html.escape(a['type'])}</b> — {html.escape(a['token'])}: "
        f"{html.escape(a['detail'])}</li>" for a in result["alerts"]) or "<li>No alerts this run.</li>"
    warn_html = ""
    if result.get("source_warnings"):
        warn_html = "<h2>Source warnings</h2><ul>" + "".join(
            f"<li>{html.escape(w)}</li>" for w in result["source_warnings"]) + "</ul>"
    news_html = ""
    nc = result.get("news_context", {})
    if nc.get("items") or nc.get("notes"):
        parts = ["<h2>News &amp; insights (top 5)</h2>"]
        for item in nc.get("items", []):
            parts.append(f"<h3>{html.escape(item['token'])}</h3><ul>")
            if item.get("news") is None:
                parts.append("<li>News unavailable this run (PRO-only endpoint — see Source warnings).</li>")
            elif not item["news"]:
                parts.append("<li>No recent news found for this coin.</li>")
            else:
                for n in item["news"]:
                    posted = (n.get("posted_at") or "")[:10]
                    link = (f"<a href='{html.escape(n['url'])}' target='_blank' rel='noopener'>"
                            f"{html.escape(n['title'])}</a>" if n.get("url")
                            else html.escape(n["title"]))
                    src = f" — {html.escape(n['source'])}" if n.get("source") else ""
                    parts.append(f"<li><b>News:</b> {link}{src} ({posted})</li>")
            if item.get("insights") is None:
                parts.append("<li>Insights unavailable this run (PRO-only endpoint — see Source warnings).</li>")
            elif not item["insights"]:
                parts.append("<li>No recent insights found for this coin.</li>")
            else:
                for ins in item["insights"]:
                    posted = (ins.get("posted_at") or "")[:10]
                    desc = f" — {html.escape(ins['description'])}" if ins.get("description") else ""
                    parts.append(f"<li><b>Insight:</b> {html.escape(ins['title'])}{desc} ({posted})</li>")
            parts.append("</ul>")
        if not nc.get("items"):
            parts.append("<p>No top-5 token had a CoinGecko coin_id this run, so news/insights "
                         "could not be filtered by coin (all top-5 tokens came from onchain pools).</p>")
        for note in nc.get("notes", []):
            parts.append(f"<p><small>{html.escape(note)}</small></p>")
        news_html = "".join(parts)
    ev_rows = ""
    for e in result.get("evidence", []):
        reqs = "<br>".join(
            f"<code>{html.escape(r['url'])}</code> — HTTP {r['status']}, {r['seconds']}s"
            for r in e["requests"]) or html.escape(e["note"])
        ev_rows += (f"<tr><td>{html.escape(e['figure'])}</td>"
                    f"<td><code>{html.escape(e['endpoint'])}</code></td><td>{reqs}</td></tr>")
    evidence_html = (
        "<h2>Data sources / evidence</h2>"
        "<p>Every number in this report comes from a live CoinGecko API response — no static "
        "lists, no mock data. The API key, if any, travels only in the request header and never "
        "appears in a URL.</p>"
        "<table><tr><th>Figure</th><th>Source endpoint</th><th>Exact requests this run</th></tr>"
        f"{ev_rows}</table>")
    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>LongTail Scout — Solana long-tail watchlist</title>
<style>
body{{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:2rem auto;max-width:1100px;padding:0 1rem;color:#1a1a2e}}
h1{{font-size:1.5rem}} .meta{{color:#555;font-size:.9rem}}
table{{border-collapse:collapse;width:100%;font-size:.85rem}}
th,td{{border:1px solid #ddd;padding:.45rem .5rem;text-align:left;vertical-align:top}}
th{{background:#f4f4f8}} tr:nth-child(even){{background:#fafafc}}
.bar{{height:6px;background:#eee;border-radius:3px;margin:2px 0}} .bar div{{height:6px;background:#2e9e5b;border-radius:3px}}
a{{color:#1a66cc}} .alerts{{background:#fff8e1;border:1px solid #ffe082;padding:.5rem 1rem;border-radius:6px}}
footer{{color:#777;font-size:.8rem;margin-top:1.5rem}}
</style></head><body>
<h1>LongTail Scout — Solana long-tail watchlist</h1>
<p class="meta">Generated (UTC): {html.escape(result['generated_at_utc'])} &middot;
Source: {html.escape(result['data_source'])} &middot; Network: Solana &middot;
Scored {result['stats']['after_filters']} candidates
({result['stats']['pools_seen']} onchain pools + {result['stats']['market_rows']} market rows)</p>
<h2>Alerts</h2><ul class="alerts">{alerts_html}</ul>
{warn_html}
<h2>Watchlist (top {len(result['watchlist'])})</h2>
<table><tr><th>#</th><th>Token</th><th>Score (L/V/M/S/A)</th><th>Price</th><th>24h vol</th>
<th>Liquidity</th><th>MCap / FDV</th><th>24h %</th><th>Flags</th><th>Why</th></tr>
{''.join(rows)}</table>
{news_html}
{evidence_html}
<footer>Data by CoinGecko API. Score: Liquidity 0-25, Volume 0-25, Momentum 0-20, Size band 0-15, Activity 0-15.
Flags are warnings, not exclusions. Research tool, not financial advice — verify on-chain before acting.</footer>
</body></html>"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)


def write_outputs(result, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    md = os.path.join(out_dir, "watchlist.md")
    js = os.path.join(out_dir, "watchlist.json")
    ht = os.path.join(out_dir, "report.html")
    write_markdown(result, md)
    with open(js, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    write_html(result, ht)
    return md, js, ht


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def parse_args(argv=None):
    p = argparse.ArgumentParser(description="LongTail Scout — Solana long-tail token scout (CoinGecko live data).")
    p.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="watchlist size (default 20)")
    p.add_argument("--min-liquidity", type=float, default=DEFAULT_MIN_LIQUIDITY_USD,
                   help="min pool reserve USD to keep a pool (default 1000)")
    p.add_argument("--min-volume", type=float, default=DEFAULT_MIN_VOLUME_USD,
                   help="min 24h volume USD to keep a candidate (default 100)")
    p.add_argument("--max-market-cap", type=float, default=DEFAULT_MAX_MARKET_CAP_USD,
                   help="long-tail ceiling: market cap / FDV USD (default 10,000,000)")
    p.add_argument("--output-dir", default="output", help="where to write watchlist files")
    p.add_argument("--watch", type=int, default=0, metavar="SECONDS",
                   help="repeat every N seconds instead of running once (0 = once)")
    p.add_argument("--once", action="store_true", help="run once and exit (default)")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    # The API key comes from the COINGECKO_API_KEY env var only — never from
    # a flag, a file, or a hardcoded value.
    api_key = os.environ.get("COINGECKO_API_KEY")
    client = CoinGeckoClient(api_key=api_key)
    if api_key:
        print("Using CoinGecko API key from COINGECKO_API_KEY (Pro API, higher rate limits).")
    else:
        print("No API key — using keyless CoinGecko demo endpoints.")
    while True:
        try:
            result = run_once(client, args)
        except RuntimeError as exc:
            print(f"\nERROR: {exc}", file=sys.stderr)
            print("No output was written: the API was unreachable or refused the "
                  "request, and LongTail Scout never invents data.", file=sys.stderr)
            return 1
        md, js, ht = write_outputs(result, args.output_dir)
        print(f"\nTop {len(result['watchlist'])} watchlist written:")
        print(f"  Markdown: {md}\n  JSON:     {js}\n  HTML:     {ht}")
        for i, c in enumerate(result["watchlist"][:5], 1):
            print(f"  {i}. {c['name']} — score {c['score']} — {c['reason']}")
        if result["alerts"]:
            print(f"  Alerts ({len(result['alerts'])}): " +
                  "; ".join(f"{a['type']}:{a['token']}" for a in result["alerts"][:8]))
        if not args.watch:
            break
        print(f"\nSleeping {args.watch}s until next run (Ctrl-C to stop)...")
        try:
            time.sleep(args.watch)
        except KeyboardInterrupt:
            print("\nStopped.")
            break
    return 0


if __name__ == "__main__":
    sys.exit(main())

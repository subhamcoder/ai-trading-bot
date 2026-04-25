"""
macro_tools.py — Sentiment, Economic Calendar & Market Session Tools.

Provides:
  - Financial news sentiment via Marketaux API
  - Economic calendar events via Finnhub API (NFP, CPI, RBI, FOMC)
  - Market session awareness (London / NY / Indian / Asian)
  - Multi-symbol correlation guard (prevents double risk)
"""
import os
from datetime import datetime, timezone, timedelta
from typing import Optional
import requests
import finnhub
from pydantic import BaseModel


# ─── Environment ──────────────────────────────────────────────────────────────

MARKETAUX_KEY = os.getenv("MARKETAUX_API_KEY", "")
FINNHUB_KEY   = os.getenv("FINNHUB_API_KEY", "")
BYPASS_SESSION = os.getenv("BYPASS_SESSION_CHECK", "False").lower() == "true"

# ─── Pydantic Models ──────────────────────────────────────────────────────────

class SentimentResult(BaseModel):
    symbol: str
    overall_score: float        # -1.0 (very bearish) to +1.0 (very bullish)
    sentiment_label: str        # "BULLISH" / "BEARISH" / "NEUTRAL"
    is_positive: bool
    headline_count: int
    top_headline: str


class EconomicEvent(BaseModel):
    name: str
    impact: str                 # "high" / "medium" / "low"
    actual: Optional[str]
    forecast: Optional[str]
    previous: Optional[str]
    time: Optional[str]


class MarketSession(BaseModel):
    name: str                   # "London" / "New York" / "Indian" / "Asian" / "Dead"
    is_active: bool
    primary_symbols: list[str]  # Best symbols to trade in this session
    is_best_for_gold: bool
    is_best_for_nifty: bool
    is_best_for_crypto: bool


class CorrelationGuard(BaseModel):
    has_conflict: bool
    conflicting_symbol: str
    correlation: float          # 0.0 - 1.0
    warning: str


# ─── Symbol → News Search Term Mapping ───────────────────────────────────────

SYMBOL_SEARCH_MAP = {
    "XAUUSD":    "gold price XAU",
    "XAGUSD":    "silver price XAG",
    "BTCUSD":    "bitcoin BTC crypto",
    "ETHUSD":    "ethereum ETH crypto",
    "EURUSD":    "euro dollar EURUSD forex",
    "USDINR":    "Indian rupee USDINR",
    "NIFTY50":   "Nifty50 India stock market NSE",
    "BANKNIFTY": "BankNifty Indian banking stocks",
}

# ─── Symbol Correlation Matrix (for double-risk guard) ───────────────────────
# Values: 1.0 = perfectly correlated, 0.0 = no correlation
CORRELATIONS = {
    ("XAUUSD", "XAGUSD"):    0.85,
    ("BTCUSD", "ETHUSD"):    0.90,
    ("EURUSD", "GBPUSD"):    0.75,
    ("NIFTY50", "BANKNIFTY"): 0.88,
}


# ─── Sentiment Analysis ───────────────────────────────────────────────────────

_sentiment_cache: dict = {}  # symbol → {data, ts}

def analyze_sentiment(symbol: str) -> Optional[SentimentResult]:
    """
    Fetch live financial news for a symbol and score the overall sentiment.
    Uses Marketaux API (100 free requests/day). Cached for 30 minutes.
    """
    global _sentiment_cache
    now = datetime.now(timezone.utc)

    # Serve from cache if recent
    cached = _sentiment_cache.get(symbol)
    if cached and (now - cached["ts"]).seconds < 1800:
        return cached["data"]

    if not MARKETAUX_KEY:
        return None

    search_term = SYMBOL_SEARCH_MAP.get(symbol.upper(), symbol)
    url = (
        f"https://api.marketaux.com/v1/news/all"
        f"?search={search_term}&filter_entities=true&language=en"
        f"&limit=5&api_token={MARKETAUX_KEY}"
    )

    try:
        resp = requests.get(url, timeout=8).json()
        articles = resp.get("data", [])
        if not articles:
            return None

        scores = []
        top_headline = articles[0].get("title", "")
        for article in articles:
            for entity in article.get("entities", []):
                score = entity.get("sentiment_score", 0.0)
                if score is not None:
                    scores.append(float(score))

        if not scores:
            return None

        avg_score = sum(scores) / len(scores)
        label = "BULLISH" if avg_score > 0.1 else ("BEARISH" if avg_score < -0.1 else "NEUTRAL")

        result = SentimentResult(
            symbol=symbol,
            overall_score=round(avg_score, 3),
            sentiment_label=label,
            is_positive=avg_score > 0.05,
            headline_count=len(articles),
            top_headline=top_headline,
        )
        _sentiment_cache[symbol] = {"data": result, "ts": now}
        return result

    except Exception:
        return None


# ─── Economic Calendar ────────────────────────────────────────────────────────

def get_todays_high_impact_events() -> list[EconomicEvent]:
    """
    Fetch today's HIGH-IMPACT economic events via Finnhub.
    e.g., NFP, CPI, RBI Rate Decision, FOMC minutes.
    If a high-impact event is upcoming, the agent should pause signaling.
    """
    if not FINNHUB_KEY:
        return []

    try:
        client = finnhub.Client(api_key=FINNHUB_KEY)
        today = datetime.now(timezone.utc).date()
        from_dt = today.strftime("%Y-%m-%d")
        to_dt = (today + timedelta(days=1)).strftime("%Y-%m-%d")

        data = client.economic_calendar()
        events = data.get("economicCalendar", []) if isinstance(data, dict) else []

        high_impact = []
        for event in events:
            if event.get("impact") == "high":
                high_impact.append(EconomicEvent(
                    name=event.get("event", "Unknown"),
                    impact=event.get("impact", ""),
                    actual=str(event.get("actual")) if event.get("actual") is not None else None,
                    forecast=str(event.get("estimate")) if event.get("estimate") is not None else None,
                    previous=str(event.get("prev")) if event.get("prev") is not None else None,
                    time=event.get("time"),
                ))
        return high_impact

    except Exception:
        return []


# ─── Market Session Awareness ─────────────────────────────────────────────────

SESSION_SCHEDULE = {
    "Asian":   {"start": 5, "end": 14},    # IST: 5:30 AM – 2:00 PM (approx)
    "Indian":  {"start": 9, "end": 15},    # IST: 9:15 AM – 3:30 PM
    "London":  {"start": 13, "end": 22},   # IST: 1:30 PM – 10:30 PM
    "New York":{"start": 18, "end": 24},   # IST: 6:30 PM – 1:30 AM
}

def get_market_session() -> MarketSession:
    """
    Determine the current active trading session based on IST time.
    Returns the session context used by agents to filter which symbols to trade.
    """
    ist_hour = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).hour
    bypass_session = os.getenv("BYPASS_SESSION_CHECK", "False").lower() == "true"

    session_name = "Dead"
    is_active = False

    for name, hours in SESSION_SCHEDULE.items():
        if hours["start"] <= ist_hour < hours["end"]:
            session_name = name
            is_active = True
            break

    # ── Override for Testing ──────────────────────────────────────────────────
    if bypass_session:
        session_name = "Test"
        is_active = True
    # ──────────────────────────────────────────────────────────────────────────

    PRIMARY = {
        "London":   ["XAUUSD", "XAGUSD", "EURUSD"],
        "New York": ["BTCUSD", "ETHUSD", "XAUUSD"],
        "Indian":   ["NIFTY50", "BANKNIFTY", "USDINR"],
        "Asian":    ["BTCUSD", "USDINR"],
        "Dead":     [],
    }

    primary = PRIMARY.get(session_name, [])

    return MarketSession(
        name=session_name,
        is_active=is_active,
        primary_symbols=primary,
        is_best_for_gold=session_name in ["London", "New York"] or bypass_session,
        is_best_for_nifty=session_name == "Indian" or bypass_session,
        is_best_for_crypto=session_name in ["New York", "Asian"] or bypass_session,
    )


# ─── Multi-Symbol Correlation Guard ──────────────────────────────────────────

def check_correlation_conflict(
    new_symbol: str,
    pending_symbols: list[str],
) -> CorrelationGuard:
    """
    Check if a new signal conflicts with an existing pending signal.
    If two symbols are highly correlated (> 0.7), don't send a second signal.
    Example: if XAUUSD is PENDING, block XAGUSD (85% correlated = double risk).
    """
    new_sym = new_symbol.upper()

    for pending in pending_symbols:
        pending = pending.upper()
        key1 = (new_sym, pending)
        key2 = (pending, new_sym)
        correlation = CORRELATIONS.get(key1) or CORRELATIONS.get(key2)

        if correlation and correlation > 0.70:
            return CorrelationGuard(
                has_conflict=True,
                conflicting_symbol=pending,
                correlation=correlation,
                warning=(
                    f"⚠️ {new_sym} is {int(correlation*100)}% correlated with pending "
                    f"{pending} signal. Skipping to avoid double risk."
                ),
            )

    return CorrelationGuard(
        has_conflict=False,
        conflicting_symbol="",
        correlation=0.0,
        warning="",
    )

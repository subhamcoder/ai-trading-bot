"""
breeze_tools.py — ICICI Direct Breeze API Tools for NSE/BSE data.

Provides type-safe data fetching for Indian market instruments:
  - Nifty50, BankNifty, Sensex
  - Individual NSE/BSE stocks
  - Historical OHLCV data with interval support (1min, 5min, 15min, 30min, 1day)

Authentication flow:
  1. App Key + Secret Key → Generate login URL
  2. User logs in once → Gets session token (valid for 1 day)
  3. Use session token for all API calls

Note: Session token must be refreshed daily (Breeze API limitation).
"""
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from pydantic import BaseModel

# Breeze SDK
try:
    from breeze_connect import BreezeConnect
    BREEZE_AVAILABLE = True
except ImportError:
    BREEZE_AVAILABLE = False


# ─── Pydantic Models ─────────────────────────────────────────────────────────

class BreezeBar(BaseModel):
    time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int


class BreezeOHLCResult(BaseModel):
    symbol: str
    exchange: str
    interval: str
    bars: list[BreezeBar]
    current_price: float


class BreezeConnectionStatus(BaseModel):
    connected: bool
    message: str


# ─── Symbol Mapping ───────────────────────────────────────────────────────────
# Maps friendly names to Breeze API stock codes
BREEZE_SYMBOLS = {
    "NIFTY50":   {"stock_code": "NIFTY",    "exchange_code": "NSE", "product_type": "cash"},
    "BANKNIFTY": {"stock_code": "CNXBAN",   "exchange_code": "NSE", "product_type": "cash"},
    "SENSEX":    {"stock_code": "SENSEX",   "exchange_code": "BSE", "product_type": "cash"},
    "RELIANCE":  {"stock_code": "RELIND",   "exchange_code": "NSE", "product_type": "cash"},
    "TCS":       {"stock_code": "TCS",      "exchange_code": "NSE", "product_type": "cash"},
}

BREEZE_INTERVALS = {
    "M1":  "1minute",
    "M5":  "5minute",
    "M15": "5minute",      # 15min not supported by some Breeze endpoints, fallback to 5min
    "M30": "30minute",
    "H1":  "30minute",     # 1hour not supported, fallback to 30min
    "D1":  "1day",
}


# ─── Connection Management ────────────────────────────────────────────────────

_breeze_instance: Optional[object] = None

def get_breeze_client() -> Optional[object]:
    """
    Initialize and return the Breeze API client.
    Session token must be set in environment variables.
    
    To generate a fresh session token, run:
        python -c "from trading_bot.tools.breeze_tools import get_login_url; print(get_login_url())"
    Then copy the token from the redirect URL after logging in.
    """
    global _breeze_instance
    if not BREEZE_AVAILABLE:
        return None
    if _breeze_instance:
        return _breeze_instance

    app_key = os.getenv("BREEZE_APP_KEY", "")
    secret_key = os.getenv("BREEZE_SECRET_KEY", "")
    session_token = os.getenv("BREEZE_SESSION_TOKEN", "")

    if not (app_key and secret_key and session_token):
        return None

    try:
        breeze = BreezeConnect(api_key=app_key)
        breeze.generate_session(api_secret=secret_key, session_token=session_token)
        _breeze_instance = breeze
        return breeze
    except Exception:
        return None


def get_login_url() -> str:
    """
    Returns the URL to open in a browser to generate a new session token.
    The token appears in the redirected URL after login. Copy it to BREEZE_SESSION_TOKEN in .env.
    """
    if not BREEZE_AVAILABLE:
        return "breeze-connect not installed. Run: pip install breeze-connect"
    app_key = os.getenv("BREEZE_APP_KEY", "YOUR_APP_KEY")
    return f"https://api.icicidirect.com/apiuser/login?api_key={app_key}"


def check_breeze_connection() -> BreezeConnectionStatus:
    """Check if the Breeze API connection is active."""
    client = get_breeze_client()
    if client:
        return BreezeConnectionStatus(connected=True, message="Breeze API connected successfully.")
    return BreezeConnectionStatus(
        connected=False,
        message="Breeze API not connected. Check BREEZE_APP_KEY, BREEZE_SECRET_KEY, BREEZE_SESSION_TOKEN in .env",
    )


# ─── Data Fetching ────────────────────────────────────────────────────────────

def fetch_breeze_ohlc(
    symbol: str,
    timeframe: str = "M15",
    days_back: int = 5,
) -> Optional[BreezeOHLCResult]:
    """
    Fetch OHLCV data for an NSE/BSE instrument via Breeze API.
    
    Args:
        symbol: Friendly symbol name (e.g., "NIFTY50", "BANKNIFTY")
        timeframe: Interval string (M1, M5, M15, M30, H1, D1)
        days_back: Number of past calendar days to fetch
    """
    client = get_breeze_client()
    if not client:
        return None

    symbol_info = BREEZE_SYMBOLS.get(symbol.upper())
    if not symbol_info:
        return None

    interval = BREEZE_INTERVALS.get(timeframe.upper(), "15minute")
    now = datetime.now(timezone.utc)
    from_dt = (now - timedelta(days=days_back)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    to_dt = now.strftime("%Y-%m-%dT%H:%M:%S.000Z")

    try:
        resp = client.get_historical_data_v2(
            interval=interval,
            from_date=from_dt,
            to_date=to_dt,
            stock_code=symbol_info["stock_code"],
            exchange_code=symbol_info["exchange_code"],
            product_type=symbol_info["product_type"],
        )

        if not resp or resp.get("Status") != 200:
            import logging
            logging.getLogger("trading_bot").warning(f"Breeze API returned error for {symbol}: {resp}")
            return None

        raw_bars = resp.get("Success", [])
        if not raw_bars:
            import logging
            logging.getLogger("trading_bot").warning(f"Breeze API returned 0 bars for {symbol} (Lookback: {days_back} days)")
            return None
        bars = []
        for b in raw_bars:
            try:
                bars.append(BreezeBar(
                    time=datetime.fromisoformat(b["datetime"]).replace(tzinfo=timezone.utc),
                    open=float(b["open"]),
                    high=float(b["high"]),
                    low=float(b["low"]),
                    close=float(b["close"]),
                    volume=int(b.get("volume", 0)),
                ))
            except (KeyError, ValueError):
                continue

        if not bars:
            return None

        current_price = bars[-1].close

        return BreezeOHLCResult(
            symbol=symbol,
            exchange=symbol_info["exchange_code"],
            interval=timeframe,
            bars=bars,
            current_price=current_price,
        )

    except Exception:
        return None


def fetch_breeze_multi_timeframe(symbol: str) -> dict[str, Optional[BreezeOHLCResult]]:
    """
    Fetch M15, H1, and D1 data for the given symbol for TF confluence analysis.
    Uses generous lookbacks to ensure 50+ bars even after weekends and holidays.
      M15: 10 calendar days → ~300+ trading bars
      H1:  20 calendar days → ~120+ trading bars
      D1:  90 calendar days → ~65+ trading days
    """
    return {
        "M15": fetch_breeze_ohlc(symbol, "M15", days_back=10),
        "H1":  fetch_breeze_ohlc(symbol, "H1",  days_back=20),
        "D1":  fetch_breeze_ohlc(symbol, "D1",  days_back=90),
    }

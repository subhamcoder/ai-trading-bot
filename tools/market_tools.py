"""
market_tools.py — MT5 & Brokers data fetching tools.

Provides PydanticAI-injectable tools for:
  - Multi-timeframe OHLC data (MT5)
  - Relative Volume (RVOL) calculation
  - Spread validation
  - DXY / Bond Yield correlation data (Twelve Data API — free 800/day)
"""
import os
import math
from datetime import datetime, timezone, timedelta
from typing import Optional

import MetaTrader5 as mt5
import pandas as pd
import requests
from pydantic import BaseModel

# ─── Constants ───────────────────────────────────────────────────────────────

TWELVE_DATA_KEY = os.getenv("TWELVE_DATA_API_KEY", "")

MT5_TIMEFRAMES = {
    "M1":  mt5.TIMEFRAME_M1,
    "M5":  mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15,
    "M30": mt5.TIMEFRAME_M30,
    "H1":  mt5.TIMEFRAME_H1,
    "H4":  mt5.TIMEFRAME_H4,
    "D1":  mt5.TIMEFRAME_D1,
}

# ─── Pydantic Models (type-safe return types) ────────────────────────────────

class OHLCBar(BaseModel):
    time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int
    spread: float = 0.0


class OHLCResult(BaseModel):
    symbol: str
    timeframe: str
    bars: list[OHLCBar]
    current_price: float
    spread_pips: float


class RVOLResult(BaseModel):
    symbol: str
    rvol: float                    # Relative Volume (current vol / average vol)
    is_high_volume: bool           # True if RVOL > 1.2 (Smart Money active)
    current_volume: int
    average_volume: int


class SpreadResult(BaseModel):
    symbol: str
    spread_pips: float
    is_tradeable: bool             # False if spread is too high to trade
    max_allowed_pips: float


class CorrelationData(BaseModel):
    dxy_value: float
    dxy_change_pct: float
    dxy_bias: str                  # BULLISH_USD / BEARISH_USD / NEUTRAL
    us10y_yield: float
    us10y_change_pct: float
    yield_bias: str                # HAWKISH / DOVISH / NEUTRAL


# ─── MT5 Connection ───────────────────────────────────────────────────────────

def connect_mt5() -> bool:
    """Initialize the MT5 terminal connection."""
    if mt5.initialize():
        return True
    login = os.getenv("MT5_LOGIN")
    password = os.getenv("MT5_PASSWORD")
    server = os.getenv("MT5_SERVER", "VT Markets Live")
    if login and password:
        return mt5.initialize(login=int(login), password=password, server=server)
    return False


def disconnect_mt5():
    """Cleanly shut down the MT5 connection."""
    mt5.shutdown()


# ─── OHLC Data ────────────────────────────────────────────────────────────────

def fetch_ohlc(symbol: str, timeframe: str = "M15", bars: int = 500) -> Optional[OHLCResult]:
    """
    Fetch OHLCV data from MT5 for a given symbol and timeframe.
    Requests enough bars so EMA200 is always populated (needs 200+).
    Uses date-range fallback when position-based fetch returns too few bars
    (common on fresh demo accounts or after weekends for crypto).
    """
    import logging
    import time as _time
    log = logging.getLogger("trading_bot")

    if not connect_mt5():
        return None

    tf = MT5_TIMEFRAMES.get(timeframe.upper(), mt5.TIMEFRAME_M15)

    # Ensure symbol is visible / synced in Market Watch
    mt5.symbol_select(symbol, True)

    rates = mt5.copy_rates_from_pos(symbol, tf, 0, bars)

    # Retry once — symbol may need a moment to sync
    if rates is None or len(rates) == 0:
        _time.sleep(1.5)
        mt5.symbol_select(symbol, True)
        rates = mt5.copy_rates_from_pos(symbol, tf, 0, bars)

    # Fallback: if pos-based returned too few bars, fetch by date range
    # This triggers the MT5 terminal to download historical data from the broker
    if rates is None or len(rates) < 50:
        days_lookback = max(30, bars // 96 + 5)  # ~96 M15 bars per day
        from_date = datetime.now(timezone.utc) - timedelta(days=days_lookback)
        rates_range = mt5.copy_rates_from(symbol, tf, from_date, bars)
        if rates_range is not None and len(rates_range) > (len(rates) if rates is not None else 0):
            log.info(
                f"MT5: pos-based fetch returned {len(rates) if rates is not None else 0} bars for {symbol} ({timeframe}). "
                f"Date-range fallback got {len(rates_range)} bars (lookback: {days_lookback}d)."
            )
            rates = rates_range

    if rates is None or len(rates) == 0:
        log.warning(
            f"MT5: 0 bars for {symbol} ({timeframe}). "
            f"Market may be closed (weekend/holiday) or symbol not available on this broker."
        )
        return None


    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)

    # ── Staleness check: if last bar is > 72h old, market is closed ─────────
    last_bar_age_hours = (
        datetime.now(timezone.utc) - df.iloc[-1]["time"].to_pydatetime()
    ).total_seconds() / 3600
    if last_bar_age_hours > 72:
        log.warning(
            f"MT5: {symbol} ({timeframe}) last bar is {last_bar_age_hours:.0f}h old — "
            f"market is closed (weekend/holiday). Skipping."
        )
        return None

    if len(rates) < 50:
        log.warning(f"MT5: Only {len(rates)} bars for {symbol} ({timeframe}) — need 50+. "
                    f"Consider increasing bars or checking broker data subscription.")

    ohlc_bars = [
        OHLCBar(
            time=row.time,
            open=row.open,
            high=row.high,
            low=row.low,
            close=row.close,
            volume=row.tick_volume,
            spread=row.spread,
        )
        for row in df.itertuples()
    ]

    tick = mt5.symbol_info_tick(symbol)
    current_price = (tick.bid + tick.ask) / 2 if tick else df.iloc[-1]["close"]
    spread_pips = (tick.ask - tick.bid) if tick else 0.0

    return OHLCResult(
        symbol=symbol,
        timeframe=timeframe,
        bars=ohlc_bars,
        current_price=round(current_price, 5),
        spread_pips=round(spread_pips, 5),
    )


def fetch_multi_timeframe(symbol: str) -> dict[str, Optional[OHLCResult]]:
    """
    Fetch OHLC data across M15 / H1 / H4 simultaneously for TF confluence analysis.
    M15: 300 bars  → ensures EMA200 is populated (200+ bars needed)
    H1:  200 bars  → trend direction on hourly
    H4:  100 bars  → macro swing context
    """
    return {
        "M15": fetch_ohlc(symbol, "M15", 300),
        "H1":  fetch_ohlc(symbol, "H1",  200),
        "H4":  fetch_ohlc(symbol, "H4",  100),
    }


# ─── Relative Volume (RVOL) ───────────────────────────────────────────────────

def get_rvol(symbol: str, lookback: int = 20) -> Optional[RVOLResult]:
    """
    Calculate Relative Volume (RVOL) = current bar volume / average volume.
    RVOL > 1.2 → Smart Money is active → signal is higher quality.
    """
    result = fetch_ohlc(symbol, "M15", lookback + 1)
    if not result or len(result.bars) < 2:
        return None

    volumes = [b.volume for b in result.bars]
    current_vol = volumes[-1]
    avg_vol = int(sum(volumes[:-1]) / len(volumes[:-1]))

    rvol = round(current_vol / avg_vol, 2) if avg_vol > 0 else 1.0

    return RVOLResult(
        symbol=symbol,
        rvol=rvol,
        is_high_volume=rvol >= 1.2,
        current_volume=current_vol,
        average_volume=avg_vol,
    )


# ─── Spread Validation ────────────────────────────────────────────────────────

# Maximum allowed spread per symbol (in pips). Conservative values for safety.
MAX_SPREAD_PIPS = {
    "XAUUSD": 0.5,
    "XAGUSD": 0.03,
    "BTCUSD": 15.0,
    "ETHUSD": 1.5,
    "EURUSD": 0.003,
    "USDINR": 0.05,
    "DEFAULT": 0.01,
}

def validate_spread(symbol: str) -> SpreadResult:
    """
    Check if the current spread is within acceptable limits.
    Prevents trading during news spikes when brokers widen spreads aggressively.
    """
    bypass = os.getenv("BYPASS_SESSION_CHECK", "False").lower() == "true"
    connect_mt5()
    tick = mt5.symbol_info_tick(symbol)
    spread = (tick.ask - tick.bid) if tick else 999.0
    max_allowed = MAX_SPREAD_PIPS.get(symbol, MAX_SPREAD_PIPS["DEFAULT"])

    is_tradeable = (spread <= max_allowed) or bypass

    return SpreadResult(
        symbol=symbol,
        spread_pips=round(spread, 5),
        is_tradeable=is_tradeable,
        max_allowed_pips=max_allowed,
    )


# ─── DXY / Bond Yield Correlation ────────────────────────────────────────────

_dxy_cache: dict = {}  # Simple in-memory cache to reduce API calls

def get_correlation_data() -> Optional[CorrelationData]:
    """
    Fetch DXY (US Dollar Index) and US 10-Year Treasury Yield data.
    Uses Twelve Data API (800 free requests/day).
    Data is cached for 60 minutes to stay within limits.

    Impact: If DXY is strongly bullish, Gold (XAUUSD) is likely bearish → skip Buy signals.
    """
    global _dxy_cache
    now = datetime.now(timezone.utc)

    # Return cached value if it's less than 60 minutes old
    if _dxy_cache and (now - _dxy_cache.get("ts", now)).seconds < 3600:
        return _dxy_cache.get("data")

    if not TWELVE_DATA_KEY:
        return None  # No key configured, skip correlation check

    try:
        # Fetch DXY
        dxy_url = f"https://api.twelvedata.com/quote?symbol=DX-Y.NYB&apikey={TWELVE_DATA_KEY}"
        dxy_resp = requests.get(dxy_url, timeout=5).json()
        dxy_val = float(dxy_resp.get("close", 0))
        dxy_chg = float(dxy_resp.get("percent_change", 0))

        # Fetch US 10-Year Yield
        yld_url = f"https://api.twelvedata.com/quote?symbol=TNX&apikey={TWELVE_DATA_KEY}"
        yld_resp = requests.get(yld_url, timeout=5).json()
        yld_val = float(yld_resp.get("close", 0))
        yld_chg = float(yld_resp.get("percent_change", 0))

        # Bias determination
        dxy_bias = "BULLISH_USD" if dxy_chg > 0.15 else ("BEARISH_USD" if dxy_chg < -0.15 else "NEUTRAL")
        yld_bias = "HAWKISH" if yld_chg > 0.5 else ("DOVISH" if yld_chg < -0.5 else "NEUTRAL")

        data = CorrelationData(
            dxy_value=round(dxy_val, 3),
            dxy_change_pct=round(dxy_chg, 3),
            dxy_bias=dxy_bias,
            us10y_yield=round(yld_val, 3),
            us10y_change_pct=round(yld_chg, 3),
            yield_bias=yld_bias,
        )
        _dxy_cache = {"data": data, "ts": now}
        return data

    except Exception:
        return None

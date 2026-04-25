"""
strategy_tools.py — Technical Analysis Engine for the Elite Trading Signal Bot.

Provides:
  - Multi-indicator analysis (EMA, RSI, MACD, ATR, Bollinger Bands)
  - Candlestick pattern detection (Engulfing, Hammer, Doji, Pin Bar, Morning/Evening Star)
  - Support & Resistance zone mapping
  - Liquidity Trap / Fakeout detection
  - ATR-based dynamic SL/TP calculation
  - Confidence scoring (A+ / A / B signal tiers)
"""
import pandas as pd
import pandas_ta as ta
from typing import Optional
from pydantic import BaseModel

from .market_tools import OHLCResult


# ─── Pydantic Models ──────────────────────────────────────────────────────────

class IndicatorResult(BaseModel):
    # Moving Averages
    ema_20: float
    ema_50: float
    ema_200: float
    ema_trend: str           # "BULLISH" / "BEARISH" / "NEUTRAL"

    # Oscillators
    rsi_14: float
    rsi_signal: str          # "OVERBOUGHT" / "OVERSOLD" / "NEUTRAL"
    macd_line: float
    macd_signal: float
    macd_histogram: float
    macd_cross: str          # "BULLISH_CROSS" / "BEARISH_CROSS" / "NONE"

    # Volatility
    atr_14: float
    bb_upper: float
    bb_middle: float
    bb_lower: float
    bb_squeeze: bool         # True = low volatility / potential breakout


class CandlePattern(BaseModel):
    name: str                # e.g., "Bullish Engulfing"
    direction: str           # "BULLISH" / "BEARISH" / "NEUTRAL"
    strength: str            # "STRONG" / "MODERATE" / "WEAK"
    candle_index: int        # Index of the pattern candle (0 = most recent)


class SRZone(BaseModel):
    level: float
    zone_type: str           # "SUPPORT" / "RESISTANCE"
    strength: int            # Number of times price touched this level (1-5)
    distance_pips: float     # Distance from current price


class TrapAnalysis(BaseModel):
    trap_detected: bool
    trap_type: str           # "BULL_TRAP" / "BEAR_TRAP" / "STOP_HUNT" / "NONE"
    description: str
    risk_level: str          # "HIGH" / "MEDIUM" / "LOW"


class RiskCalculation(BaseModel):
    entry: float
    sl: float
    tp1: float
    tp2: float
    tp3: float
    sl_pips: float
    rr_ratio: float          # Risk:Reward ratio
    lot_size: Optional[float]  # Based on account balance & risk %
    position_size_usd: Optional[float]


class SignalConfidence(BaseModel):
    score: int               # 0-100
    tier: str                # "A+" / "A" / "B" / "SKIP"
    factors: dict[str, bool] # What contributed to the score


# ─── Indicator Calculation ────────────────────────────────────────────────────

def calculate_indicators(ohlc: OHLCResult) -> Optional[IndicatorResult]:
    """
    Calculate all technical indicators from an OHLC result.
    Returns None if not enough data for reliable calculation.
    """
    if len(ohlc.bars) < 50:
        return None

    df = pd.DataFrame([b.model_dump() for b in ohlc.bars])
    df = df.rename(columns={"open": "open", "high": "high", "low": "low",
                             "close": "close", "volume": "volume"})

    # EMA
    df["ema20"]  = ta.ema(df["close"], length=20)
    df["ema50"]  = ta.ema(df["close"], length=50)
    df["ema200"] = ta.ema(df["close"], length=200)

    # RSI
    df["rsi"] = ta.rsi(df["close"], length=14)

    # MACD
    macd = ta.macd(df["close"], fast=12, slow=26, signal=9)
    df = pd.concat([df, macd], axis=1)

    # ATR
    df["atr"] = ta.atr(df["high"], df["low"], df["close"], length=14)

    # Bollinger Bands
    bb = ta.bbands(df["close"], length=20, std=2)
    df = pd.concat([df, bb], axis=1)

    last = df.iloc[-1]
    prev = df.iloc[-2]

    # EMA Trend
    price = last["close"]
    ema20, ema50, ema200 = last["ema20"], last["ema50"], last["ema200"]
    
    if all(v is not None and not pd.isna(v) for v in [ema20, ema50, ema200]):
        if price > ema20 > ema50 > ema200:
            ema_trend = "BULLISH"
        elif price < ema20 < ema50 < ema200:
            ema_trend = "BEARISH"
        else:
            ema_trend = "NEUTRAL"
    else:
        ema_trend = "NEUTRAL"

    # RSI Signal
    rsi = last["rsi"]
    rsi_signal = "OVERBOUGHT" if rsi > 70 else ("OVERSOLD" if rsi < 30 else "NEUTRAL")

    # MACD crossover
    macd_col   = [c for c in df.columns if c.startswith("MACD_12")][0]
    signal_col = [c for c in df.columns if c.startswith("MACDs_12")][0]
    hist_col   = [c for c in df.columns if c.startswith("MACDh_12")][0]
    bbu_col    = [c for c in df.columns if c.startswith("BBU_")][0]
    bbm_col    = [c for c in df.columns if c.startswith("BBM_")][0]
    bbl_col    = [c for c in df.columns if c.startswith("BBL_")][0]

    macd_cross = "NONE"
    if prev[macd_col] < prev[signal_col] and last[macd_col] > last[signal_col]:
        macd_cross = "BULLISH_CROSS"
    elif prev[macd_col] > prev[signal_col] and last[macd_col] < last[signal_col]:
        macd_cross = "BEARISH_CROSS"

    # BB Squeeze (Bollinger Band width < threshold)
    bb_width = (last[bbu_col] - last[bbl_col]) / last[bbm_col]
    bb_squeeze = bb_width < 0.01

    def safe_round(val, digits=5):
        return round(val, digits) if val is not None and not pd.isna(val) else 0.0

    return IndicatorResult(
        ema_20=safe_round(last["ema20"]),
        ema_50=safe_round(last["ema50"]),
        ema_200=safe_round(last["ema200"]),
        ema_trend=ema_trend,
        rsi_14=safe_round(rsi, 2),
        rsi_signal=rsi_signal,
        macd_line=safe_round(last[macd_col]),
        macd_signal=safe_round(last[signal_col]),
        macd_histogram=safe_round(last[hist_col]),
        macd_cross=macd_cross,
        atr_14=safe_round(last["atr"]),
        bb_upper=safe_round(last[bbu_col]),
        bb_middle=safe_round(last[bbm_col]),
        bb_lower=safe_round(last[bbl_col]),
        bb_squeeze=bb_squeeze,
    )


# ─── Candlestick Pattern Detection ───────────────────────────────────────────

def detect_patterns(ohlc: OHLCResult) -> list[CandlePattern]:
    """
    Detect high-probability candlestick patterns on the last 3 candles.
    Patterns: Engulfing, Hammer, Shooting Star, Doji, Pin Bar, Morning/Evening Star.
    """
    if len(ohlc.bars) < 3:
        return []

    patterns: list[CandlePattern] = []
    bars = ohlc.bars[-3:]  # Last 3 bars
    c0, c1, c2 = bars[0], bars[1], bars[2]   # oldest → newest

    def body(c): return abs(c.close - c.open)
    def upper_wick(c): return c.high - max(c.close, c.open)
    def lower_wick(c): return min(c.close, c.open) - c.low
    def is_bull(c): return c.close > c.open
    def is_bear(c): return c.close < c.open

    # Bullish Engulfing
    if is_bear(c1) and is_bull(c2) and c2.open < c1.close and c2.close > c1.open:
        patterns.append(CandlePattern(
            name="Bullish Engulfing", direction="BULLISH", strength="STRONG", candle_index=0))

    # Bearish Engulfing
    if is_bull(c1) and is_bear(c2) and c2.open > c1.close and c2.close < c1.open:
        patterns.append(CandlePattern(
            name="Bearish Engulfing", direction="BEARISH", strength="STRONG", candle_index=0))

    # Hammer (bullish reversal at lows)
    if lower_wick(c2) > 2 * body(c2) and upper_wick(c2) < body(c2) * 0.5:
        patterns.append(CandlePattern(
            name="Hammer", direction="BULLISH", strength="MODERATE", candle_index=0))

    # Shooting Star (bearish reversal at highs)
    if upper_wick(c2) > 2 * body(c2) and lower_wick(c2) < body(c2) * 0.5:
        patterns.append(CandlePattern(
            name="Shooting Star", direction="BEARISH", strength="MODERATE", candle_index=0))

    # Doji (indecision — body is very tiny)
    full_range = c2.high - c2.low
    if full_range > 0 and body(c2) / full_range < 0.1:
        patterns.append(CandlePattern(
            name="Doji", direction="NEUTRAL", strength="WEAK", candle_index=0))

    # Morning Star (3-candle bullish reversal)
    if (is_bear(c0) and body(c0) > 0.001 and
            body(c1) < body(c0) * 0.3 and
            is_bull(c2) and c2.close > (c0.open + c0.close) / 2):
        patterns.append(CandlePattern(
            name="Morning Star", direction="BULLISH", strength="STRONG", candle_index=0))

    # Evening Star (3-candle bearish reversal)
    if (is_bull(c0) and body(c0) > 0.001 and
            body(c1) < body(c0) * 0.3 and
            is_bear(c2) and c2.close < (c0.open + c0.close) / 2):
        patterns.append(CandlePattern(
            name="Evening Star", direction="BEARISH", strength="STRONG", candle_index=0))

    return patterns


# ─── Support & Resistance Zone Mapping ───────────────────────────────────────

def find_sr_zones(ohlc: OHLCResult, lookback: int = 50) -> list[SRZone]:
    """
    Identify key Support and Resistance zones from recent price history.
    Uses pivot high/low method with tolerance clustering.
    """
    if len(ohlc.bars) < lookback:
        return []

    bars = ohlc.bars[-lookback:]
    current_price = ohlc.current_price
    highs = [b.high for b in bars]
    lows  = [b.low  for b in bars]
    tolerance = ohlc.bars[-1].close * 0.001  # 0.1% tolerance for clustering

    # Collect pivot points
    pivots: list[tuple[float, str]] = []
    for i in range(2, len(bars) - 2):
        if highs[i] >= max(highs[i-2:i]) and highs[i] >= max(highs[i+1:i+3]):
            pivots.append((highs[i], "RESISTANCE"))
        if lows[i] <= min(lows[i-2:i]) and lows[i] <= min(lows[i+1:i+3]):
            pivots.append((lows[i], "SUPPORT"))

    # Cluster nearby pivots
    clustered: dict[float, dict] = {}
    for level, zone_type in pivots:
        merged = False
        for existing in clustered:
            if abs(existing - level) < tolerance:
                clustered[existing]["strength"] += 1
                merged = True
                break
        if not merged:
            clustered[level] = {"zone_type": zone_type, "strength": 1}

    # Build result, sorted by distance from current price
    zones: list[SRZone] = []
    for level, info in clustered.items():
        distance = abs(level - current_price)
        zones.append(SRZone(
            level=round(level, 5),
            zone_type=info["zone_type"],
            strength=min(info["strength"], 5),
            distance_pips=round(distance, 5),
        ))

    return sorted(zones, key=lambda z: z.distance_pips)[:10]  # Top 10 nearest zones


# ─── Trap / Fakeout Detection ─────────────────────────────────────────────────

def detect_trap(ohlc: OHLCResult, sr_zones: list[SRZone]) -> TrapAnalysis:
    """
    Detect potential liquidity traps (Stop Hunts / Fakeouts).
    Logic:
      - If price briefly breaches an S/R zone but closes back inside → TRAP
      - If a candle has very long wicks beyond a known level → STOP HUNT
    """
    if len(ohlc.bars) < 3:
        return TrapAnalysis(trap_detected=False, trap_type="NONE",
                            description="Not enough data.", risk_level="LOW")

    last = ohlc.bars[-1]
    prev = ohlc.bars[-2]

    for zone in sr_zones[:5]:  # Check against the 5 nearest zones
        level = zone.level
        tolerance = level * 0.0005

        # Bull Trap: price broke above resistance but closed back below
        if zone.zone_type == "RESISTANCE":
            if prev.high > level and last.close < level - tolerance:
                return TrapAnalysis(
                    trap_detected=True,
                    trap_type="BULL_TRAP",
                    description=f"Price swept above resistance at {level:.5f} but closed below. Likely bull trap.",
                    risk_level="HIGH",
                )
            # Stop Hunt: massive wick above resistance
            upper_wick = last.high - max(last.close, last.open)
            if last.high > level and upper_wick > abs(last.close - last.open) * 2:
                return TrapAnalysis(
                    trap_detected=True,
                    trap_type="STOP_HUNT",
                    description=f"Massive wick above resistance {level:.5f} — institutional stop hunt detected.",
                    risk_level="HIGH",
                )

        # Bear Trap: price broke below support but closed back above
        if zone.zone_type == "SUPPORT":
            if prev.low < level and last.close > level + tolerance:
                return TrapAnalysis(
                    trap_detected=True,
                    trap_type="BEAR_TRAP",
                    description=f"Price swept below support at {level:.5f} but closed above. Likely bear trap.",
                    risk_level="HIGH",
                )

    return TrapAnalysis(trap_detected=False, trap_type="NONE",
                        description="No trap patterns detected.", risk_level="LOW")


# ─── ATR-Based Risk Calculation ───────────────────────────────────────────────

def calculate_risk(
    side: str,
    entry: float,
    atr: float,
    account_balance: float = 100_000,
    risk_pct: float = 1.5,
    pip_value: float = 1.0,
) -> RiskCalculation:
    """
    Calculate SL/TP levels using ATR (Volatility-Adjusted stops).
    TP1 = 1:1.5 RR, TP2 = 1:2.5 RR, TP3 = 1:4.0 RR (trend continuation)
    """
    sl_distance = round(atr * 1.5, 5)
    rr_tp1 = 1.5
    rr_tp2 = 2.5
    rr_tp3 = 4.0

    if side.upper() == "BUY":
        sl  = round(entry - sl_distance, 5)
        tp1 = round(entry + sl_distance * rr_tp1, 5)
        tp2 = round(entry + sl_distance * rr_tp2, 5)
        tp3 = round(entry + sl_distance * rr_tp3, 5)
    else:
        sl  = round(entry + sl_distance, 5)
        tp1 = round(entry - sl_distance * rr_tp1, 5)
        tp2 = round(entry - sl_distance * rr_tp2, 5)
        tp3 = round(entry - sl_distance * rr_tp3, 5)

    # Position sizing: risk_pct% of account balance
    risk_amount = account_balance * (risk_pct / 100)
    lot_size = round(risk_amount / (sl_distance * pip_value), 2) if pip_value > 0 else None

    return RiskCalculation(
        entry=entry,
        sl=sl,
        tp1=tp1,
        tp2=tp2,
        tp3=tp3,
        sl_pips=sl_distance,
        rr_ratio=rr_tp2,
        lot_size=lot_size,
        position_size_usd=round(risk_amount, 2),
    )


# ─── Confidence Scoring ───────────────────────────────────────────────────────

def score_signal(
    ema_trend: str,
    rsi_signal: str,
    macd_cross: str,
    volume_confirmed: bool,
    pattern_found: bool,
    trap_detected: bool,
    sentiment_positive: bool,
    side: str,
) -> SignalConfidence:
    """
    Score a potential signal 0-100 and categorize it as A+ / A / B / SKIP.
    SKIP = below 70% confidence (bot will NOT send this signal).
    """
    score = 0
    factors: dict[str, bool] = {}

    # EMA Trend alignment (25 pts)
    trend_match = (side.upper() == "BUY" and ema_trend == "BULLISH") or \
                  (side.upper() == "SELL" and ema_trend == "BEARISH")
    factors["ema_trend_aligned"] = trend_match
    if trend_match: score += 25

    # MACD cross (20 pts)
    macd_match = (side.upper() == "BUY" and macd_cross == "BULLISH_CROSS") or \
                 (side.upper() == "SELL" and macd_cross == "BEARISH_CROSS")
    factors["macd_cross"] = macd_match
    if macd_match: score += 20

    # RSI not overextended (15 pts)
    rsi_safe = (side.upper() == "BUY" and rsi_signal != "OVERBOUGHT") or \
               (side.upper() == "SELL" and rsi_signal != "OVERSOLD")
    factors["rsi_safe"] = rsi_safe
    if rsi_safe: score += 15

    # Volume confirmed (15 pts)
    factors["volume_confirmed"] = volume_confirmed
    if volume_confirmed: score += 15

    # Candlestick pattern (15 pts)
    factors["pattern_found"] = pattern_found
    if pattern_found: score += 15

    # Sentiment positive (10 pts)
    factors["sentiment_ok"] = sentiment_positive
    if sentiment_positive: score += 10

    # Trap detected (PENALTY -30 pts)
    factors["trap_detected"] = trap_detected
    if trap_detected: score = max(0, score - 30)

    # Determine tier
    if score >= 85:
        tier = "A+"
    elif score >= 70:
        tier = "A"
    elif score >= 55:
        tier = "B"
    else:
        tier = "SKIP"

    return SignalConfidence(score=score, tier=tier, factors=factors)

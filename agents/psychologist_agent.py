"""
psychologist_agent.py — Market Psychologist Agent (Master Analyst).

This is the brain of the trading bot. It:
  1. Fetches multi-timeframe OHLC + Volume data from MT5 / Breeze
  2. Calculates all technical indicators and candlestick patterns
  3. Maps Support/Resistance zones
  4. Analyzes market sentiment (News + DXY)
  5. Checks market session and event calendar
  6. Scores confidence using all factors
  7. Returns a structured SignalDecision if criteria are met

Uses past lessons from the Lesson Store to avoid repeating mistakes.
"""
from __future__ import annotations

from typing import Optional
from pydantic import BaseModel
from pydantic_ai import Agent

from ..tools.market_tools import (
    fetch_multi_timeframe, get_rvol, validate_spread, get_correlation_data,
    OHLCResult,
)
from ..tools.breeze_tools import fetch_breeze_multi_timeframe
from ..tools.strategy_tools import (
    calculate_indicators, detect_patterns, find_sr_zones, detect_trap,
    calculate_risk, score_signal,
)
from ..tools.macro_tools import (
    analyze_sentiment, get_todays_high_impact_events, get_market_session,
    check_correlation_conflict,
)
from ..tools.breeze_fno_tools import (
    fetch_options_chain, analyze_oi, build_strategy,
    get_next_expiry, is_expiry_day as fno_is_expiry_day,
)
from ..database.db_manager import db

import os

# ─── Configuration ────────────────────────────────────────────────────────────

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-1.5-pro")
ACCOUNT_BALANCE = float(os.getenv("ACCOUNT_BALANCE", "100000"))
RISK_PERCENT = float(os.getenv("RISK_PERCENT", "1.5"))
MIN_CONFIDENCE = int(os.getenv("MIN_CONFIDENCE", "70"))


# ─── Output Models ────────────────────────────────────────────────────────────

class SignalDecision(BaseModel):
    """The final structured output of the Market Psychologist Agent."""
    should_signal: bool
    symbol: str
    side: str               # "BUY" or "SELL"
    tier: str               # "A+" / "A" / "B"
    confidence: int
    entry_price: float
    sl: float
    tp1: float
    tp2: float
    tp3: float
    lot_size: Optional[float]
    session: str
    source: str             # "MT5" or "BREEZE"
    pattern_detected: str
    volume_confirmed: bool
    trap_detected: bool
    sentiment_score: float
    dxy_bias: str
    logic_summary: str      # Concise AI-generated explanation of the setup
    skip_reason: str        # Why the trade was skipped (blank if signalling)

    # ── F&O (Options) fields — populated only for NIFTY / BANKNIFTY ──────────
    is_fno: bool = False
    strategy_type: Optional[str] = None      # LONG_CALL / BULL_CALL_SPREAD / etc.
    strategy_name: Optional[str] = None      # Human-readable name
    expiry: Optional[str] = None             # "YYYY-MM-DD"
    is_expiry_day: bool = False
    buy_ce_strike: Optional[float] = None
    buy_ce_premium: Optional[float] = None
    sell_ce_strike: Optional[float] = None
    sell_ce_premium: Optional[float] = None
    buy_pe_strike: Optional[float] = None
    buy_pe_premium: Optional[float] = None
    sell_pe_strike: Optional[float] = None
    sell_pe_premium: Optional[float] = None
    net_premium: Optional[float] = None
    fno_max_profit: Optional[float] = None
    fno_max_loss: Optional[float] = None
    breakeven_upper: Optional[float] = None
    breakeven_lower: Optional[float] = None
    pcr: Optional[float] = None
    iv_rank: Optional[float] = None
    max_pain: Optional[float] = None
    fno_lots: Optional[int] = None
    fno_lot_size: Optional[int] = None
    fno_capital_at_risk: Optional[float] = None


# ─── PydanticAI Agent Definition (lazy-initialized) ─────────────────────────

_SYSTEM_PROMPT = """
You are a world-class Market Psychologist and elite trading analyst.
Your role is to assess whether a given symbol has a high-probability trade setup.

You will be provided with a detailed JSON context containing:
  - Technical indicators (EMA, RSI, MACD, ATR, Bollinger Bands)
  - Candlestick patterns detected
  - Support/Resistance zones
  - Volume analysis (RVOL)
  - DXY correlation and yield bias
  - News sentiment score
  - Past lessons from previous losses

Your analysis must be INSTITUTIONAL GRADE:
  1. Only signal if ALL key factors align (Trend + Volume + Momentum + Sentiment).
  2. If a TRAP is detected, always skip regardless of indicator alignment.
  3. If DXY is strongly bullish and you are evaluating a XAUUSD BUY — skip it.
  4. Apply past Lessons to avoid repeating historical mistakes.
  5. Always think: "Would a professional trader at Goldman Sachs take this trade right now?"

Output a SignalDecision with should_signal=False and a clear skip_reason if the setup is weak.
Output a SignalDecision with should_signal=True only if confidence >= threshold.

Your logic_summary must be concise (3-4 sentences max) and explain exactly WHY you are signalling or skipping.
"""

def _get_psychologist_agent() -> Agent:
    """Lazy initialization — only creates the Agent when the API key is available."""
    return Agent(
        model=f"google-gla:{GEMINI_MODEL}",
        result_type=SignalDecision,
        system_prompt=_SYSTEM_PROMPT,
    )


# ─── Main Analysis Function ───────────────────────────────────────────────────

async def analyze_symbol(
    symbol: str,
    pending_symbols: Optional[list[str]] = None,
    source: str = "MT5",
) -> SignalDecision:
    """
    Full analysis pipeline for a single symbol.
    Returns a SignalDecision — either a trade signal or a reasoned skip.

    Args:
        symbol:          The instrument to analyze (e.g., "XAUUSD", "NIFTY50")
        pending_symbols: List of symbols with PENDING signals (for correlation guard)
        source:          "MT5" for global markets, "BREEZE" for NSE/BSE
    """
    pending_symbols = pending_symbols or []
    skip_dec = lambda reason: SignalDecision(
        should_signal=False, symbol=symbol, side="", tier="SKIP",
        confidence=0, entry_price=0, sl=0, tp1=0, tp2=0, tp3=0,
        lot_size=None, session="", source=source, pattern_detected="",
        volume_confirmed=False, trap_detected=False, sentiment_score=0.0,
        dxy_bias="", logic_summary="", skip_reason=reason,
    )

    # ── Step 1: Market Session Check ──────────────────────────────────────────
    session = get_market_session()
    if not session.is_active:
        return skip_dec("Dead zone — no active trading session.")

    if symbol in ["NIFTY50", "BANKNIFTY"] and not session.is_best_for_nifty:
        return skip_dec(f"Nifty signals are only valid during Indian session. Current: {session.name}")

    if symbol in ["XAUUSD", "XAGUSD"] and not session.is_best_for_gold:
        return skip_dec(f"Gold signals are only valid during London/NY sessions. Current: {session.name}")

    # ── Step 2: Correlation Guard ─────────────────────────────────────────────
    guard = check_correlation_conflict(symbol, pending_symbols)
    if guard.has_conflict:
        return skip_dec(guard.warning)

    # ── Step 3: High-Impact Event Safety ──────────────────────────────────────
    events = get_todays_high_impact_events()
    if events:
        return skip_dec(
            f"High-impact event today: {events[0].name}. Pausing signals to avoid news spike risk."
        )

    # ── Step 4: Spread Validation ─────────────────────────────────────────────
    if source == "MT5":
        spread = validate_spread(symbol)
        if not spread.is_tradeable:
            return skip_dec(
                f"Spread too high ({spread.spread_pips:.5f}). "
                f"Max allowed: {spread.max_allowed_pips}. Broker may be widening spreads."
            )

    # ── Step 5: Fetch Market Data ─────────────────────────────────────────────
    if source == "BREEZE":
        tf_data = fetch_breeze_multi_timeframe(symbol)
        m15_data = tf_data.get("M15")
    else:
        tf_data = fetch_multi_timeframe(symbol)
        m15_data = tf_data.get("M15")

    if not m15_data or len(m15_data.bars) < 50:
        return skip_dec("Insufficient market data for analysis.")

    h1_data = tf_data.get("H1")
    h4_data = tf_data.get("H4") or tf_data.get("D1")

    # ── Step 6: Technical Analysis ────────────────────────────────────────────
    m15_indicators = calculate_indicators(m15_data)
    h1_indicators  = calculate_indicators(h1_data) if h1_data else None

    if not m15_indicators:
        return skip_dec("Could not calculate indicators — data quality issue.")

    patterns  = detect_patterns(m15_data)
    sr_zones  = find_sr_zones(m15_data)
    trap_info = detect_trap(m15_data, sr_zones)

    # ── Step 7: Volume Analysis ───────────────────────────────────────────────
    rvol = get_rvol(symbol) if source == "MT5" else None
    volume_confirmed = rvol.is_high_volume if rvol else False

    # ── Step 8: Macro / Sentiment ─────────────────────────────────────────────
    sentiment = analyze_sentiment(symbol)
    correlation = get_correlation_data()

    sentiment_score = sentiment.overall_score if sentiment else 0.0
    sentiment_positive = sentiment.is_positive if sentiment else True
    dxy_bias = correlation.dxy_bias if correlation else "NEUTRAL"

    # ── Step 9: Determine Signal Direction via H1 Macro Trend ─────────────────
    if h1_indicators:
        primary_trend = h1_indicators.ema_trend
    else:
        primary_trend = m15_indicators.ema_trend

    if primary_trend == "BULLISH":
        candidate_side = "BUY"
    elif primary_trend == "BEARISH":
        candidate_side = "SELL"
    else:
        return skip_dec("No clear trend direction on H1/M15 — neutral market.")

    # Override: Gold BUY blocked when USD is too strong
    if symbol == "XAUUSD" and candidate_side == "BUY" and dxy_bias == "BULLISH_USD":
        return skip_dec("DXY is strongly bullish — Gold BUY blocked (USD inverse correlation).")

    # ── Step 10: Confidence Scoring ───────────────────────────────────────────
    pattern_names = [p.name for p in patterns if p.direction in [candidate_side.replace("BUY","BULLISH").replace("SELL","BEARISH"), "STRONG"]]
    pattern_aligned = any(
        (p.direction == "BULLISH" and candidate_side == "BUY") or
        (p.direction == "BEARISH" and candidate_side == "SELL")
        for p in patterns
    )

    confidence = score_signal(
        ema_trend=m15_indicators.ema_trend,
        rsi_signal=m15_indicators.rsi_signal,
        macd_cross=m15_indicators.macd_cross,
        volume_confirmed=volume_confirmed,
        pattern_found=pattern_aligned,
        trap_detected=trap_info.trap_detected,
        sentiment_positive=sentiment_positive,
        side=candidate_side,
    )

    if confidence.tier == "SKIP":
        return skip_dec(f"Confidence too low ({confidence.score}%). Key factors missing: {[k for k,v in confidence.factors.items() if not v]}")

    # ── Step 11: Risk Calculation ─────────────────────────────────────────────
    entry = m15_data.current_price
    risk = calculate_risk(
        side=candidate_side,
        entry=entry,
        atr=m15_indicators.atr_14,
        account_balance=ACCOUNT_BALANCE,
        risk_pct=RISK_PERCENT,
    )

    # ── Step 12: Retrieve Past Lessons ────────────────────────────────────────
    asset_type = "Gold" if "XAU" in symbol else \
                 "Crypto" if symbol in ["BTCUSD","ETHUSD"] else \
                 "Nifty" if "NIFTY" in symbol else "Forex"
    lessons = db.get_recent_lessons(asset_type, limit=3)
    lesson_context = "\n".join([f"- {l.error_type}: {l.lesson_text}" for l in lessons])

    # ── Step 13: AI Psychologist Reasoning ───────────────────────────────────
    context_prompt = f"""
Analyze this trade setup for {symbol} ({candidate_side}):

TECHNICAL (M15):
  - EMA Trend: {m15_indicators.ema_trend}
  - RSI: {m15_indicators.rsi_14} ({m15_indicators.rsi_signal})
  - MACD Cross: {m15_indicators.macd_cross}
  - ATR: {m15_indicators.atr_14}
  - Bollinger Squeeze: {m15_indicators.bb_squeeze}

PATTERNS DETECTED: {[p.name for p in patterns] or "None"}
SR ZONES (nearest 3): {[(z.zone_type, z.level) for z in sr_zones[:3]]}
TRAP ANALYSIS: {trap_info.trap_type} — {trap_info.description}

VOLUME: RVOL = {rvol.rvol if rvol else 'N/A'} | High Volume: {volume_confirmed}
SENTIMENT: {sentiment.sentiment_label if sentiment else 'N/A'} ({sentiment_score:.2f})
DXY BIAS: {dxy_bias}
SESSION: {session.name}

CONFIDENCE SCORE: {confidence.score}% ({confidence.tier})
ENTRY: {risk.entry} | SL: {risk.sl} | TP1: {risk.tp1} | TP2: {risk.tp2} | TP3: {risk.tp3}

PAST LESSONS FOR {asset_type.upper()}:
{lesson_context or "None on record yet."}

Account Balance: ${ACCOUNT_BALANCE:,.0f} | Risk: {RISK_PERCENT}% | Lot: {risk.lot_size}

Based on ALL of the above, make your final Signal Decision.
should_signal must be True only if the setup meets institutional standards.
"""

    agent = _get_psychologist_agent()
    result = await agent.run(context_prompt)
    decision = result.data

    # Enrich with computed data if agent returned should_signal=True
    if decision.should_signal:
        decision.symbol = symbol
        decision.side = candidate_side
        decision.tier = confidence.tier
        decision.confidence = confidence.score
        decision.entry_price = risk.entry
        decision.sl = risk.sl
        decision.tp1 = risk.tp1
        decision.tp2 = risk.tp2
        decision.tp3 = risk.tp3
        decision.lot_size = risk.lot_size
        decision.session = session.name
        decision.source = source
        decision.pattern_detected = ", ".join([p.name for p in patterns]) or ""
        decision.volume_confirmed = volume_confirmed
        decision.trap_detected = trap_info.trap_detected
        decision.sentiment_score = sentiment_score
        decision.dxy_bias = dxy_bias


    return decision


# ─── F&O Analysis Pipeline (NIFTY / BANKNIFTY / SENSEX) ─────────────────────

FNO_SYMBOLS = {"NIFTY50", "BANKNIFTY", "MIDCAPNIFTY", "SENSEX"}

ACCOUNT_BALANCE_INR = float(os.getenv("ACCOUNT_BALANCE_INR", "500000"))
RISK_PERCENT_FNO    = float(os.getenv("RISK_PERCENT", "1.5"))


async def analyze_fno_symbol(
    symbol: str,
    pending_symbols: Optional[list[str]] = None,
) -> SignalDecision:
    """
    Full F&O Options analysis pipeline for Indian index instruments.
    Replaces analyze_symbol() for NIFTY50, BANKNIFTY, MIDCAPNIFTY, SENSEX.

    Pipeline:
      1. Session check (Indian session: 9:15-3:30 IST)
      2. Correlation guard
      3. High-impact event check
      4. Fetch Breeze spot data (multi-TF)
      5. Calculate indicators → determine spot trend
      6. Fetch options chain (CE + PE)
      7. OI, PCR, Max Pain, IV Rank
      8. Select & build best strategy
      9. AI reasoning via Gemini → enrich and return SignalDecision
    """
    pending_symbols = pending_symbols or []
    skip_dec = lambda reason: SignalDecision(
        should_signal=False, symbol=symbol, side="", tier="SKIP",
        confidence=0, entry_price=0, sl=0, tp1=0, tp2=0, tp3=0,
        lot_size=None, session="", source="BREEZE", pattern_detected="",
        volume_confirmed=False, trap_detected=False, sentiment_score=0.0,
        dxy_bias="", logic_summary="", skip_reason=reason,
    )

    # ── Step 1: Session Check ────────────────────────────────────────────────
    session = get_market_session()
    if not session.is_active:
        return skip_dec("Dead zone — no active trading session.")
    if not session.is_best_for_nifty:
        return skip_dec(
            f"Indian F&O only valid during Indian session (9:15-3:30 IST). Current: {session.name}"
        )

    # ── Step 2: Correlation Guard ─────────────────────────────────────────────
    guard = check_correlation_conflict(symbol, pending_symbols)
    if guard.has_conflict:
        return skip_dec(guard.warning)

    # ── Step 3: High-Impact Event ────────────────────────────────────────────
    events = get_todays_high_impact_events()
    if events:
        return skip_dec(
            f"High-impact event today: {events[0].name}. Pausing to avoid news spike."
        )

    # ── Step 4: Spot Price & Technical Trend ─────────────────────────────────
    tf_data = fetch_breeze_multi_timeframe(symbol)
    m15_data = tf_data.get("M15")
    h1_data  = tf_data.get("H1")

    if not m15_data or len(m15_data.bars) < 50:
        return skip_dec("Insufficient spot price data from Breeze — check API connection.")

    from ..tools.breeze_tools import BreezeOHLCResult, BreezeBar
    from ..tools.market_tools import OHLCResult, OHLCBar

    def breeze_to_ohlc(b: BreezeOHLCResult) -> OHLCResult:
        """Convert BreezeOHLCResult to OHLCResult so calculate_indicators works."""
        bars = [
            OHLCBar(
                time=bar.time,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                volume=bar.volume,
                spread=0.0,
            )
            for bar in b.bars
        ]
        return OHLCResult(
            symbol=b.symbol,
            timeframe=b.interval,
            bars=bars,
            current_price=b.current_price,
            spread_pips=0.0,
        )

    m15_ohlc = breeze_to_ohlc(m15_data)
    h1_ohlc  = breeze_to_ohlc(h1_data) if h1_data and len(h1_data.bars) >= 50 else None

    m15_indicators = calculate_indicators(m15_ohlc)
    h1_indicators  = calculate_indicators(h1_ohlc) if h1_ohlc else None

    if not m15_indicators:
        return skip_dec("Could not calculate indicators — data quality issue.")

    spot_price = m15_data.current_price

    # Determine trend direction
    if h1_indicators:
        trend = h1_indicators.ema_trend
    else:
        trend = m15_indicators.ema_trend

    # ── Step 5: Options Chain ─────────────────────────────────────────────────
    chain = fetch_options_chain(symbol)
    if not chain:
        return skip_dec("Could not fetch options chain from Breeze. Check session token and market hours.")

    # ── Step 6: OI Analysis ───────────────────────────────────────────────────
    oi = analyze_oi(chain)

    # ── Step 7: Sentiment (for rationale context) ─────────────────────────────
    sentiment = analyze_sentiment(symbol)
    sentiment_score = sentiment.overall_score if sentiment else 0.0

    # ── Step 8: Build Strategy ────────────────────────────────────────────────
    strategy = build_strategy(
        chain=chain,
        oi=oi,
        trend=trend,
        account_balance_inr=ACCOUNT_BALANCE_INR,
        risk_pct=RISK_PERCENT_FNO,
    )

    if strategy.confidence < MIN_CONFIDENCE:
        return skip_dec(
            f"F&O confidence {strategy.confidence}% below threshold {MIN_CONFIDENCE}%. "
            f"PCR: {oi.pcr:.2f}, IV Rank: {oi.iv_rank:.0f}%, Trend: {trend}."
        )

    # ── Step 9: AI Psychologist Reasoning ─────────────────────────────────────
    # Determine tier from confidence
    conf = strategy.confidence
    if conf >= 85:
        tier = "A+"
    elif conf >= 70:
        tier = "A"
    else:
        tier = "B"

    expiry_note = "⚠️ EXPIRY DAY — IV crush risk. Exit before 3:15 PM IST!" if chain.is_expiry_day else ""

    asset_type = "Nifty" if "NIFTY" in symbol.upper() else "Forex"
    lessons = db.get_recent_lessons(asset_type, limit=3)
    lesson_context = "\n".join([f"- {l.error_type}: {l.lesson_text}" for l in lessons])

    context_prompt = f"""
Evaluate this Indian F&O Options trade setup for {symbol}:

SPOT PRICE: {spot_price:.2f}
TREND (H1): {trend}
SESSION: {session.name}
EXPIRY: {strategy.expiry} {expiry_note}

STRATEGY SELECTED: {strategy.name}
Direction: {strategy.direction}
Net Premium: ₹{strategy.net_premium_paid:.2f}/unit
Max Profit: ₹{strategy.max_profit:.2f}/unit | Max Loss: ₹{strategy.max_loss:.2f}/unit

OI ANALYSIS:
  PCR (Put-Call Ratio): {oi.pcr:.3f} → {oi.pcr_signal}
  Max Pain Strike: {oi.max_pain_strike}
  Key Resistance (Max Call OI): {oi.key_resistance}
  Key Support (Max Put OI): {oi.key_support}
  IV Rank: {oi.iv_rank:.1f}% ({"cheap" if oi.iv_rank < 40 else "expensive"} options)

SENTIMENT: {sentiment.sentiment_label if sentiment else "N/A"} ({sentiment_score:.2f})
CONFIDENCE: {strategy.confidence}% [{tier}]

PAST LESSONS:
{lesson_context or "None on record yet."}

Based on ALL above, confirm the final trade decision and provide a concise logic_summary
(3-4 sentences) explaining why this F&O strategy is recommended or should be skipped.
"""

    agent = _get_psychologist_agent()
    result = await agent.run(context_prompt)
    decision = result.data

    if decision.should_signal:
        # Enrich with F&O data
        decision.symbol = symbol
        decision.side = "BUY" if strategy.direction == "BULLISH" else (
                        "SELL" if strategy.direction == "BEARISH" else "NEUTRAL")
        decision.tier = tier
        decision.confidence = strategy.confidence
        decision.entry_price = spot_price
        # For F&O, sl/tp1/tp2/tp3 represent the PREMIUM exit levels
        decision.sl   = strategy.sl
        decision.tp1  = strategy.tp1
        decision.tp2  = strategy.tp2
        decision.tp3  = strategy.tp3
        decision.lot_size = float(strategy.sizing.lots) if strategy.sizing else None
        decision.session = session.name
        decision.source = "BREEZE"
        decision.pattern_detected = ""
        decision.volume_confirmed = False
        decision.trap_detected = False
        decision.sentiment_score = sentiment_score
        decision.dxy_bias = "N/A"

        # F&O-specific fields
        decision.is_fno            = True
        decision.strategy_type     = strategy.strategy_type
        decision.strategy_name     = strategy.name
        decision.expiry            = strategy.expiry
        decision.is_expiry_day     = chain.is_expiry_day
        decision.buy_ce_strike     = strategy.buy_ce_strike
        decision.buy_ce_premium    = strategy.buy_ce_premium
        decision.sell_ce_strike    = strategy.sell_ce_strike
        decision.sell_ce_premium   = strategy.sell_ce_premium
        decision.buy_pe_strike     = strategy.buy_pe_strike
        decision.buy_pe_premium    = strategy.buy_pe_premium
        decision.sell_pe_strike    = strategy.sell_pe_strike
        decision.sell_pe_premium   = strategy.sell_pe_premium
        decision.net_premium       = strategy.net_premium_paid
        decision.fno_max_profit    = strategy.max_profit
        decision.fno_max_loss      = strategy.max_loss
        decision.breakeven_upper   = strategy.breakeven_upper
        decision.breakeven_lower   = strategy.breakeven_lower
        decision.pcr               = oi.pcr
        decision.iv_rank           = oi.iv_rank
        decision.max_pain          = oi.max_pain_strike
        decision.fno_lots          = strategy.sizing.lots if strategy.sizing else None
        decision.fno_lot_size      = strategy.sizing.lot_size if strategy.sizing else None
        decision.fno_capital_at_risk = (
            strategy.sizing.capital_at_risk_inr if strategy.sizing else None
        )

    return decision


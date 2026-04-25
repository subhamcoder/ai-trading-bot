"""
breeze_fno_tools.py — Indian F&O (Futures & Options) Analysis Engine.

Supports NIFTY50 (Tue expiry), SENSEX (Thu expiry),
BANKNIFTY and MIDCAPNIFTY (monthly expiry).

Features:
  - Options chain fetching with OI, LTP, IV
  - PCR (Put-Call Ratio) calculation
  - Max Pain computation
  - IV Rank / IV Percentile (cheap vs expensive)
  - 6 strategy recommenders based on market conditions
  - Expiry-day volatility amplifier (IV spikes on expiry)
  - Lot size calculator with 1-2% risk management
  - TP/SL for every strategy
"""
from __future__ import annotations

import os
import math
import logging
from datetime import datetime, date, timedelta, timezone
from typing import Optional

from pydantic import BaseModel

log = logging.getLogger("trading_bot")

# ─── Lot Configuration (NSE standard lot sizes) ───────────────────────────────
LOT_SIZES: dict[str, int] = {
    "NIFTY50":     50,
    "NIFTY":       50,
    "BANKNIFTY":   15,
    "CNXBAN":      15,
    "MIDCAPNIFTY": 75,
    "SENSEX":      10,
}

TICK_SIZE: dict[str, float] = {
    "NIFTY50":     0.05,
    "BANKNIFTY":   0.05,
    "MIDCAPNIFTY": 0.05,
    "SENSEX":      0.05,
}


# ─── Expiry Calendar ──────────────────────────────────────────────────────────
# Weekly: NIFTY → Thursday (changed from Tue in 2024), SENSEX → Friday
# We use configurable weekly days and monthly calculation as a fallback.

WEEKLY_EXPIRY_DAY: dict[str, int] = {
    # Python weekday: Mon=0 … Sun=6
    "NIFTY50":   3,   # Thursday (NSE shifted from Tue to Thu in 2024)
    "SENSEX":    4,   # Friday (BSE)
}

MONTHLY_SYMBOLS = {"BANKNIFTY", "MIDCAPNIFTY", "CNXBAN"}


def get_next_expiry(symbol: str) -> date:
    """
    Calculate the next expiry date for a given symbol.
    - NIFTY50  → next Thursday (weekly)
    - SENSEX   → next Friday (weekly)
    - BANKNIFTY / MIDCAPNIFTY → last Thursday of the current month

    Falls back to fetching from Breeze if available.
    """
    today = date.today()
    sym_upper = symbol.upper()

    # Try Breeze API first
    breeze_expiry = _get_expiry_from_breeze(symbol)
    if breeze_expiry:
        return breeze_expiry

    # Monthly expiry (last Thursday of the month)
    if sym_upper in MONTHLY_SYMBOLS or "BANKNIFTY" in sym_upper:
        return _last_thursday_of_month(today)

    # Weekly expiry
    target_weekday = WEEKLY_EXPIRY_DAY.get(sym_upper, 3)  # default Thursday
    days_ahead = (target_weekday - today.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7  # If today is expiry, use next week's
    return today + timedelta(days=days_ahead)


def _last_thursday_of_month(ref: date) -> date:
    """Return the last Thursday of ref's month. If already passed, use next month."""
    # Find last Thursday this month
    next_month = date(ref.year + (ref.month // 12), (ref.month % 12) + 1, 1)
    last_day = next_month - timedelta(days=1)
    offset = (last_day.weekday() - 3) % 7  # days back to Thursday
    candidate = last_day - timedelta(days=offset)
    if candidate <= ref:
        # Already expired — use next month
        next_ref = date(ref.year + (ref.month // 12), (ref.month % 12) + 1, 1)
        return _last_thursday_of_month(next_ref)
    return candidate


def _get_expiry_from_breeze(symbol: str) -> Optional[date]:
    """Attempt to fetch the nearest expiry from Breeze API."""
    try:
        from .breeze_tools import get_breeze_client, BREEZE_SYMBOLS
        client = get_breeze_client()
        if not client:
            return None
        sym_info = BREEZE_SYMBOLS.get(symbol.upper())
        if not sym_info:
            return None
        resp = client.get_option_chain_quotes(
            stock_code=sym_info["stock_code"],
            exchange_code=sym_info.get("fno_exchange", "NFO"),
            product_type="options",
            expiry_date="",
            right="call",
            strike_price="",
        )
        data = resp.get("Success", [])
        if data and isinstance(data, list):
            dates = sorted(set(
                datetime.strptime(d["expiry_date"], "%Y-%m-%dT%H:%M:%S.000Z").date()
                for d in data
                if "expiry_date" in d
            ))
            today = date.today()
            future_dates = [d for d in dates if d >= today]
            return future_dates[0] if future_dates else None
    except Exception:
        return None


def is_expiry_day(symbol: str) -> bool:
    """Return True if today is the expiry day for this symbol."""
    return get_next_expiry(symbol) == date.today()


# ─── Pydantic Models ──────────────────────────────────────────────────────────

class OptionRow(BaseModel):
    strike: float
    right: str              # "CE" or "PE"
    ltp: float              # Last Traded Price
    oi: int                 # Open Interest
    oi_change: int          # OI change vs prev session
    iv: float               # Implied Volatility (%)
    bid: float
    ask: float
    volume: int


class OptionsChain(BaseModel):
    symbol: str
    expiry: str             # "YYYY-MM-DD"
    spot_price: float
    atm_strike: float
    calls: list[OptionRow]
    puts: list[OptionRow]
    total_call_oi: int
    total_put_oi: int
    is_expiry_day: bool


class OIAnalysis(BaseModel):
    pcr: float              # Put Call Ratio (OI basis). > 1.2 = bullish, < 0.8 = bearish
    pcr_signal: str         # "BULLISH" / "BEARISH" / "NEUTRAL"
    max_pain_strike: float  # Strike where max buyer loss occurs (= where MMs want price)
    key_resistance: float   # Strike with highest Call OI (market cap)
    key_support: float      # Strike with highest Put OI (floor)
    iv_rank: float          # 0-100: how expensive options are vs past year
    iv_percentile: float    # % of days with IV lower than today
    is_expiry_day: bool
    expiry_volatility_warning: bool  # True on expiry day — IV crushes after event


class FNOLotSizing(BaseModel):
    lots: int
    lot_size: int
    total_contracts: int    # lots × lot_size
    capital_at_risk_inr: float
    max_loss_inr: float
    max_profit_inr: float
    breakeven_ce: Optional[float]
    breakeven_pe: Optional[float]


class FNOStrategy(BaseModel):
    name: str               # e.g., "Bull Call Spread", "Long Call", "Iron Condor"
    strategy_type: str      # "LONG_CALL" / "LONG_PUT" / "BULL_CALL_SPREAD" / "BEAR_PUT_SPREAD" / "IRON_CONDOR" / "LONG_STRADDLE" / "LONG_STRANGLE"
    direction: str          # "BULLISH" / "BEARISH" / "NEUTRAL"
    expiry: str
    is_expiry_day: bool

    # Legs
    buy_ce_strike: Optional[float] = None
    buy_ce_premium: Optional[float] = None
    sell_ce_strike: Optional[float] = None
    sell_ce_premium: Optional[float] = None

    buy_pe_strike: Optional[float] = None
    buy_pe_premium: Optional[float] = None
    sell_pe_strike: Optional[float] = None
    sell_pe_premium: Optional[float] = None

    # Risk reward
    net_premium_paid: float     # Total cost (debit) or credit received
    max_profit: float           # In points (multiply by lot_size for INR)
    max_loss: float             # In points (always positive)
    tp1: float                  # Target 1 (50% of max profit)
    tp2: float                  # Target 2 (75% of max profit)
    tp3: float                  # Target 3 (max profit zone)
    sl: float                   # Stop Loss in premium points

    breakeven_upper: Optional[float] = None
    breakeven_lower: Optional[float] = None

    # Suggested lot sizing
    sizing: Optional[FNOLotSizing] = None

    # AI context
    rationale: str
    confidence: int             # 0-100


# ─── ATM Strike Helper ────────────────────────────────────────────────────────

def get_atm_strike(spot_price: float, symbol: str) -> float:
    """Round spot price to nearest valid strike for the given index."""
    intervals = {
        "NIFTY50": 50,
        "BANKNIFTY": 100,
        "MIDCAPNIFTY": 25,
        "SENSEX": 100,
    }
    interval = intervals.get(symbol.upper().replace("CNXBAN", "BANKNIFTY"), 50)
    return round(round(spot_price / interval) * interval, 2)


# ─── Options Chain Fetcher ────────────────────────────────────────────────────

def fetch_options_chain(symbol: str, expiry: Optional[date] = None) -> Optional[OptionsChain]:
    """
    Fetch full options chain from Breeze API.
    Returns parsed OptionsChain or None if unavailable.
    """
    try:
        from .breeze_tools import get_breeze_client, BREEZE_SYMBOLS
        client = get_breeze_client()
        if not client:
            log.warning(f"Breeze not connected — cannot fetch options chain for {symbol}")
            return None

        sym_info = BREEZE_SYMBOLS.get(symbol.upper())
        if not sym_info:
            log.warning(f"Symbol {symbol} not in BREEZE_SYMBOLS mapping")
            return None

        if expiry is None:
            expiry = get_next_expiry(symbol)
        expiry_str = expiry.strftime("%Y-%m-%dT07:00:00.000Z")

        calls_raw, puts_raw = [], []
        for right, target in [("call", calls_raw), ("put", puts_raw)]:
            resp = client.get_option_chain_quotes(
                stock_code=sym_info["stock_code"],
                exchange_code=sym_info.get("fno_exchange", "NFO"),
                product_type="options",
                expiry_date=expiry_str,
                right=right,
                strike_price="",
            )
            rows = resp.get("Success", [])
            if isinstance(rows, list):
                target.extend(rows)

        if not calls_raw and not puts_raw:
            log.warning(f"Breeze options chain empty for {symbol}")
            return None

        # Fetch spot price
        spot = _get_spot_price(symbol, sym_info, client)
        atm = get_atm_strike(spot, symbol)

        def parse_rows(rows: list, right: str) -> list[OptionRow]:
            result = []
            for r in rows:
                try:
                    result.append(OptionRow(
                        strike=float(r.get("strike_price", 0)),
                        right=right,
                        ltp=float(r.get("ltp", 0) or 0),
                        oi=int(r.get("open_interest", 0) or 0),
                        oi_change=int(r.get("oi_change", 0) or 0),
                        iv=float(r.get("implied_volatility", 0) or 0),
                        bid=float(r.get("best_bid_price", 0) or 0),
                        ask=float(r.get("best_offer_price", 0) or 0),
                        volume=int(r.get("total_quantity_traded", 0) or 0),
                    ))
                except (ValueError, TypeError):
                    continue
            return sorted(result, key=lambda x: x.strike)

        calls = parse_rows(calls_raw, "CE")
        puts  = parse_rows(puts_raw,  "PE")

        return OptionsChain(
            symbol=symbol,
            expiry=expiry.strftime("%Y-%m-%d"),
            spot_price=spot,
            atm_strike=atm,
            calls=calls,
            puts=puts,
            total_call_oi=sum(c.oi for c in calls),
            total_put_oi=sum(p.oi for p in puts),
            is_expiry_day=is_expiry_day(symbol),
        )

    except Exception as e:
        log.error(f"Error fetching options chain for {symbol}: {e}")
        return None


def _get_spot_price(symbol: str, sym_info: dict, client) -> float:
    """Fetch current spot/cash price from Breeze."""
    try:
        resp = client.get_quotes(
            stock_code=sym_info["stock_code"],
            exchange_code=sym_info["exchange_code"],
            product_type="cash",
            right="others",
            strike_price="0",
        )
        data = resp.get("Success", [])
        if data:
            return float(data[0].get("ltp", 0) or data[0].get("last_trade_price", 0))
    except Exception:
        pass
    return 0.0


# ─── OI Analysis ─────────────────────────────────────────────────────────────

def analyze_oi(chain: OptionsChain, iv_history: Optional[list[float]] = None) -> OIAnalysis:
    """
    Derive institutional signals from Open Interest data.
    PCR > 1.2 = institutions writing puts = bullish (market expected to hold).
    Max Pain = strike with maximum combined OI (MMs pin price here on expiry).
    """
    total_call_oi = chain.total_call_oi or 1
    total_put_oi  = chain.total_put_oi  or 1
    pcr           = round(total_put_oi / total_call_oi, 3)

    pcr_signal = "NEUTRAL"
    if pcr > 1.2:
        pcr_signal = "BULLISH"
    elif pcr < 0.8:
        pcr_signal = "BEARISH"

    # Max Pain: strike where total (ITM call + ITM put) OI is maximised for sellers
    pain_map: dict[float, float] = {}
    for call in chain.calls:
        for put in chain.puts:
            if call.strike == put.strike:
                strike = call.strike
                # ITM call pain
                call_pain = sum(
                    c.oi * max(0, c.strike - strike) for c in chain.calls if c.strike < strike
                )
                put_pain = sum(
                    p.oi * max(0, strike - p.strike) for p in chain.puts if p.strike > strike
                )
                pain_map[strike] = call_pain + put_pain

    max_pain_strike = min(pain_map, key=pain_map.get) if pain_map else chain.atm_strike

    # Key S/R from OI concentration
    sorted_calls = sorted(chain.calls, key=lambda c: c.oi, reverse=True)
    sorted_puts  = sorted(chain.puts,  key=lambda p: p.oi, reverse=True)
    key_resistance = sorted_calls[0].strike if sorted_calls else chain.atm_strike
    key_support    = sorted_puts[0].strike  if sorted_puts  else chain.atm_strike

    # IV Rank (simple version using ATM IV vs historical avg)
    atm_iv = _get_atm_iv(chain)
    iv_rank = 50.0  # default neutral
    if iv_history and len(iv_history) > 10:
        iv_min = min(iv_history)
        iv_max = max(iv_history)
        if iv_max > iv_min:
            iv_rank = round((atm_iv - iv_min) / (iv_max - iv_min) * 100, 1)
        below_count = sum(1 for v in iv_history if v < atm_iv)
        iv_percentile = round(below_count / len(iv_history) * 100, 1)
    else:
        iv_percentile = 50.0

    return OIAnalysis(
        pcr=pcr,
        pcr_signal=pcr_signal,
        max_pain_strike=max_pain_strike,
        key_resistance=key_resistance,
        key_support=key_support,
        iv_rank=iv_rank,
        iv_percentile=iv_percentile,
        is_expiry_day=chain.is_expiry_day,
        expiry_volatility_warning=chain.is_expiry_day,
    )


def _get_atm_iv(chain: OptionsChain) -> float:
    """Get the average IV of the ATM CE and ATM PE."""
    atm = chain.atm_strike
    atm_call = next((c for c in chain.calls if c.strike == atm), None)
    atm_put  = next((p for p in chain.puts  if p.strike == atm), None)
    ivs = [x.iv for x in [atm_call, atm_put] if x and x.iv > 0]
    return round(sum(ivs) / len(ivs), 2) if ivs else 15.0


# ─── Premium Helper ──────────────────────────────────────────────────────────

def _get_premium(rows: list[OptionRow], strike: float) -> float:
    """Get LTP for a specific strike. Returns 0 if not found."""
    row = next((r for r in rows if r.strike == strike), None)
    return row.ltp if row else 0.0


def _round_strike(value: float, symbol: str) -> float:
    intervals = {"NIFTY50": 50, "BANKNIFTY": 100, "MIDCAPNIFTY": 25, "SENSEX": 100}
    iv = intervals.get(symbol.upper(), 50)
    return round(round(value / iv) * iv, 2)


# ─── Strategy Builder ─────────────────────────────────────────────────────────

def build_strategy(
    chain: OptionsChain,
    oi: OIAnalysis,
    trend: str,
    account_balance_inr: float = 500_000,
    risk_pct: float = 1.5,
) -> FNOStrategy:
    """
    Recommend and build the best F&O strategy based on market conditions.

    Decision logic:
    ┌─────────────────────────────────────────────────────────────────┐
    │  Trend    │  IV Rank   │  PCR Signal  │  Strategy              │
    ├───────────┼────────────┼──────────────┼────────────────────────┤
    │  BULLISH  │  Low (<35) │  BULLISH     │  Long Call (cheap IV)  │
    │  BULLISH  │  High(>65) │  BULLISH     │  Bull Call Spread      │
    │  BEARISH  │  Low (<35) │  BEARISH     │  Long Put (cheap IV)   │
    │  BEARISH  │  High(>65) │  BEARISH     │  Bear Put Spread       │
    │  NEUTRAL  │  High(>65) │  NEUTRAL     │  Iron Condor           │
    │  NEUTRAL  │  Low (<35) │  NEUTRAL     │  Long Straddle         │
    │  EXPIRY   │  Any       │  Any         │  Long Call/Put ATM     │
    └─────────────────────────────────────────────────────────────────┘
    """
    atm   = chain.atm_strike
    sym   = chain.symbol
    expiry_str = chain.expiry
    exp_day = chain.is_expiry_day
    iv_rank = oi.iv_rank

    # ── Expiry Day Special Logic ──────────────────────────────────────────────
    # On expiry, time value collapses. Only directional plays make sense.
    if exp_day:
        if trend == "BULLISH":
            return _long_call(chain, atm, expiry_str, oi, account_balance_inr, risk_pct,
                              extra_note="⚠️ EXPIRY DAY: Buy ATM Call for directional play. Time decay is extreme — exit within 1-2 hours.")
        elif trend == "BEARISH":
            return _long_put(chain, atm, expiry_str, oi, account_balance_inr, risk_pct,
                             extra_note="⚠️ EXPIRY DAY: Buy ATM Put for directional play. Time decay is extreme — exit within 1-2 hours.")
        else:
            return _long_straddle(chain, atm, expiry_str, oi, account_balance_inr, risk_pct,
                                  extra_note="⚠️ EXPIRY DAY: Straddle for volatility spike around settlement. Very short hold.")

    # ── Normal Day Logic ──────────────────────────────────────────────────────
    if trend == "BULLISH":
        if iv_rank < 35:
            return _long_call(chain, atm, expiry_str, oi, account_balance_inr, risk_pct)
        else:
            return _bull_call_spread(chain, atm, sym, expiry_str, oi, account_balance_inr, risk_pct)

    elif trend == "BEARISH":
        if iv_rank < 35:
            return _long_put(chain, atm, expiry_str, oi, account_balance_inr, risk_pct)
        else:
            return _bear_put_spread(chain, atm, sym, expiry_str, oi, account_balance_inr, risk_pct)

    else:  # NEUTRAL
        if iv_rank > 60:
            return _iron_condor(chain, atm, sym, expiry_str, oi, account_balance_inr, risk_pct)
        else:
            return _long_straddle(chain, atm, expiry_str, oi, account_balance_inr, risk_pct)


# ─── Individual Strategy Builders ────────────────────────────────────────────

def _lot_size_for_symbol(symbol: str) -> int:
    for key, val in LOT_SIZES.items():
        if key in symbol.upper():
            return val
    return 50


def _calc_sizing(
    symbol: str,
    max_loss_pts: float,
    max_profit_pts: float,
    net_premium: float,
    account_inr: float,
    risk_pct: float,
    breakeven_ce: Optional[float] = None,
    breakeven_pe: Optional[float] = None,
) -> FNOLotSizing:
    lot_sz = _lot_size_for_symbol(symbol)
    risk_inr = account_inr * (risk_pct / 100)
    cost_per_lot = net_premium * lot_sz
    lots = max(1, int(risk_inr / cost_per_lot)) if cost_per_lot > 0 else 1
    return FNOLotSizing(
        lots=lots,
        lot_size=lot_sz,
        total_contracts=lots * lot_sz,
        capital_at_risk_inr=round(risk_inr, 2),
        max_loss_inr=round(max_loss_pts * lot_sz * lots, 2),
        max_profit_inr=round(max_profit_pts * lot_sz * lots, 2),
        breakeven_ce=breakeven_ce,
        breakeven_pe=breakeven_pe,
    )


def _confidence_from_oi(oi: OIAnalysis, trend: str) -> int:
    score = 50
    if oi.pcr_signal == "BULLISH" and trend == "BULLISH":
        score += 20
    elif oi.pcr_signal == "BEARISH" and trend == "BEARISH":
        score += 20
    if 30 < oi.iv_rank < 70:
        score += 10
    if not oi.is_expiry_day:
        score += 10
    return min(score, 90)


# ── 1. Long Call ──────────────────────────────────────────────────────────────
def _long_call(chain, atm, expiry_str, oi, account_inr, risk_pct, extra_note=""):
    premium = _get_premium(chain.calls, atm) or 80.0
    sl_pts      = round(premium * 0.40, 2)       # SL: lose max 40% of premium
    tp1_pts     = round(premium * 0.50, 2)        # TP1: +50%
    tp2_pts     = round(premium * 1.00, 2)        # TP2: double the money
    tp3_pts     = round(premium * 1.80, 2)        # TP3: 180% gain
    max_loss    = premium
    max_profit  = premium * 5                     # Theoretical max for directional
    breakeven   = round(atm + premium, 2)

    note = extra_note or (
        f"Low IV (rank {oi.iv_rank:.0f}%) — options are cheap. Buying Call for directional move. "
        f"PCR: {oi.pcr:.2f}. Max Pain: {oi.max_pain_strike}."
    )

    return FNOStrategy(
        name="Long Call",
        strategy_type="LONG_CALL",
        direction="BULLISH",
        expiry=expiry_str,
        is_expiry_day=chain.is_expiry_day,
        buy_ce_strike=atm,
        buy_ce_premium=premium,
        net_premium_paid=premium,
        max_profit=max_profit,
        max_loss=max_loss,
        tp1=round(premium + tp1_pts, 2),
        tp2=round(premium + tp2_pts, 2),
        tp3=round(premium + tp3_pts, 2),
        sl=round(premium - sl_pts, 2),
        breakeven_upper=breakeven,
        sizing=_calc_sizing(chain.symbol, max_loss, max_profit, premium,
                            account_inr, risk_pct, breakeven_ce=breakeven),
        rationale=note,
        confidence=_confidence_from_oi(oi, "BULLISH"),
    )


# ── 2. Long Put ───────────────────────────────────────────────────────────────
def _long_put(chain, atm, expiry_str, oi, account_inr, risk_pct, extra_note=""):
    premium = _get_premium(chain.puts, atm) or 80.0
    sl_pts      = round(premium * 0.40, 2)
    max_loss    = premium
    max_profit  = premium * 5
    breakeven   = round(atm - premium, 2)

    note = extra_note or (
        f"Low IV (rank {oi.iv_rank:.0f}%) — cheap Puts. Bearish directional play. "
        f"PCR: {oi.pcr:.2f}. Key Support: {oi.key_support}."
    )

    return FNOStrategy(
        name="Long Put",
        strategy_type="LONG_PUT",
        direction="BEARISH",
        expiry=expiry_str,
        is_expiry_day=chain.is_expiry_day,
        buy_pe_strike=atm,
        buy_pe_premium=premium,
        net_premium_paid=premium,
        max_profit=max_profit,
        max_loss=max_loss,
        tp1=round(premium * 1.50, 2),
        tp2=round(premium * 2.00, 2),
        tp3=round(premium * 2.80, 2),
        sl=round(premium - sl_pts, 2),
        breakeven_lower=breakeven,
        sizing=_calc_sizing(chain.symbol, max_loss, max_profit, premium,
                            account_inr, risk_pct, breakeven_pe=breakeven),
        rationale=note,
        confidence=_confidence_from_oi(oi, "BEARISH"),
    )


# ── 3. Bull Call Spread ───────────────────────────────────────────────────────
def _bull_call_spread(chain, atm, sym, expiry_str, oi, account_inr, risk_pct):
    buy_strike  = atm
    sell_strike = _round_strike(atm + (100 if "BANK" in sym.upper() else 50), sym)
    buy_prem    = _get_premium(chain.calls, buy_strike)  or 100.0
    sell_prem   = _get_premium(chain.calls, sell_strike) or 50.0
    net_debit   = round(buy_prem - sell_prem, 2)
    max_profit  = round((sell_strike - buy_strike) - net_debit, 2)
    max_loss    = net_debit
    bep         = round(buy_strike + net_debit, 2)
    sl          = round(net_debit * 0.50, 2)    # Exit if net debit halves

    return FNOStrategy(
        name="Bull Call Spread",
        strategy_type="BULL_CALL_SPREAD",
        direction="BULLISH",
        expiry=expiry_str,
        is_expiry_day=chain.is_expiry_day,
        buy_ce_strike=buy_strike,
        buy_ce_premium=buy_prem,
        sell_ce_strike=sell_strike,
        sell_ce_premium=sell_prem,
        net_premium_paid=net_debit,
        max_profit=max_profit,
        max_loss=max_loss,
        tp1=round(net_debit + max_profit * 0.50, 2),
        tp2=round(net_debit + max_profit * 0.75, 2),
        tp3=round(net_debit + max_profit, 2),
        sl=sl,
        breakeven_upper=bep,
        sizing=_calc_sizing(sym, max_loss, max_profit, net_debit,
                            account_inr, risk_pct, breakeven_ce=bep),
        rationale=(
            f"High IV (rank {oi.iv_rank:.0f}%) — buying outright call is expensive. "
            f"Spreading reduces cost. Buy {buy_strike}CE, Sell {sell_strike}CE. "
            f"Net cost: ₹{net_debit}/unit. Breakeven: {bep}. Key Resistance: {oi.key_resistance}."
        ),
        confidence=_confidence_from_oi(oi, "BULLISH"),
    )


# ── 4. Bear Put Spread ────────────────────────────────────────────────────────
def _bear_put_spread(chain, atm, sym, expiry_str, oi, account_inr, risk_pct):
    buy_strike  = atm
    sell_strike = _round_strike(atm - (100 if "BANK" in sym.upper() else 50), sym)
    buy_prem    = _get_premium(chain.puts, buy_strike)  or 100.0
    sell_prem   = _get_premium(chain.puts, sell_strike) or 50.0
    net_debit   = round(buy_prem - sell_prem, 2)
    max_profit  = round((buy_strike - sell_strike) - net_debit, 2)
    max_loss    = net_debit
    bep         = round(buy_strike - net_debit, 2)
    sl          = round(net_debit * 0.50, 2)

    return FNOStrategy(
        name="Bear Put Spread",
        strategy_type="BEAR_PUT_SPREAD",
        direction="BEARISH",
        expiry=expiry_str,
        is_expiry_day=chain.is_expiry_day,
        buy_pe_strike=buy_strike,
        buy_pe_premium=buy_prem,
        sell_pe_strike=sell_strike,
        sell_pe_premium=sell_prem,
        net_premium_paid=net_debit,
        max_profit=max_profit,
        max_loss=max_loss,
        tp1=round(net_debit + max_profit * 0.50, 2),
        tp2=round(net_debit + max_profit * 0.75, 2),
        tp3=round(net_debit + max_profit, 2),
        sl=sl,
        breakeven_lower=bep,
        sizing=_calc_sizing(sym, max_loss, max_profit, net_debit,
                            account_inr, risk_pct, breakeven_pe=bep),
        rationale=(
            f"High IV (rank {oi.iv_rank:.0f}%) — spreading reduces cost. "
            f"Buy {buy_strike}PE, Sell {sell_strike}PE. Net cost: ₹{net_debit}/unit. "
            f"Breakeven: {bep}. Key Support: {oi.key_support}."
        ),
        confidence=_confidence_from_oi(oi, "BEARISH"),
    )


# ── 5. Iron Condor ────────────────────────────────────────────────────────────
def _iron_condor(chain, atm, sym, expiry_str, oi, account_inr, risk_pct):
    gap = 100 if "BANK" in sym.upper() else 50
    sell_ce = _round_strike(atm + gap, sym)
    buy_ce  = _round_strike(atm + gap * 2, sym)
    sell_pe = _round_strike(atm - gap, sym)
    buy_pe  = _round_strike(atm - gap * 2, sym)

    sc_prem = _get_premium(chain.calls, sell_ce) or 60.0
    bc_prem = _get_premium(chain.calls, buy_ce)  or 25.0
    sp_prem = _get_premium(chain.puts,  sell_pe) or 60.0
    bp_prem = _get_premium(chain.puts,  buy_pe)  or 25.0

    net_credit  = round((sc_prem - bc_prem) + (sp_prem - bp_prem), 2)
    max_profit  = net_credit
    max_loss    = round(gap - net_credit, 2)
    sl          = round(net_credit * 1.5, 2)    # Exit if net credit 1.5x gone
    bep_upper   = round(sell_ce + net_credit, 2)
    bep_lower   = round(sell_pe - net_credit, 2)

    return FNOStrategy(
        name="Iron Condor",
        strategy_type="IRON_CONDOR",
        direction="NEUTRAL",
        expiry=expiry_str,
        is_expiry_day=chain.is_expiry_day,
        buy_ce_strike=buy_ce,
        buy_ce_premium=bc_prem,
        sell_ce_strike=sell_ce,
        sell_ce_premium=sc_prem,
        buy_pe_strike=buy_pe,
        buy_pe_premium=bp_prem,
        sell_pe_strike=sell_pe,
        sell_pe_premium=sp_prem,
        net_premium_paid=-net_credit,   # Negative = credit received
        max_profit=max_profit,
        max_loss=max_loss,
        tp1=round(max_profit * 0.50, 2),
        tp2=round(max_profit * 0.75, 2),
        tp3=max_profit,
        sl=sl,
        breakeven_upper=bep_upper,
        breakeven_lower=bep_lower,
        sizing=_calc_sizing(sym, max_loss, max_profit, abs(net_credit),
                            account_inr, risk_pct,
                            breakeven_ce=bep_upper, breakeven_pe=bep_lower),
        rationale=(
            f"High IV (rank {oi.iv_rank:.0f}%) + neutral market. "
            f"Collecting credit of ₹{net_credit}/unit between {sell_pe}-{sell_ce}. "
            f"Profit zone: {bep_lower} to {bep_upper}. PCR: {oi.pcr:.2f}."
        ),
        confidence=55,  # Condors always carry higher uncertainty
    )


# ── 6. Long Straddle ─────────────────────────────────────────────────────────
def _long_straddle(chain, atm, expiry_str, oi, account_inr, risk_pct, extra_note=""):
    call_prem = _get_premium(chain.calls, atm) or 80.0
    put_prem  = _get_premium(chain.puts,  atm) or 80.0
    net_debit = round(call_prem + put_prem, 2)
    max_loss  = net_debit
    bep_upper = round(atm + net_debit, 2)
    bep_lower = round(atm - net_debit, 2)
    sl        = round(net_debit * 0.30, 2)

    note = extra_note or (
        f"Low IV (rank {oi.iv_rank:.0f}%) — cheap to buy both sides. "
        f"Expecting big move but direction unclear. PCR: {oi.pcr:.2f}."
    )

    return FNOStrategy(
        name="Long Straddle",
        strategy_type="LONG_STRADDLE",
        direction="NEUTRAL",
        expiry=expiry_str,
        is_expiry_day=chain.is_expiry_day,
        buy_ce_strike=atm,
        buy_ce_premium=call_prem,
        buy_pe_strike=atm,
        buy_pe_premium=put_prem,
        net_premium_paid=net_debit,
        max_profit=net_debit * 4,   # 4x is typical straddle target
        max_loss=max_loss,
        tp1=round(net_debit * 1.30, 2),
        tp2=round(net_debit * 1.80, 2),
        tp3=round(net_debit * 3.00, 2),
        sl=sl,
        breakeven_upper=bep_upper,
        breakeven_lower=bep_lower,
        sizing=_calc_sizing(chain.symbol, max_loss, net_debit * 4, net_debit,
                            account_inr, risk_pct,
                            breakeven_ce=bep_upper, breakeven_pe=bep_lower),
        rationale=note,
        confidence=_confidence_from_oi(oi, "NEUTRAL"),
    )

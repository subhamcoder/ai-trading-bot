"""
telegram_notifier.py — Premium Telegram Signal Formatter & Delivery.

Sends:
  - Premium trade signal alerts (A+ / A / B tier format)
  - Real-time Win/Loss follow-up notifications
  - Daily Performance Digest
  - Interactive "Ask the Analyst" responses
"""
import os
from typing import Optional
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode

from .agents.psychologist_agent import SignalDecision
from .database.db_manager import db


# ─── Bot Setup ────────────────────────────────────────────────────────────────

def get_bot() -> Bot:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    return Bot(token=token)

CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# ─── Tier Visual Mappings ─────────────────────────────────────────────────────

TIER_EMOJI = {
    "A+": "🟢🔥",
    "A":  "🟢",
    "B":  "🟡",
}
SIDE_EMOJI = {"BUY": "📈 LONG", "SELL": "📉 SHORT"}


# ─── Signal Formatter ─────────────────────────────────────────────────────────

def format_signal(decision: SignalDecision, signal_id: int) -> str:
    """
    Build a professional, premium Telegram signal message.
    Uses HTML formatting for headers, bold fields, and visual separator lines.
    """
    tier_badge = TIER_EMOJI.get(decision.tier, "⚪")
    side_badge = SIDE_EMOJI.get(decision.side, decision.side)

    # Elite analysis flags line
    flags = []
    if decision.volume_confirmed: flags.append("📊 Volume ✅")
    if decision.pattern_detected:  flags.append(f"🕯️ {decision.pattern_detected}")
    if decision.dxy_bias and decision.dxy_bias != "NEUTRAL": flags.append(f"💵 DXY: {decision.dxy_bias}")
    sentiment_icon = "😊 Bullish" if decision.sentiment_score > 0.1 else \
                     "😨 Bearish" if decision.sentiment_score < -0.1 else "😐 Neutral"
    flags.append(f"📰 Sentiment: {sentiment_icon}")

    flags_line = " | ".join(flags) if flags else "Standard Analysis"

    msg = (
        f"{tier_badge} <b>SIGNAL #{signal_id} — {decision.symbol}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Direction:</b> {side_badge}\n"
        f"<b>Session:</b> {decision.session} | <b>Confidence:</b> {decision.confidence}% [{decision.tier}]\n\n"
        f"<b>📍 Entry Zone:</b>  <code>{decision.entry_price:.5f}</code>\n"
        f"<b>⛔ Stop Loss:</b>   <code>{decision.sl:.5f}</code>\n\n"
        f"<b>🎯 TP1 (Safe):</b>   <code>{decision.tp1:.5f}</code>\n"
        f"<b>🎯 TP2 (Target):</b> <code>{decision.tp2:.5f}</code>\n"
        f"<b>🎯 TP3 (Runner):</b> <code>{decision.tp3:.5f}</code>\n\n"
    )

    if decision.lot_size:
        msg += f"<b>💰 Suggested Lot:</b> <code>{decision.lot_size}</code>\n\n"

    msg += (
        f"<b>🧠 Analyst Insight:</b>\n"
        f"<i>{decision.logic_summary or 'Setup confirmed by multi-factor analysis.'}</i>\n\n"
        f"<b>⚡ Elite Factors:</b>\n"
        f"{flags_line}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>⚠️ This is a signal, not financial advice. Trade responsibly.</i>"
    )
    return msg


async def send_signal(decision: SignalDecision, signal_id: int):
    """Send a formatted trade signal to the Telegram channel."""
    bot = get_bot()
    message = format_signal(decision, signal_id)
    await bot.send_message(
        chat_id=CHAT_ID,
        text=message,
        parse_mode=ParseMode.HTML,
    )


# ─── Win/Loss Follow-Up ───────────────────────────────────────────────────────

async def send_outcome(signal_id: int, symbol: str, side: str, outcome: str, pips: float, lesson: Optional[str] = None):
    """
    Send a real-time Win/Loss follow-up message when a trade closes.
    """
    bot = get_bot()

    if outcome == "WIN":
        header = "✅ <b>TRADE CLOSED: WIN</b>"
        pips_str = f"+{pips:.1f} pips"
        color = "🟢"
    else:
        header = "❌ <b>TRADE CLOSED: LOSS</b>"
        pips_str = f"-{abs(pips):.1f} pips"
        color = "🔴"

    msg = (
        f"{color} {header}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Signal #{signal_id}</b> | {symbol} {side}\n"
        f"<b>Result:</b> <code>{pips_str}</code>\n"
    )

    if outcome == "LOSS" and lesson:
        msg += (
            f"\n<b>🧠 AI Lesson Learned:</b>\n"
            f"<i>{lesson}</i>\n"
        )

    msg += f"━━━━━━━━━━━━━━━━━━━━━━━━━"
    await bot.send_message(chat_id=CHAT_ID, text=msg, parse_mode=ParseMode.HTML)


# ─── Daily Performance Digest ─────────────────────────────────────────────────

async def send_daily_digest():
    """
    Send the nightly performance digest to the Telegram channel.
    """
    bot = get_bot()
    stats = db.get_alltime_stats()

    # Get today's performance
    today_perf = db.get_or_create_daily_performance()

    msg = (
        f"📋 <b>DAILY PERFORMANCE REPORT</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Today's Signals:</b> {today_perf.total_signals}\n"
        f"✅ Wins: {today_perf.wins} | "
        f"❌ Losses: {today_perf.losses} | "
        f"⏳ Pending: {today_perf.pending}\n"
        f"<b>Win Rate (Today):</b> {today_perf.win_rate}%\n\n"
        f"<b>📊 All-Time Stats:</b>\n"
        f"Total Closed: {stats['total_closed']} | "
        f"Win Rate: {stats['win_rate']}%\n"
        f"Cumulative Pips: <code>{stats['total_pips']:+.1f}</code>\n"
    )

    if today_perf.ai_lesson_of_day:
        msg += (
            f"\n<b>🧠 AI Lesson of the Day:</b>\n"
            f"<i>{today_perf.ai_lesson_of_day}</i>\n"
        )

    msg += f"━━━━━━━━━━━━━━━━━━━━━━━━━"
    await bot.send_message(chat_id=CHAT_ID, text=msg, parse_mode=ParseMode.HTML)



# ─── General Notification Helper ─────────────────────────────────────────────

async def send_notification(text: str):
    """Send a plain text notification to the Telegram channel."""
    bot = get_bot()
    await bot.send_message(chat_id=CHAT_ID, text=text, parse_mode=ParseMode.HTML)


# ─── F&O Options Signal Formatter ────────────────────────────────────────────

STRATEGY_EMOJI = {
    "LONG_CALL":        "📈🟢",
    "LONG_PUT":         "📉🔴",
    "BULL_CALL_SPREAD":  "📈🔀",
    "BEAR_PUT_SPREAD":   "📉🔀",
    "IRON_CONDOR":       "🦅",
    "LONG_STRADDLE":     "⚡",
    "LONG_STRANGLE":     "⚡",
}


def format_fno_signal(decision: "SignalDecision", signal_id: int) -> str:
    """
    Build a premium Telegram message for Indian F&O options signals.
    Includes: strategy legs, TP1/2/3, SL (in premium points), breakevens,
    OI analysis (PCR, Max Pain, IV Rank), lot sizing, and expiry-day warning.
    """
    tier_badge = TIER_EMOJI.get(decision.tier, "⚪")
    strat_emoji = STRATEGY_EMOJI.get(decision.strategy_type or "", "🎯")

    expiry_warn = ""
    if decision.is_expiry_day:
        expiry_warn = "\n⚠️ <b>EXPIRY DAY</b> — High IV crush risk. Exit before 3:15 PM IST!\n"

    # ── Strategy Legs ─────────────────────────────────────────────────────────
    legs = ""
    st = decision.strategy_type or ""

    if st == "LONG_CALL":
        legs = (
            f"  📈 <b>BUY  {int(decision.buy_ce_strike or 0)} CE</b> "
            f"@ ₹<code>{decision.buy_ce_premium or 0:.2f}</code>\n"
        )
    elif st == "LONG_PUT":
        legs = (
            f"  📉 <b>BUY  {int(decision.buy_pe_strike or 0)} PE</b> "
            f"@ ₹<code>{decision.buy_pe_premium or 0:.2f}</code>\n"
        )
    elif st == "BULL_CALL_SPREAD":
        legs = (
            f"  📈 <b>BUY  {int(decision.buy_ce_strike or 0)} CE</b> "
            f"@ ₹<code>{decision.buy_ce_premium or 0:.2f}</code>\n"
            f"  📉 <b>SELL {int(decision.sell_ce_strike or 0)} CE</b> "
            f"@ ₹<code>{decision.sell_ce_premium or 0:.2f}</code>\n"
        )
    elif st == "BEAR_PUT_SPREAD":
        legs = (
            f"  📉 <b>BUY  {int(decision.buy_pe_strike or 0)} PE</b> "
            f"@ ₹<code>{decision.buy_pe_premium or 0:.2f}</code>\n"
            f"  📈 <b>SELL {int(decision.sell_pe_strike or 0)} PE</b> "
            f"@ ₹<code>{decision.sell_pe_premium or 0:.2f}</code>\n"
        )
    elif st == "IRON_CONDOR":
        legs = (
            f"  🔼 <b>BUY  {int(decision.buy_ce_strike or 0)} CE</b> "
            f"@ ₹<code>{decision.buy_ce_premium or 0:.2f}</code>\n"
            f"  📉 <b>SELL {int(decision.sell_ce_strike or 0)} CE</b> "
            f"@ ₹<code>{decision.sell_ce_premium or 0:.2f}</code>\n"
            f"  📈 <b>SELL {int(decision.sell_pe_strike or 0)} PE</b> "
            f"@ ₹<code>{decision.sell_pe_premium or 0:.2f}</code>\n"
            f"  🔽 <b>BUY  {int(decision.buy_pe_strike or 0)} PE</b> "
            f"@ ₹<code>{decision.buy_pe_premium or 0:.2f}</code>\n"
        )
    elif st in ("LONG_STRADDLE", "LONG_STRANGLE"):
        legs = (
            f"  📈 <b>BUY  {int(decision.buy_ce_strike or 0)} CE</b> "
            f"@ ₹<code>{decision.buy_ce_premium or 0:.2f}</code>\n"
            f"  📉 <b>BUY  {int(decision.buy_pe_strike or 0)} PE</b> "
            f"@ ₹<code>{decision.buy_pe_premium or 0:.2f}</code>\n"
        )

    # ── Premium P&L ───────────────────────────────────────────────────────────
    net_prem = decision.net_premium or 0
    is_credit = net_prem < 0
    prem_label = "Credit Received" if is_credit else "Net Debit (Cost)"
    prem_val   = abs(net_prem)

    max_profit = decision.fno_max_profit or 0
    max_loss   = decision.fno_max_loss   or 0

    # Per-lot in INR
    lot_sz = decision.fno_lot_size or 50
    lots   = decision.fno_lots or 1

    # ── Breakevens ────────────────────────────────────────────────────────────
    bep_line = ""
    if decision.breakeven_upper and decision.breakeven_lower:
        bep_line = (
            f"<b>📐 Breakeven:</b>  "
            f"<code>{decision.breakeven_lower:.2f}</code> ↔ "
            f"<code>{decision.breakeven_upper:.2f}</code>\n"
        )
    elif decision.breakeven_upper:
        bep_line = f"<b>📐 Breakeven:</b>  <code>{decision.breakeven_upper:.2f}</code> (above)\n"
    elif decision.breakeven_lower:
        bep_line = f"<b>📐 Breakeven:</b>  <code>{decision.breakeven_lower:.2f}</code> (below)\n"

    # ── OI Panel ─────────────────────────────────────────────────────────────
    pcr_icon = "🟢" if (decision.pcr or 1) > 1.2 else ("🔴" if (decision.pcr or 1) < 0.8 else "🟡")

    msg = (
        f"{tier_badge} {strat_emoji} <b>F&amp;O SIGNAL #{signal_id} — {decision.symbol}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Strategy:</b> {decision.strategy_name or decision.strategy_type}\n"
        f"<b>Expiry:</b>   {decision.expiry}  |  <b>Conf:</b> {decision.confidence}% [{decision.tier}]\n"
        f"<b>Spot:</b>     <code>{decision.entry_price:.2f}</code>"
        f"  |  <b>Session:</b> {decision.session}\n"
        f"{expiry_warn}\n"
        f"<b>📋 Legs:</b>\n"
        f"{legs}\n"
        f"<b>💰 {prem_label}:</b>  ₹<code>{prem_val:.2f}</code>/unit\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>🎯 TP1 (50%):</b>  ₹<code>{decision.tp1:.2f}</code>\n"
        f"<b>🎯 TP2 (75%):</b>  ₹<code>{decision.tp2:.2f}</code>\n"
        f"<b>🎯 TP3 (Max):</b>  ₹<code>{decision.tp3:.2f}</code>\n"
        f"<b>⛔ SL (Exit):</b>  ₹<code>{decision.sl:.2f}</code>\n\n"
        f"<b>📈 Max Profit:</b> ₹<code>{max_profit:.0f}</code>/unit "
        f"(₹<code>{max_profit * lot_sz * lots:,.0f}</code> for {lots} lot{"s" if lots > 1 else ""})\n"
        f"<b>📉 Max Loss:</b>   ₹<code>{max_loss:.0f}</code>/unit "
        f"(₹<code>{max_loss * lot_sz * lots:,.0f}</code>)\n"
        f"{bep_line}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>📊 OI Analysis:</b>\n"
        f"  {pcr_icon} PCR: <code>{decision.pcr or 0:.3f}</code>  "
        f"| IV Rank: <code>{decision.iv_rank or 0:.0f}%</code>\n"
        f"  Max Pain: <code>{decision.max_pain or 0:.0f}</code>\n\n"
        f"<b>💼 Lot Sizing ({lots} lot{"s" if lots > 1 else ""} × {lot_sz} qty):</b>\n"
        f"  Capital at Risk: ₹<code>{decision.fno_capital_at_risk or 0:,.0f}</code>\n\n"
        f"<b>🧠 Analyst Insight:</b>\n"
        f"<i>{decision.logic_summary or 'Multi-factor F&O analysis confirmed.'}</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>⚠️ Options trading involves significant risk. This is not financial advice.</i>"
    )
    return msg


async def send_fno_signal(decision: "SignalDecision", signal_id: int):
    """Send a formatted F&O options signal to the Telegram channel."""
    bot = get_bot()
    message = format_fno_signal(decision, signal_id)
    await bot.send_message(
        chat_id=CHAT_ID,
        text=message,
        parse_mode=ParseMode.HTML,
    )

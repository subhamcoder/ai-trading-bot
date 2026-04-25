"""
pydantic_bot.py — Main Orchestration Entry Point for the Elite Trading Signal Bot.

This is the central runner that:
  1. Polls all configured symbols every POLL_INTERVAL_MINUTES
  2. Runs the MarketPsychologistAgent + ComplianceAgent pipeline
  3. Sends approved signals to Telegram
  4. Monitors PENDING signals for TP/SL hits (Win/Loss tracking)
  5. Triggers post-mortem learning on losses
  6. Sends daily performance digest at configured time

Usage:
    python -m trading_bot.pydantic_bot

Environment:
    See .env.example for all required variables.
"""
import os
from dotenv import load_dotenv

# Load environment variables before any other imports
load_dotenv()  # From CWD
# Force load from the bot folder as well to ensure parity
bot_env = os.path.join(os.path.dirname(__file__), '.env')
if os.path.exists(bot_env):
    load_dotenv(bot_env, override=True)

import asyncio
import logging
from datetime import datetime, timezone, timedelta

from .agents.psychologist_agent import analyze_symbol, analyze_fno_symbol, FNO_SYMBOLS
from .agents.compliance_agent import validate_signal, run_post_mortem
from .telegram_notifier import send_signal, send_fno_signal, send_outcome, send_notification, send_daily_digest
from .database.db_manager import db
from .tools.market_tools import connect_mt5, disconnect_mt5, fetch_ohlc

# ─── Configuration ────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("trading_bot")

POLL_INTERVAL = int(os.getenv("POLL_INTERVAL_MINUTES", "15")) * 60  # seconds
DAILY_REPORT_TIME = os.getenv("DAILY_REPORT_TIME", "22:00")  # IST

# Symbols configuration — format: "SYMBOL:SOURCE"
# SOURCE is MT5 for global markets, BREEZE for NSE/BSE
RAW_SYMBOLS = os.getenv("SYMBOLS", "XAUUSD:MT5,BTCUSD:MT5,NIFTY50:BREEZE").split(",")
SYMBOL_CONFIG = []
for item in RAW_SYMBOLS:
    parts = item.strip().split(":")
    if len(parts) == 2:
        SYMBOL_CONFIG.append({"symbol": parts[0], "source": parts[1]})
    else:
        SYMBOL_CONFIG.append({"symbol": parts[0], "source": "MT5"})


# ─── Signal Monitor (Win/Loss Tracker) ───────────────────────────────────────

async def monitor_pending_signals():
    """
    Check all PENDING signals against current MT5 price.
    If TP1 or SL is hit, update DB status and send Win/Loss notification.
    """
    pending = db.get_pending_signals()
    if not pending:
        return

    for signal in pending:
        if signal.source != "MT5":
            # Breeze-based monitoring not yet implemented
            continue

        ohlc = fetch_ohlc(signal.symbol, "M1", bars=5)
        if not ohlc:
            continue

        price = ohlc.current_price

        hit_outcome = None
        result_pips = 0.0

        if signal.side == "BUY":
            if price <= signal.sl:
                hit_outcome = "LOSS"
                result_pips = signal.sl - signal.entry_price
            elif price >= signal.tp1:
                hit_outcome = "WIN"
                result_pips = signal.tp1 - signal.entry_price
        elif signal.side == "SELL":
            if price >= signal.sl:
                hit_outcome = "LOSS"
                result_pips = signal.entry_price - signal.sl
            elif price <= signal.tp1:
                hit_outcome = "WIN"
                result_pips = signal.entry_price - signal.tp1

        if hit_outcome:
            db.update_signal_outcome(signal.id, hit_outcome, abs(result_pips))
            log.info(f"Signal #{signal.id} {signal.symbol} → {hit_outcome} ({result_pips:+.5f} pips)")

            # Post-mortem learning if LOSS
            lesson = None
            if hit_outcome == "LOSS":
                lesson = await run_post_mortem(signal.id, hit_outcome, result_pips)

            await send_outcome(
                signal_id=signal.id,
                symbol=signal.symbol,
                side=signal.side,
                outcome=hit_outcome,
                pips=result_pips,
                lesson=lesson,
            )


# ─── Daily Digest Scheduler ───────────────────────────────────────────────────

_last_digest_date = None

async def maybe_send_digest():
    """Send daily digest at the configured IST time, once per day."""
    global _last_digest_date
    ist_now = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    target_hour, target_min = map(int, DAILY_REPORT_TIME.split(":"))

    if ist_now.hour == target_hour and ist_now.minute < target_min + 15:
        today = ist_now.date()
        if _last_digest_date != today:
            _last_digest_date = today
            log.info("Sending daily performance digest...")
            await send_daily_digest()


# ─── Main Signal Loop ─────────────────────────────────────────────────────────

async def run_signal_loop():
    """
    Core signal generation loop.
    Scans all configured symbols and runs the full analysis pipeline on each.
    """
    # Get currently pending symbols for correlation guard
    pending_signals = db.get_pending_signals()
    pending_symbols = [s.symbol for s in pending_signals]

    for config in SYMBOL_CONFIG:
        symbol = config["symbol"]
        source = config["source"]
        is_fno_symbol = symbol.upper() in FNO_SYMBOLS

        try:
            log.info(f"Analyzing {symbol} via {source}{' [F&O Mode]' if is_fno_symbol else ''}...")

            if is_fno_symbol:
                decision = await analyze_fno_symbol(symbol, pending_symbols)
            else:
                decision = await analyze_symbol(symbol, pending_symbols, source)

            if decision.should_signal:
                # Run compliance check
                compliance = validate_signal(decision)
                if compliance.approved:
                    log.info(f"✅ Signal approved for {symbol} [{decision.tier}] | Confidence: {decision.confidence}%")
                    # Route to correct Telegram formatter
                    if decision.is_fno:
                        await send_fno_signal(decision, compliance.signal_id)
                    else:
                        await send_signal(decision, compliance.signal_id)
                    pending_symbols.append(symbol)
                else:
                    log.info(f"❌ Signal rejected for {symbol}: {compliance.rejection_reason}")
            else:
                log.info(f"⏭️  Skipping {symbol}: {decision.skip_reason}")

        except Exception as e:
            log.error(f"Error analyzing {symbol}: {e}", exc_info=True)

        await asyncio.sleep(1)  # Brief pause between symbols


# ─── Main Entry Point ─────────────────────────────────────────────────────────

async def main():
    """Main async entry point for the trading bot."""
    log.info("=" * 60)
    log.info("🚀 Elite Trading Signal Bot — Starting Up")
    log.info(f"   Symbols: {[c['symbol'] for c in SYMBOL_CONFIG]}")
    log.info(f"   Poll interval: {POLL_INTERVAL // 60} minutes")
    log.info(f"   Daily digest: {DAILY_REPORT_TIME} IST")
    log.info(f"   Testing Mode (Bypass): {os.getenv('BYPASS_SESSION_CHECK', 'False')}")
    log.info("=" * 60)

    await send_notification("🤖 <b>Trading Bot Online</b>\nElite Signal System is now active and monitoring markets.")

    while True:
        try:
            log.info("── Starting analysis cycle ──")
            await run_signal_loop()
            await monitor_pending_signals()
            await maybe_send_digest()
            log.info(f"── Cycle complete. Sleeping {POLL_INTERVAL // 60}m ──\n")
        except Exception as e:
            log.error(f"Top-level error in main loop: {e}", exc_info=True)

        await asyncio.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Bot stopped by user.")
        disconnect_mt5()

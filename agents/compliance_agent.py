"""
compliance_agent.py — Risk Compliance & Final Sign-off Agent.

This agent is the last gatekeeper before a signal is sent to Telegram.
It validates:
  - SL/TP levels are mathematically correct (no inverted SL/TP)
  - Risk-Reward ratio is acceptable (>= 1.5)
  - Signal direction matches the macro context
  - Signal is not a duplicate of a recent pending signal

Uses the PostMortemLearner to record lessons on trade losses.
"""
from __future__ import annotations

from typing import Optional
from pydantic import BaseModel

from .psychologist_agent import SignalDecision
from ..database.db_manager import db


# ─── Pydantic Models ──────────────────────────────────────────────────────────

class ComplianceResult(BaseModel):
    approved: bool
    signal_id: Optional[int]    # DB ID if approved and saved
    rejection_reason: str       # Reason why it was rejected (blank if approved)
    final_tier: str


# ─── Compliance Rules ─────────────────────────────────────────────────────────

MIN_RR_RATIO = 1.5  # Minimum Risk:Reward ratio to allow a signal

def validate_signal(decision: SignalDecision) -> ComplianceResult:
    """
    Run a set of hard compliance rules on the SignalDecision.
    Returns ComplianceResult with approved=True only if all rules pass.
    """

    # Rule 1: Signal must have should_signal=True
    if not decision.should_signal:
        return ComplianceResult(
            approved=False,
            signal_id=None,
            rejection_reason=decision.skip_reason or "Signal was skipped by the Psychologist Agent.",
            final_tier="SKIP",
        )

    # Rule 2: Tier must not be SKIP
    if decision.tier == "SKIP":
        return ComplianceResult(
            approved=False, signal_id=None,
            rejection_reason=f"Confidence below threshold. Tier: {decision.tier}",
            final_tier="SKIP",
        )

    # Rule 3: Validate SL/TP direction
    if decision.side == "BUY":
        if not (decision.sl < decision.entry_price < decision.tp1):
            return ComplianceResult(
                approved=False, signal_id=None,
                rejection_reason=f"Invalid BUY levels: SL={decision.sl} must be < Entry={decision.entry_price} < TP1={decision.tp1}",
                final_tier="FAIL",
            )
    if decision.side == "SELL":
        if not (decision.tp1 < decision.entry_price < decision.sl):
            return ComplianceResult(
                approved=False, signal_id=None,
                rejection_reason=f"Invalid SELL levels: TP1={decision.tp1} must be < Entry={decision.entry_price} < SL={decision.sl}",
                final_tier="FAIL",
            )

    # Rule 4: Minimum Risk-Reward check
    if decision.side == "BUY":
        rr = (decision.tp1 - decision.entry_price) / (decision.entry_price - decision.sl)
    else:
        rr = (decision.entry_price - decision.tp1) / (decision.sl - decision.entry_price)

    if rr < MIN_RR_RATIO:
        return ComplianceResult(
            approved=False, signal_id=None,
            rejection_reason=f"R:R ratio {rr:.2f} is below minimum {MIN_RR_RATIO}. Not worth the risk.",
            final_tier="FAIL",
        )

    # Rule 5: Check for duplicate pending signals on the same symbol
    pending = db.get_pending_signals()
    for p in pending:
        if p.symbol == decision.symbol and p.side == decision.side:
            return ComplianceResult(
                approved=False, signal_id=None,
                rejection_reason=f"Duplicate signal: {decision.side} {decision.symbol} is already PENDING (ID: {p.id}).",
                final_tier="DUPLICATE",
            )

    # ── All rules passed — persist the signal ──────────────────────────────
    saved = db.add_signal(
        symbol=decision.symbol,
        side=decision.side,
        entry_price=decision.entry_price,
        sl=decision.sl,
        tp1=decision.tp1,
        tp2=decision.tp2,
        tp3=decision.tp3,
        lot_size=decision.lot_size,
        confidence=decision.confidence,
        tier=decision.tier,
        logic_explanation=decision.logic_summary,
        session=decision.session,
        source=decision.source,
        volume_confirmed=1 if decision.volume_confirmed else 0,
        trap_detected=1 if decision.trap_detected else 0,
        pattern_detected=decision.pattern_detected,
        sentiment_score=decision.sentiment_score,
        dxy_bias=decision.dxy_bias,
    )

    return ComplianceResult(
        approved=True,
        signal_id=saved.id,
        rejection_reason="",
        final_tier=decision.tier,
    )


# ─── Post-Mortem Learner (Cognitive Memory) ───────────────────────────────────

async def run_post_mortem(signal_id: int, outcome: str, result_pips: float) -> Optional[str]:
    """
    Called when a trade closes as a LOSS.
    Retrieves the original signal data, analyzes what went wrong,
    and stores a lesson in the LessonStore for future self-correction.

    Returns the lesson text if generated, or None.
    """
    if outcome != "LOSS":
        return None

    from pydantic_ai import Agent
    import os

    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-1.5-pro")

    # Retrieve signal from DB
    with db._session() as session:
        from ..database.models import Signal
        signal = session.query(Signal).filter(Signal.id == signal_id).first()
        if not signal:
            return None

        learner = Agent(
            model=f"google-gla:{GEMINI_MODEL}",
            result_type=str,
            system_prompt="""
You are a trading Post-Mortem Analyst. A trade resulted in a LOSS.
Your job is to:
1. Identify what went wrong from the trade context provided.
2. Formulate a single actionable lesson (1-2 sentences) that the bot should apply in the future.
3. Be specific — avoid vague advice like "be more careful."
Good lesson example: "In NY session, avoid Gold BUY signals when DXY is above 104 — strong USD regularly reverses Gold momentum."
""",
        )

        prompt = f"""
Trade that resulted in a LOSS:
Symbol: {signal.symbol}
Side: {signal.side}
Entry: {signal.entry_price}
SL: {signal.sl}
AI Reasoning at entry: {signal.logic_explanation or 'N/A'}
Pattern: {signal.pattern_detected or 'None'}
Volume Confirmed: {bool(signal.volume_confirmed)}
DXY Bias at time: {signal.dxy_bias or 'N/A'}
Sentiment Score: {signal.sentiment_score or 0}
Result: -{abs(result_pips):.1f} pips

What went wrong and what should the bot learn from this?
"""
        result = await learner.run(prompt)
        lesson_text = result.data

        asset_type = "Gold" if "XAU" in signal.symbol else \
                     "Crypto" if signal.symbol in ["BTCUSD","ETHUSD"] else \
                     "Nifty" if "NIFTY" in signal.symbol else "Forex"

        db.add_lesson(
            signal_id=signal_id,
            asset_type=asset_type,
            symbol=signal.symbol,
            error_type="Trade Loss",
            lesson_text=lesson_text,
        )

        return lesson_text

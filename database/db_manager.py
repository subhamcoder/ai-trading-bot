"""
Database Manager - Handles all database operations for the Elite Trading Signal Bot.
Provides CRUD for Signals, Lessons (Cognitive Memory), and DailyPerformance.
"""
import os
from datetime import datetime, timezone, date
from typing import Optional
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker, Session
from .models import Base, Signal, Lesson, DailyPerformance, init_db


def utcnow():
    return datetime.now(timezone.utc)


# Default DB path at the project root
_DEFAULT_DB_URL = f"sqlite:///{os.path.join(os.path.dirname(__file__), '..', 'trading_bot.db')}"


class DatabaseManager:
    """
    Central database manager. All agents use this to persist and retrieve data.
    """

    def __init__(self, db_url: str = _DEFAULT_DB_URL):
        self.engine = create_engine(db_url, echo=False, connect_args={"check_same_thread": False})
        self.SessionLocal = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)
        init_db(self.engine)

    def _session(self) -> Session:
        return self.SessionLocal()

    # ─────────────────────── SIGNAL OPERATIONS ───────────────────────

    def add_signal(
        self,
        symbol: str,
        side: str,
        entry_price: float,
        sl: float,
        tp1: float,
        tp2: Optional[float] = None,
        tp3: Optional[float] = None,
        lot_size: Optional[float] = None,
        confidence: int = 0,
        tier: str = "B",
        logic_explanation: str = "",
        session: str = "",
        source: str = "MT5",
        volume_confirmed: int = 0,
        trap_detected: int = 0,
        pattern_detected: str = "",
        sentiment_score: float = 0.0,
        dxy_bias: str = "",
    ) -> Signal:
        """Create and persist a new trade signal."""
        with self._session() as db:
            signal = Signal(
                symbol=symbol, side=side, entry_price=entry_price, sl=sl,
                tp1=tp1, tp2=tp2, tp3=tp3, lot_size=lot_size,
                confidence=confidence, tier=tier, logic_explanation=logic_explanation,
                session=session, source=source,
                volume_confirmed=volume_confirmed, trap_detected=trap_detected,
                pattern_detected=pattern_detected, sentiment_score=sentiment_score,
                dxy_bias=dxy_bias,
            )
            db.add(signal)
            db.commit()
            db.refresh(signal)
            return signal

    def get_pending_signals(self) -> list[Signal]:
        """Retrieve all signals that are still PENDING (being monitored for TP/SL)."""
        with self._session() as db:
            return db.query(Signal).filter(Signal.status == "PENDING").all()

    def update_signal_outcome(self, signal_id: int, status: str, result_pips: float = 0.0) -> bool:
        """Update a signal's outcome (WIN / LOSS / CANCELLED) when TP or SL is hit."""
        with self._session() as db:
            signal = db.query(Signal).filter(Signal.id == signal_id).first()
            if not signal:
                return False
            signal.status = status
            signal.result_pips = result_pips
            signal.closed_at = utcnow()
            db.commit()
            return True

    # ─────────────────────── LESSON / MEMORY OPERATIONS ───────────────────────

    def add_lesson(
        self,
        signal_id: int,
        asset_type: str,
        symbol: str,
        error_type: str,
        lesson_text: str,
    ) -> Lesson:
        """Store a new lesson from a trade loss (Cognitive Memory)."""
        with self._session() as db:
            lesson = Lesson(
                signal_id=signal_id,
                asset_type=asset_type,
                symbol=symbol,
                error_type=error_type,
                lesson_text=lesson_text,
            )
            db.add(lesson)
            db.commit()
            db.refresh(lesson)
            return lesson

    def get_recent_lessons(self, asset_type: str, limit: int = 5) -> list[Lesson]:
        """
        Fetch the most recent lessons for a given asset type.
        Used by the MarketPsychologistAgent to avoid repeating past mistakes.
        """
        with self._session() as db:
            return (
                db.query(Lesson)
                .filter(Lesson.asset_type == asset_type)
                .order_by(Lesson.created_at.desc())
                .limit(limit)
                .all()
            )

    def get_symbol_lessons(self, symbol: str, limit: int = 3) -> list[Lesson]:
        """Fetch the most recent lessons for a specific symbol."""
        with self._session() as db:
            return (
                db.query(Lesson)
                .filter(Lesson.symbol == symbol)
                .order_by(Lesson.created_at.desc())
                .limit(limit)
                .all()
            )

    # ─────────────────────── PERFORMANCE OPERATIONS ───────────────────────

    def get_or_create_daily_performance(self, target_date: Optional[date] = None) -> DailyPerformance:
        """Get today's performance record, or create one if it doesn't exist."""
        target_date = target_date or date.today()
        day_start = datetime(target_date.year, target_date.month, target_date.day, tzinfo=timezone.utc)

        with self._session() as db:
            perf = db.query(DailyPerformance).filter(
                func.date(DailyPerformance.date) == target_date
            ).first()
            if not perf:
                perf = DailyPerformance(date=day_start)
                db.add(perf)
                db.commit()
                db.refresh(perf)
            return perf

    def get_alltime_stats(self) -> dict:
        """Return all-time win rate and total pips — used in the Telegram digest."""
        with self._session() as db:
            total = db.query(Signal).filter(Signal.status.in_(["WIN", "LOSS"])).count()
            wins = db.query(Signal).filter(Signal.status == "WIN").count()
            total_pips = db.query(func.sum(Signal.result_pips)).scalar() or 0.0
            win_rate = round((wins / total) * 100, 1) if total > 0 else 0.0
            return {
                "total_closed": total,
                "wins": wins,
                "losses": total - wins,
                "win_rate": win_rate,
                "total_pips": round(total_pips, 1),
            }


# ── Singleton instance — import this everywhere ──
db = DatabaseManager()

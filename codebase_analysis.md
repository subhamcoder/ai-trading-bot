# 🔍 Codebase Analysis: Elite Agentic Trading Signal Bot

> **Scanned:** `c:\Projects\MT5\trading_bot` — 29 Mar 2026  
> **Verdict:** Solid foundation. Core pipeline is architecturally sound and well-coded. Several planned features are missing. 6 gap analysis items not yet implemented.

---

## 📁 Repository Structure

```
trading_bot/
├── pydantic_bot.py          # Main entry point / orchestrator
├── telegram_notifier.py     # Telegram signal formatter & dispatcher
├── agents/
│   ├── psychologist_agent.py  # Master Analyst (13-step pipeline)
│   └── compliance_agent.py   # Risk gatekeeper + Post-Mortem Learner
├── tools/
│   ├── market_tools.py       # MT5 data, RVOL, spread, DXY/yields
│   ├── strategy_tools.py     # Indicators, patterns, S/R, SL/TP, scoring
│   ├── macro_tools.py        # Sentiment, Econ calendar, sessions, correlation guard
│   └── breeze_tools.py       # ICICI Breeze API (NSE/BSE data)
├── database/
│   ├── models.py             # SQLAlchemy ORM: Signal, Lesson, DailyPerformance
│   └── db_manager.py         # CRUD layer (singleton `db`)
├── requirements.txt
├── .env / .env.example
└── *.md (docs)
```

---

## 🧠 Signal Pipeline — How It Works

```
Every POLL_INTERVAL_MINUTES (default 15min):

[pydantic_bot.py → run_signal_loop()]
  │
  ├─ For each symbol in SYMBOL_CONFIG:
  │     │
  │     ▼
  │   [psychologist_agent.analyze_symbol()]  ← 13-step pipeline:
  │     1. Session check (skip dead zones)
  │     2. Correlation guard (no double risk)
  │     3. High-impact event check (NFP, CPI, etc.)
  │     4. Spread validation
  │     5. Fetch MT5 / Breeze OHLC (M15, H1, H4)
  │     6. Calculate indicators (EMA, RSI, MACD, ATR, BB)
  │     7. Detect candlestick patterns (Engulfing, Hammer, Doji, etc.)
  │     8. Find S/R zones (pivot clustering)
  │     9. Trap/Fakeout detection (Bull/Bear trap, Stop Hunt)
  │    10. Volume (RVOL ≥ 1.2 = Smart Money active)
  │    11. Sentiment (Marketaux News API) + DXY (Twelve Data API)
  │    12. Confidence scoring (0–100, tier A+/A/B/SKIP)
  │    13. AI reasoning via Gemini (PydanticAI) → SignalDecision
  │
  ├─ If should_signal=True:
  │     │
  │     ▼
  │   [compliance_agent.validate_signal()]
  │     • SL/TP math correct?
  │     • R:R ≥ 1.5?
  │     • Duplicate pending signal?
  │     • If PASS → persist to DB → send_signal() to Telegram
  │
  └─ [monitor_pending_signals()]
        • Checks M1 price vs. SL/TP1 for all PENDING signals
        • WIN/LOSS → update DB → send_outcome() to Telegram
        • On LOSS → run_post_mortem() → Gemini generates lesson → Lesson stored in DB
```

---

## ✅ What Is Fully Implemented

| Module | Feature | Quality |
|:---|:---|:---|
| `psychologist_agent.py` | Full 13-step analysis pipeline | ⭐⭐⭐⭐⭐ |
| `strategy_tools.py` | EMA/RSI/MACD/ATR/BB indicators | ⭐⭐⭐⭐⭐ |
| `strategy_tools.py` | Candlestick patterns (6 patterns) | ⭐⭐⭐⭐ |
| `strategy_tools.py` | S/R zone mapping (pivot clustering) | ⭐⭐⭐⭐ |
| `strategy_tools.py` | Trap/Fakeout detection | ⭐⭐⭐⭐ |
| `market_tools.py` | MT5 OHLC, RVOL, Spread validation | ⭐⭐⭐⭐⭐ |
| `market_tools.py` | DXY + US10Y correlation (Twelve Data) | ⭐⭐⭐⭐ |
| `macro_tools.py` | Market session awareness (4 sessions) | ⭐⭐⭐⭐⭐ |
| `macro_tools.py` | Correlation guard (double risk prevention) | ⭐⭐⭐⭐⭐ |
| `macro_tools.py` | News sentiment (Marketaux API) | ⭐⭐⭐⭐ |
| `macro_tools.py` | Economic calendar (Finnhub) | ⭐⭐⭐⭐ |
| `compliance_agent.py` | 5 hard compliance rules | ⭐⭐⭐⭐⭐ |
| `compliance_agent.py` | Post-Mortem Learner (AI lessons from losses) | ⭐⭐⭐⭐⭐ |
| `telegram_notifier.py` | Premium signal formatter (HTML) | ⭐⭐⭐⭐⭐ |
| `telegram_notifier.py` | Win/Loss follow-up + AI lesson | ⭐⭐⭐⭐⭐ |
| `telegram_notifier.py` | Daily Performance Digest | ⭐⭐⭐⭐ |
| `database/models.py` | Signal, Lesson, DailyPerformance ORM | ⭐⭐⭐⭐⭐ |
| `database/db_manager.py`| Full CRUD layer | ⭐⭐⭐⭐⭐ |
| `breeze_tools.py` | NSE/BSE OHLC via Breeze API | ⭐⭐⭐⭐ |
| `pydantic_bot.py` | Async main loop, signal + monitor + digest | ⭐⭐⭐⭐⭐ |

---

## ❌ What Is Missing (from `task.md` + `gap_analysis.md`)

### From `task.md` — Unchecked Tasks:
- `[ ]` Project structure not fully set up (no learner_agent.py, no unit tests)
- `[ ]` `TrapAnalystAgent` — described in architecture but not a separate agent (logic lives in `strategy_tools.py`)
- `[ ]` Backtesting Engine for indicator optimization
- `[ ]` Interactive "Ask the Analyst" Telegram command bridge
- `[ ]` Performance Tracking (DailyPerformance model exists but `winner/worst_symbol` fields are never populated)
- `[ ]` `PostMortemLearnerAgent` — partial (inline in `compliance_agent.py`, not a standalone agent module)
- `[ ]` `LessonStore` — partial (DB model exists, `weight` field never updated)

### From `gap_analysis.md` — 6 Gap Features Not Implemented:
1. `[ ]` **Market Session Awareness** — ✅ actually IS implemented in `macro_tools.py`
2. `[ ]` **S/R Zone Mapping** — ✅ implemented in `strategy_tools.py`
3. `[ ]` **Multi-Symbol Correlation Heatmap** — ✅ guard is implemented, but no visual report sent to Telegram
4. `[ ]` **Daily Performance Digest** — ✅ implemented but `best_symbol`/`worst_symbol` fields are never populated
5. `[ ]` **Position Sizing Calculator** — ✅ `calculate_risk()` computes `lot_size`, IS included in signal
6. `[ ]` **Confidence-Gated Signal Tiers** — ✅ fully implemented (A+/A/B/SKIP logic in `score_signal()`)

> **Conclusion on Gap Analysis**: Most gap features are already implemented! The doc is outdated. The **only real gaps** remaining are items 3 (Heatmap Telegram report) and 4 (Daily digest `best_symbol` population).

---

## 🐛 Bugs & Issues Found

### 🔴 Critical

1. **`db_manager.py` — Session objects detached after `with` block closes**
   - `get_pending_signals()`, `get_recent_lessons()` return ORM objects from a closed session.
   - Any lazy-loaded attribute access (e.g., `signal.lessons`) outside the context will raise `DetachedInstanceError`.
   - **Fix**: Use `db.expunge_all()` + `make_transient()` OR switch to `expire_on_commit=False`.

2. **`compliance_agent.py` — Nested `with db._session()` in `run_post_mortem`**
   - Opens a new session inside `run_post_mortem` instead of reusing the outer one.
   - The line `with db._session() as session:` uses `Session` as a context manager but `db._session()` returns a `Session` (not a `contextmanager`). This will fail at runtime.
   - **Fix**: Use `try/finally` pattern or SQLAlchemy's `Session.close()` explicitly.

### 🟡 Medium

3. **`strategy_tools.py` — BB Squeeze threshold too tight**
   - `bb_squeeze = bb_width < 0.01` (1%) will almost never trigger on volatile assets like `BTCUSD` or `XAUUSD`.
   - This was likely calibrated for Forex (EURUSD). Needs per-symbol thresholds.

4. **`market_tools.py` — `EURUSD` max spread of `0.003` is extremely tight**
   - Typical EURUSD spread is 0.00010 - 0.00030 raw pips but the unit here mixes "spread in price" and "spread in pips." The spread from MT5 tick is in price points (e.g., `0.00012`). The constant `0.003` (300 pips) will never reject anything, making the check useless for major forex.
   - **Fix**: Standardize all values in the same unit and document them clearly.

5. **`pydantic_bot.py` — `monitor_pending_signals` uses only M1 data for TP/SL check**
   - Checks `fetch_ohlc(signal.symbol, "M1", bars=5)` — only 5 bars, so the current price may be from 5 minutes ago on a volatile session.
   - **Fix**: Use `mt5.symbol_info_tick()` directly for real-time price in the monitor.

6. **`macro_tools.py` — `get_todays_high_impact_events()` does not filter by date**
   - Fetches the full `client.economic_calendar()` but doesn't filter by `from_dt`/`to_dt`. This returns ALL future events, not just today's — meaning the bot may always be paused.
   - **Fix**: Filter the returned `events` list by `event.get("time")` comparing to `today`.

### 🟢 Minor / Improvements

7. **`breeze_tools.py` — M15 / H1 fallback intervals are silent**
   - `"M15": "5minute"` and `"H1": "30minute"` silently use wrong intervals. This means `calculate_indicators` on H1 data is actually 30-min data, making EMA confluence inaccurate.

8. **`psychologist_agent.py` — `_get_psychologist_agent()` creates a new agent on every call**
   - The agent is not cached. For 15-min polling with 3 symbols that's 3 `Agent()` initializations per cycle. While cheap, the system prompt could be embedded once.

9. **Missing `learner_agent.py`** — The architecture specifies a standalone `LearnerAgent` module, but the post-mortem logic is inlined in `compliance_agent.py`. This makes the code harder to unit test and extend.

10. **`database/models.py` — `Lesson.weight` field is never updated**
    - The weight is always `1`. When the same mistake repeats, the bot should increase the weight so the AI gives it higher priority.

---

## 🗺️ What's Next — Prioritized Roadmap

Based on everything above, here's what to build next (in priority order):

| Priority | Feature | Effort | File(s) |
|:---:|:---|:---:|:---|
| 🔴 P1 | Fix `DetachedInstanceError` in db_manager | Low | `database/db_manager.py` |
| 🔴 P1 | Fix Finnhub date filtering bug (bot always pauses) | Low | `tools/macro_tools.py` |
| 🟡 P2 | Fix `monitor_pending_signals` live price (use tick) | Low | `pydantic_bot.py` |
| 🟡 P2 | Fix compliance_agent `run_post_mortem` session bug | Low | `agents/compliance_agent.py` |
| 🟡 P2 | Populate `best_symbol`/`worst_symbol` in daily digest| Low | `pydantic_bot.py` or `db_manager.py` |
| 🟡 P2 | Backtesting Engine (30-day replay) | High | New: `tools/backtest_tools.py` |
| 🟢 P3 | Interactive "Ask the Analyst" Telegram command bridge | Medium | `telegram_notifier.py` + new handler |
| 🟢 P3 | Lesson weight increment on repeated mistakes | Low | `database/db_manager.py` |
| 🟢 P3 | Extract `PostMortemLearnerAgent` to its own file | Low | New: `agents/learner_agent.py` |
| 🟢 P3 | Per-symbol BB squeeze thresholds | Low | `tools/strategy_tools.py` |

---

## 🏆 Overall Assessment

| Dimension | Score | Notes |
|:---|:---:|:---|
| Architecture | 9/10 | Clean, modular, PydanticAI-native |
| Code Quality | 8/10 | Well-documented, type-safe throughout |
| Feature Completeness | 7/10 | Core pipeline works; a few planned items missing |
| Robustness / Error Handling | 6/10 | Session bug + Finnhub date filter are serious |
| Testability | 4/10 | Zero unit tests, no test directory |
| **Overall** | **7/10** | **Production-ready with the 2 critical bug fixes** |

> [!IMPORTANT]
> The two **🔴 Critical** bugs (#1 DetachedInstanceError and #6 Finnhub date filter) should be fixed **before live trading**. The session bug can silently return stale data, and the Finnhub bug likely causes the bot to skip ALL signals every day.

# Elite Agentic Trading Bot Implementation Plan

Build a world-class trading signal suite that rivals institutional desktops.

## Proposed Changes

### [New Project Structure]
We will create a new directory `trading_bot` with the following modular components:

#### [NEW] [agents/](file:///c:/Projects/MT5/trading_bot/agents/)
- **psychologist_agent.py**: Master Analyst for sentiment and multi-timeframe trends.
- **trap_analyst.py**: Specializes in detecting Liquidity Traps and Fakeouts.
- **compliance_agent.py**: Final risk-management and rule-check sign-off.
- **learner_agent.py**: Cognitive memory agent that analyzes previous losses (Post-Mortem).

#### [NEW] [tools/](file:///c:/Projects/MT5/trading_bot/tools/)
- **market_tools.py**: `fetch_mt5_data`, `get_rvol`, `get_correlation_data` (DXY/Yields).
- **strategy_tools.py**: `calculate_indicators`, `detect_patterns`, `detect_traps`.
- **macro_tools.py**: `get_sentiment`, `get_economic_calendar`, `get_analyst_macro_overview`.

#### [NEW] [database/](file:///c:/Projects/MT5/trading_bot/database/)
- **models.py**: SQLAlchemy schemas for `Signal`, `Lesson`, and `PerformanceCache`.
- **db_manager.py**: Secure CRUD for all persistent data.

#### [NEW] [pydantic_bot.py](file:///c:/Projects/MT5/trading_bot/pydantic_bot.py)
- The main PydanticAI entry point. Orchestrates the full 6-stage Intelligence Pipeline.

## Verification Plan

### Automated Tests
1.  **Backtest Dry-Run**: Replay 30 days of XAUUSD data and verify signal quality and trap identification.
2.  **Logic Unit Tests**: Verify that `Correlation Analysis` correctly blocks a buy signal if DXY is too strong.

### Manual Verification
1.  **Telegram Interactive QA**: Verify that the bot can respond to the command: "Why did you skip the last Bitcoin setup?"
2.  **Signal Visual Check**: Verify that the Telegram output contains all elite data (TP1/2/3, SL, Confidence, Analyst Insight).

> [!IMPORTANT]
> This plan uses **PydanticAI** for its type-safe, low-latency framework—crucial for real-time signal processing and complex agentic reasoning.

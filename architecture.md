# Elite Agentic Trading Architecture (Full Spec)

To achieve "Best in Market" status, we use **PydanticAI** to build a system that goes beyond simple indicators. It mimics a high-level institutional desk by analyzing Volume, Liquidity Traps, Candlestick Patterns, Global Correlations, and Market Sentiment.

## 🏗️ System Architecture

```mermaid
graph TD
    subgraph "Instruments (Tools)"
        MT5["MT5 Terminal (Global Forex/XAU/BTC)"]
        Breeze["Breeze API (NSE/BSE/Nifty50)"]
        TA["Pandas-TA (Indicators & Patterns)"]
        VolumeKit["Volume/Liquidity Kit (RVOL)"]
        CorrelationKit["Correlation Tool<br/>(DXY, Bond Yields)"]
        Search["News/Sentiment Tool"]
    end

    subgraph "PydanticAI Agentic Core"
        Analyst["Market Psychologist Agent<br/>(Master Analyst)"]
        TrapAnalyst["Trap & Liquidity Agent<br/>(Stop-Hunt Monitor)"]
        Validator["Compliance & Risk Agent<br/>(Sign-off)"]
        Learner["Post-Mortem Agent<br/>(Memory)"]
    end

    subgraph "Persistence"
        DB["SQLite (History)"]
        Memory["Lesson Store (Lessons)"]
    end

    subgraph "Communication"
        Telegram["Premium Telegram Bot<br/>(Signals & Interactive Analyst Chat)"]
    end

    MT5 --> Analyst
    Breeze --> Analyst
    TA --> Analyst
    VolumeKit --> Analyst
    CorrelationKit --> Analyst
    Search --> Analyst
    Analyst --> TrapAnalyst
    TrapAnalyst --> Validator
    Validator --> Telegram
    Validator --> DB
    DB --> Learner
    Learner --> Memory
    Memory -.-> |"Intelligence"| Analyst
```

## 🧠 Elite Analysis Suite

| Feature | How the AI Handles It |
| :--- | :--- |
| **Volume Analysis** | Uses Relative Volume (RVOL) to confirm if a move is backed by "Smart Money." |
| **Liquidity Traps** | Identifies "Stop Hunting" and "Fakeouts" (traps) using price action logic. |
| **Candlestick IQ** | Detects high-probability patterns (Engulfing, Hammer, Doji) for confluence. |
| **Correlation IQ** | Checks **DXY (USD Index)** and **Bond Yields** before signaling Gold (XAU). |
| **Emotional IQ** | Analyzes "VIX," "Panic News," and "Retail Sentiment" via web search to gauge context. |
| **Interactive QA** | Allows you to ask in Telegram: "Why did you skip XAUUSD today?" |

## 📊 Automated Backtesting & Optimization

Before going live, the bot will:
1.  **Analyze Previous Data**: Replay 6 months of data for each symbol (`XAUUSD`, `BTC`, `NIFTY`).
2.  **Indicator Scoring**: Determine which indicator (e.g., MACD or RSI) has the highest win rate *specifically* for that asset.
3.  **Rule Refinement**: Automatically tweak the "Entry Trigger" based on past failures in the "Trap" zones.

## 🛠️ Technology Stack

| Layer | Framework/Tech | Reasoning |
| :--- | :--- | :--- |
| **Language** | `Python 3.11+` | Industry standard for Quant trading. |
| **Agentic Core** | `PydanticAI` | Fast, type-safe, and reliable. Uses **Native Functional Tools** for lowest latency. |
| **Data** | `MetaTrader5` | Low-latency access to global markets. |
| **Indicators** | `Pandas-TA` | Professional technical analysis. |
| **AI Engine** | `Gemini-1.5-Pro` | Advanced reasoning for sentiment/logic. |
| **Storage** | `SQLAlchemy` | Robust persistence for signal history. |

---

> [!IMPORTANT]
> This architecture is designed to avoid "Naive Signals." The bot will skip trades if volume is low or if it detects a potential liquidity trap, even if the indicators say "Buy."

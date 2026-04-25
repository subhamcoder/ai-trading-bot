# 🤖 AI Algo Trading Bot

> An autonomous, multi-agent trading signal system for **Global Forex/XAU/BTC** and **Indian Markets (NIFTY, BANKNIFTY, SENSEX)** — powered by PydanticAI + Gemini, MT5, and ICICI Direct Breeze API.

---

## ✨ Overview

This bot goes beyond simple indicator-based signals. It mimics an **institutional trading desk** by combining:
- 📊 Multi-timeframe technical analysis with volume/liquidity confirmation
- 🧠 AI-powered sentiment analysis (news, VIX, Fear & Greed)
- 🪤 Liquidity Trap & Stop-Hunt detection
- 📈 Full Indian F&O (Futures & Options) engine with strategy selection, lot sizing, and OI analysis
- 📬 Premium Telegram signal delivery with interactive analyst chat

**Total infrastructure cost: `$0.00`** — runs entirely on your local machine.

---

## 🏗️ Architecture

```mermaid
graph TD
    subgraph "Data Sources"
        MT5["MT5 Terminal (Global Forex/XAU/BTC)"]
        Breeze["Breeze API (NSE/BSE/NIFTY)"]
        TA["Pandas-TA (Indicators & Patterns)"]
        VolumeKit["Volume/Liquidity Kit (RVOL)"]
        Search["News/Sentiment Tool"]
    end

    subgraph "PydanticAI Agentic Core"
        Analyst["Market Psychologist Agent (Master)"]
        TrapAnalyst["Trap & Liquidity Agent"]
        Validator["Compliance & Risk Agent"]
        Learner["Post-Mortem Agent (Memory)"]
    end

    subgraph "Persistence"
        DB["SQLite (Signal History)"]
        Memory["Lesson Store"]
    end

    subgraph "Output"
        Telegram["Premium Telegram Bot"]
    end

    MT5 --> Analyst
    Breeze --> Analyst
    TA --> Analyst
    VolumeKit --> Analyst
    Search --> Analyst
    Analyst --> TrapAnalyst
    TrapAnalyst --> Validator
    Validator --> Telegram
    Validator --> DB
    DB --> Learner
    Learner --> Memory
    Memory -.->|"Intelligence"| Analyst
```

---

## 🛠️ Technology Stack

| Layer | Tech | Notes |
|:---|:---|:---|
| **Language** | `Python 3.11+` | Industry standard for quant trading |
| **Agentic Core** | `PydanticAI` | Type-safe, fast, functional tools |
| **AI Engine** | `Gemini 1.5 Pro` | Advanced reasoning for sentiment |
| **Global Data** | `MetaTrader5` | XAUUSD, BTCUSD, EURUSD, etc. |
| **Indian Data** | `ICICI Breeze API` | NIFTY, BANKNIFTY, SENSEX F&O |
| **Indicators** | `Pandas-TA` | Professional technical analysis |
| **Storage** | `SQLAlchemy + SQLite` | Signal history & lessons |
| **Notifications** | `Telegram Bot API` | Interactive signals & analyst chat |

---

## 🧠 Elite Analysis Features

| Feature | Description |
|:---|:---|
| **Volume Analysis** | RVOL confirms if a move is backed by Smart Money |
| **Liquidity Trap Detection** | Identifies Stop-Hunt & Fakeout zones at S/R |
| **Candlestick IQ** | Engulfing, Hammer, Doji pattern recognition |
| **Correlation IQ** | Checks DXY & Bond Yields before signaling XAU |
| **Sentiment IQ** | Analyzes VIX, news, and retail sentiment via Gemini |
| **F&O Strategy Engine** | 6 options strategies based on trend + IV Rank |
| **Session Awareness** | Auto-skips low-volatility windows (Asian/Dead zones) |
| **Confidence Gating** | Only A (85%+) and B (70-84%) signals are sent |

---

## 📈 Indian F&O Engine

Supports: **NIFTY50, BANKNIFTY, MIDCAPNIFTY, SENSEX**

| Market Condition | Strategy |
|:---|:---|
| Bullish + Low IV (<35%) | Long Call |
| Bullish + High IV (>65%) | Bull Call Spread |
| Bearish + Low IV (<35%) | Long Put |
| Bearish + High IV (>65%) | Bear Put Spread |
| Neutral + High IV (>60%) | Iron Condor |
| Neutral + Low IV (<40%) | Long Straddle |
| Expiry Day (any) | ATM Long Call/Put with warning |

**Every signal includes:** Lot sizing, TP1/TP2/TP3, SL, Breakevens, PCR, IV Rank, Max Pain.

---

## 📬 Sample Telegram Signal

```
🟢🔥 📈🔀 F&O SIGNAL #12 — NIFTY50
━━━━━━━━━━━━━━━━━━━━━━━━━
Strategy: Bull Call Spread
Expiry:   2026-04-03  |  Conf: 82% [A]
Spot:     22654.30    |  Session: Indian

📋 Legs:
  📈 BUY  22650 CE @ ₹148.50
  📉 SELL 22700 CE @ ₹82.00

💰 Net Debit:  ₹66.50/unit
━━━━━━━━━━━━━━━━━━━━━━━━━
🎯 TP1 (50%):  ₹99.75
🎯 TP2 (75%):  ₹116.38
🎯 TP3 (Max):  ₹133.00
⛔ SL (Exit):  ₹33.25

📈 Max Profit: ₹24,750 (15 lots)
📉 Max Loss:   ₹50,250
📐 Breakeven:  22716.50

📊 OI Analysis:
  🟢 PCR: 1.342  | IV Rank: 28%
  Max Pain: 22600

💼 Lot Sizing: 15 lots × 50 qty | Capital at Risk: ₹7,500
━━━━━━━━━━━━━━━━━━━━━━━━━
🧠 Analyst Insight: Bullish H1 trend confirmed by EMA cross.
PCR of 1.34 shows institutional Put writing = bullish bias.
```

---

## 📁 Project Structure

```
trading_bot/
├── pydantic_bot.py           # Main bot entry point
├── telegram_notifier.py      # Premium Telegram formatting & delivery
├── agents/
│   ├── psychologist_agent.py # Master analyst + F&O pipeline
│   └── compliance_agent.py   # Risk & compliance sign-off
├── tools/
│   ├── market_tools.py       # MT5 OHLC + indicator fetching
│   ├── breeze_tools.py       # Breeze API OHLC integration
│   ├── breeze_fno_tools.py   # F&O engine (OI, IV, strategies)
│   └── strategy_tools.py     # Shared indicator calculation
├── database/
│   ├── db_manager.py         # Signal history management
│   └── models.py             # SQLAlchemy models
├── requirements.txt
└── .env.example
```

---

## ⚙️ Setup

### 1. Clone & Install

```bash
git clone https://github.com/subhamcoder/ai-trading-bot.git
cd ai-trading-bot
python -m venv venv
venv\Scripts\activate       # Windows
pip install -r requirements.txt
```

### 2. Configure Environment

Copy `.env.example` to `.env` and fill in your credentials:

```env
# MT5
MT5_LOGIN=your_login
MT5_PASSWORD=your_password
MT5_SERVER=your_broker_server

# Breeze (ICICI Direct)
BREEZE_API_KEY=your_key
BREEZE_API_SECRET=your_secret
BREEZE_SESSION_TOKEN=your_token   # Refresh daily

# Telegram
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id

# Gemini AI
GEMINI_API_KEY=your_api_key

# F&O Lot Sizing
ACCOUNT_BALANCE_INR=500000
```

### 3. Run

```bash
# Indian market signals (9:15 AM – 3:30 PM IST, weekdays)
python -m trading_bot.pydantic_bot

# Global signals (MT5: London/NY sessions)
python -m trading_bot.pydantic_bot
```

---

## 📊 Market Session Guide

| Session | IST Hours | Best For |
|:---|:---|:---|
| Indian Market | 9:15 AM – 3:30 PM | NIFTY, BANKNIFTY, SENSEX |
| London Session | 1:30 PM – 10:30 PM | XAUUSD, Forex |
| New York Session | 6:30 PM – 1:30 AM | BTCUSD, US indices |

> The bot automatically skips symbols outside their optimal session window.

---

## 🗺️ Roadmap

- [x] Multi-timeframe technical analysis
- [x] Volume/Liquidity (RVOL) confirmation
- [x] Liquidity Trap & Stop-Hunt detection
- [x] DXY / Bond Yield correlation
- [x] AI Sentiment analysis (Gemini + web)
- [x] Indian F&O engine (6 strategies)
- [x] ATR-based Dynamic SL/TP (3 tiers)
- [x] Signal confidence gating (A/B/Skip)
- [x] Telegram premium signal format
- [x] SQLite signal history & post-mortem learning
- [ ] Daily performance digest (10 PM IST report)
- [ ] Multi-symbol correlation heatmap (avoid double risk)
- [ ] Support/Resistance zone auto-mapping
- [ ] Automated backtesting & indicator optimization

---

## ⚠️ Disclaimer

This project is for **educational and research purposes only**. Options trading involves significant risk. Past signal performance does not guarantee future results. Always do your own due diligence before trading.

---

## 📄 License

MIT License — feel free to fork and build on top of this.

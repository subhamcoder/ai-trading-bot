# ✅ Walkthrough: MT5 Bug Fixes + Indian F&O Options Engine

## What Was Fixed (Bugs)

### Bug 1 — MT5 returning 0 bars (XAUUSD/XAGUSD)
**Root cause**: Today is **Sunday** — Gold/Silver markets are closed. `mt5.copy_rates_from_pos` returned 0.  
**Fix in [market_tools.py](file:///c:/Projects/MT5/trading_bot/tools/market_tools.py)**:
- Added **1.5s retry** with `symbol_select` re-trigger
- Added **72-hour staleness check**: if last bar is older than 3 days, log `"market closed (weekend/holiday)"` and skip gracefully instead of a confusing silent skip

### Bug 2 — MT5 returning only 21 bars (BTCUSD/ETHUSD) → EMA200 = NaN → trend = NEUTRAL
**Root cause**: Only 100 M15 bars requested. EMA200 needs 200+ to be non-NaN. With NaN EMA200, trend = NEUTRAL → every symbol skipped.  
**Fix in [market_tools.py](file:///c:/Projects/MT5/trading_bot/tools/market_tools.py)**:
- [fetch_multi_timeframe](file:///c:/Projects/MT5/trading_bot/tools/market_tools.py#176-188): M15 → **300 bars**, H1 → **200 bars**, H4 → **100 bars**
- [fetch_ohlc](file:///c:/Projects/MT5/trading_bot/tools/market_tools.py#99-174) default raised to **500 bars**

### Bug 3 — Breeze NIFTY/BANKNIFTY insufficient data
**Root cause**: `days_back=3` for M15 = too few calendar days after weekends.  
**Fix in [breeze_tools.py](file:///c:/Projects/MT5/trading_bot/tools/breeze_tools.py)**: M15 → **10 days**, H1 → **20 days**, D1 → **90 days**

---

## What Was Built (F&O Engine)

### New File: [tools/breeze_fno_tools.py](file:///c:/Projects/MT5/trading_bot/tools/breeze_fno_tools.py)
A complete Indian Options analysis engine:

| Feature | Detail |
|:---|:---|
| **Expiry Calendar** | NIFTY → Thu weekly, SENSEX → Fri weekly, BANKNIFTY/MIDCAP → Monthly (last Thu). Tries Breeze API first, falls back to math. |
| **Options Chain** | Full CE + PE chain via Breeze `get_option_chain_quotes` |
| **OI Analysis** | PCR, Max Pain (seller's pinning level), Key Support/Resistance from OI concentration |
| **IV Rank** | 0-100% — tells if options are cheap (<35) or expensive (>65) |
| **6 Strategies** | See table below |
| **Lot Sizing** | Risk % of `ACCOUNT_BALANCE_INR`, lot size per NSE standards |
| **TP1/TP2/TP3 + SL** | On every strategy, in premium points |
| **Expiry Day Mode** | On expiry, only directional plays (Long Call/Put ATM) are recommended with explicit warning |

**6 Strategies and when they trigger:**
| Trend | IV Rank | Strategy |
|:---|:---|:---|
| BULLISH | Low (<35%) | Long Call (cheap to buy) |
| BULLISH | High (>65%) | Bull Call Spread (reduce cost) |
| BEARISH | Low (<35%) | Long Put (cheap to buy) |
| BEARISH | High (>65%) | Bear Put Spread (reduce cost) |
| NEUTRAL | High (>60%) | Iron Condor (collect premium) |
| NEUTRAL | Low (<40%) | Long Straddle (cheap volatility play) |
| **Expiry Day** | Any | Long Call/Put/Straddle ATM with warning |

### Updated: [agents/psychologist_agent.py](file:///c:/Projects/MT5/trading_bot/agents/psychologist_agent.py)
- [SignalDecision](file:///c:/Projects/MT5/trading_bot/agents/psychologist_agent.py#52-100) extended with **18 new optional F&O fields**: strategy type, all leg strikes & premiums, PCR, IV rank, max pain, lot sizing, breakevens
- New [analyze_fno_symbol()](file:///c:/Projects/MT5/trading_bot/agents/psychologist_agent.py#357-584) — 9-step F&O pipeline replacing [analyze_symbol()](file:///c:/Projects/MT5/trading_bot/agents/psychologist_agent.py#141-347) for Indian indices
- Includes **Breeze → OHLCResult converter** so [calculate_indicators()](file:///c:/Projects/MT5/trading_bot/tools/strategy_tools.py#86-176) works on Breeze data

### Updated: [telegram_notifier.py](file:///c:/Projects/MT5/trading_bot/telegram_notifier.py)
Premium F&O signal format includes:
- Strategy name + legs with strikes and premiums
- TP1 (50%), TP2 (75%), TP3 (max), SL — all in ₹/unit
- Max Profit and Max Loss in ₹ total (for your lot count)
- Breakeven levels (upper/lower)
- OI panel: PCR, IV Rank, Max Pain
- Lot sizing: X lots × lot_size qty, capital at risk in ₹
- Expiry day warning banner

### Updated: [pydantic_bot.py](file:///c:/Projects/MT5/trading_bot/pydantic_bot.py)
NIFTY50, BANKNIFTY, MIDCAPNIFTY, SENSEX are now automatically routed to [analyze_fno_symbol()](file:///c:/Projects/MT5/trading_bot/agents/psychologist_agent.py#357-584). All MT5 symbols continue using [analyze_symbol()](file:///c:/Projects/MT5/trading_bot/agents/psychologist_agent.py#141-347).

---

## Environment Variable Added

Add this to your [.env](file:///c:/Projects/MT5/trading_bot/.env) file:
```
ACCOUNT_BALANCE_INR=500000   # Your INR trading capital for F&O lot sizing
```

---

## What a NIFTY Signal Will Look Like in Telegram

```
🟢🔥 📈🔀 F&O SIGNAL #12 — NIFTY50
━━━━━━━━━━━━━━━━━━━━━━━━━
Strategy: Bull Call Spread
Expiry:   2026-04-03  |  Conf: 82% [A]
Spot:     22654.30    |  Session: Indian

📋 Legs:
  📈 BUY  22650 CE @ ₹148.50
  📉 SELL 22700 CE @ ₹82.00

💰 Net Debit (Cost):  ₹66.50/unit
━━━━━━━━━━━━━━━━━━━━━━━━━
🎯 TP1 (50%):  ₹99.75
🎯 TP2 (75%):  ₹116.38
🎯 TP3 (Max):  ₹133.00
⛔ SL (Exit):  ₹33.25

📈 Max Profit: ₹33/unit  (₹24,750 for 15 lots)
📉 Max Loss:   ₹67/unit  (₹50,250)
📐 Breakeven:  22716.50 (above)

━━━━━━━━━━━━━━━━━━━━━━━━━
📊 OI Analysis:
  🟢 PCR: 1.342  | IV Rank: 28%
  Max Pain: 22600

💼 Lot Sizing (15 lots × 50 qty):
  Capital at Risk: ₹7,500

🧠 Analyst Insight:
Bullish H1 trend confirmed by EMA cross. PCR of 1.34 shows
institutional Put writing = bullish bias. IV is cheap (28%),
BCS reduces cost vs outright call. Max pain at 22600 below entry.
━━━━━━━━━━━━━━━━━━━━━━━━━
⚠️ Options trading involves significant risk.
```

---

## Next Steps to Test
1. Add `ACCOUNT_BALANCE_INR=500000` to your [.env](file:///c:/Projects/MT5/trading_bot/.env)
2. Refresh your Breeze session token (expires daily)
3. Run the bot on a weekday during Indian session (9:15–3:30 IST):
   ```
   cd C:\Projects\MT5
   python -m trading_bot.pydantic_bot
   ```
4. For MT5 (XAUUSD/BTC), run during London session (1:30–10:30 PM IST)

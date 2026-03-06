# PEPE 1-Minute Scalping Backtest

Free and open source. No API key required. No paid subscriptions. Just run it.

This tool fetches real historical 1-minute candle data for PEPE/USD from CryptoCompare, computes technical indicators (Williams %R, RSI, ATR, TTM Squeeze), generates BUY/SELL signals using two different strategies, and tells you exactly how often each strategy would have been right.

---

## What This Is

A **backtesting engine** for short-term (scalping) signal strategies on meme coins. You can use it to:

- See how many BUY and SELL signals a strategy fires over a given period
- See what percentage of those signals were correct (price moved in the right direction within 5 candles)
- Compare a simple strategy vs a filtered strategy side by side
- Export every single signal with its timestamp, price, indicator values, and outcome to CSV or Excel

---

## Quick Start

**Step 1 — Install Python (3.8 or higher)**

Download from [python.org](https://www.python.org/downloads/) if you don't have it.

**Step 2 — Install the one dependency**

```bash
pip install openpyxl
```

**Step 3 — Run the backtest**

```bash
python3 backtest_export.py
```

That's it. It will:
1. Fetch the last 7 days of 1-minute PEPE/USD candles from CryptoCompare (free, no key needed)
2. Compute all indicators on every candle
3. Run both strategies and evaluate every signal
4. Save 4 output files in the same folder

---

## Output Files

| File | What's In It |
|---|---|
| `pepe_backtest_results.xlsx` | Excel workbook with a Summary sheet, all signals from both strategies, and the last 5,000 candles with every indicator value |
| `strategy1_wr7_rsi9_signals.csv` | Every signal fired by Strategy 1, with datetime, entry price, WR7, RSI9, ATR14, outcome price, % move, and WIN/LOSS |
| `strategy2_squeeze_signals.csv` | Same as above but for Strategy 2 (Squeeze-filtered) |
| `pepe_candles.csv` | Every candle with open, high, low, close, volume, WR7, RSI9, ATR14, squeeze_on flag, and momentum value |

---

## The Two Strategies

### Strategy 1 — WR7 + RSI9

The simplest version. Fires a signal whenever two indicators agree:

**BUY signal fires when:**
- Williams %R(7) drops below **-85** (price is in the oversold zone — sellers are exhausted)
- RSI(9) drops below **35** (momentum is weak — potential reversal up)

**SELL signal fires when:**
- Williams %R(7) rises above **-15** (price is in the overbought zone — buyers are exhausted)
- RSI(9) rises above **65** (momentum is strong but potentially overextended)

### Strategy 2 — WR7 + RSI9 + TTM Squeeze

Same as Strategy 1, but adds a **momentum direction filter** using the TTM Squeeze indicator. The idea is to avoid shorting into a pump or buying into a dump.

**BUY signal fires when:**
- WR7 < -85 AND RSI9 < 35 (same as Strategy 1)
- **AND** the TTM Squeeze momentum histogram is **positive** (price is actually turning up, not still falling)

**SELL signal fires when:**
- WR7 > -15 AND RSI9 > 65 (same as Strategy 1)
- **AND** the TTM Squeeze momentum histogram is **negative** (price is actually turning down, not still pumping)

---

## How to Read the Results

### Win Rate

A signal is counted as a **WIN** if price moved at least **0.3%** in the signal direction within the next **5 candles** (5 minutes on 1m data).

- A BUY WIN = price went up 0.3%+ within 5 minutes of the signal
- A SELL WIN = price went down 0.3%+ within 5 minutes of the signal

### What the Numbers Mean

```
Strategy 1: 1,366 signals, 27.3% win rate
Strategy 2:   185 signals, 23.2% win rate
```

- Strategy 1 fires a lot of signals (1,366 in 7 days = ~195 per day) but only 27% are correct
- Strategy 2 fires far fewer signals (86.5% reduction) but the win rate is actually slightly worse
- **Conclusion:** The TTM Squeeze filter does not improve accuracy on 1-minute PEPE data

### Why the Win Rate Is Low

27% sounds bad, but context matters:

1. **The 0.3% target in 5 minutes is strict.** PEPE moves in tiny increments. Many signals are directionally correct but don't hit 0.3% in exactly 5 candles.
2. **1-minute charts are noisy.** PEPE ranges and chops constantly. Most of the signals fire during sideways price action, not clean trends.
3. **No volume filter.** The biggest improvement would be to only take signals when volume is spiking above its 20-period average — this filters out the low-conviction ranging signals.

---

## How to Customize It

Open `backtest_export.py` in any text editor. The key parameters are near the bottom of the file:

```python
# Change the coin (must exist on CryptoCompare)
candles = fetch_all_candles("PEPE", days=90)

# Change the backtest parameters
sig1 = run_backtest(..., lookahead=5, target_pct=0.003, cooldown=3)
```

| Parameter | Default | What It Does |
|---|---|---|
| `days` | 90 | How many days of history to fetch (free tier gives ~7 days of 1m data) |
| `lookahead` | 5 | How many candles after the signal to check for a win |
| `target_pct` | 0.003 | How much price must move to count as a win (0.003 = 0.3%) |
| `cooldown` | 3 | Minimum candles between signals on the same symbol (prevents spam) |

To change the signal thresholds, edit the `signal_basic` function:

```python
def signal_basic(wr_val, rsi_val):
    if wr_val < -85 and rsi_val < 35:   return "BUY"   # change -85 and 35
    if wr_val > -15 and rsi_val > 65:   return "SELL"  # change -15 and 65
    return "IDLE"
```

To test a different coin, change `"PEPE"` to any symbol on CryptoCompare (e.g., `"DOGE"`, `"SHIB"`, `"BTC"`, `"SOL"`).

---

## Indicators Explained

### Williams %R (period 7)

Measures where the current close is relative to the highest high and lowest low over the last 7 candles. Ranges from -100 (most oversold) to 0 (most overbought).

- **Below -80:** Oversold — price is near the bottom of its recent range, potential bounce
- **Above -20:** Overbought — price is near the top of its recent range, potential pullback

We use period 7 (shorter than the standard 14) to make it more reactive on 1-minute charts.

### RSI (period 9)

Measures the speed and magnitude of recent price changes. Ranges from 0 to 100.

- **Below 30:** Oversold — selling pressure is exhausted
- **Above 70:** Overbought — buying pressure is exhausted

We use period 9 (shorter than the standard 14) for the same reason as WR7.

### ATR (period 14)

Average True Range — measures how much PEPE moves per candle on average over the last 14 candles. Used in the stop-loss calculator to set stops at a meaningful distance from entry (e.g., 1.5× ATR below entry for a long).

### TTM Squeeze

Combines Bollinger Bands and Keltner Channels to detect when volatility is compressed (the "squeeze") and which direction the breakout is likely to go.

- **Squeeze ON** (red dot on TradingView): Bollinger Bands are inside Keltner Channels — market is coiling, a big move is coming
- **Squeeze OFF** (green dot): Bollinger Bands expanded outside Keltner Channels — the breakout has started
- **Momentum histogram positive:** Bullish breakout in progress — don't short
- **Momentum histogram negative:** Bearish breakout in progress — don't buy

---

## Known Limitations

1. **CryptoCompare free tier limits 1-minute data to ~7 days.** For longer backtests you need a paid API key or a different data source.
2. **No slippage or fees modeled.** Real trades have spread, fees, and slippage. The actual win rate in live trading will be lower than what the backtest shows.
3. **No position sizing.** The backtest counts wins/losses equally regardless of how much you would have made or lost.
4. **PEPE only.** The script can be pointed at any CryptoCompare symbol but the default data and output files are PEPE-specific.

---

## Suggested Next Steps (PRs Welcome)

- [ ] Add volume confirmation filter (only trade when volume > 20-period average)
- [ ] Add EMA trend filter (only BUY above EMA9, only SELL below EMA9)
- [ ] Add proper P&L simulation with fees and slippage
- [ ] Add multi-coin batch backtest (run all symbols and compare)
- [ ] Add longer history support via paid API key option
- [ ] Add a simple chart output (matplotlib) showing signals on the price chart

---

## License

MIT — free to use, modify, distribute, and build on. No attribution required.

# PEPE 1-Minute Scalping Backtest

Free and open source. Use it, modify it, share it.

Backtests two signal strategies on PEPE/USD 1-minute candles fetched live from CryptoCompare:

- **Strategy 1** — Williams %R(7) + RSI(9) only
- **Strategy 2** — Williams %R(7) + RSI(9) + TTM Squeeze momentum confirmation

## Results (7 days, 10,080 candles, Feb 27 – Mar 6 2026)

| Strategy | Signals | Win Rate |
|---|---|---|
| WR7 + RSI9 | 1,366 | 27.3% |
| WR7 + RSI9 + TTM Squeeze | 185 | 23.2% |

**Finding:** The TTM Squeeze filter cuts signal count by 86.5% but does not improve win rate on 1-minute PEPE data. Volume confirmation is likely a better filter — PRs welcome.

## Files

| File | Description |
|---|---|
| `backtest_export.py` | Main script — fetches data, runs both strategies, exports all results |
| `backtest_pepe.py` | Quick terminal version — prints results only, no file export |
| `pepe_backtest_results.xlsx` | Excel workbook: summary + all signals + last 5,000 candles |
| `strategy1_wr7_rsi9_signals.csv` | All 1,366 Strategy 1 signals with win/loss |
| `strategy2_squeeze_signals.csv` | All 185 Strategy 2 signals with win/loss |
| `pepe_candles.csv` | All candles with WR7, RSI9, ATR14, squeeze_on, momentum columns |

## Requirements

```
Python 3.8+
openpyxl  (pip install openpyxl)
```

No API key required. CryptoCompare free tier is used.

## Usage

```bash
pip install openpyxl
python3 backtest_export.py
```

Fetches fresh candle data and regenerates all CSV/Excel output files.

## Signal Logic

**BUY:** WR7 < -85 AND RSI9 < 35
**SELL:** WR7 > -15 AND RSI9 > 65

**TTM Squeeze confirmation (Strategy 2):**
- BUY only fires if momentum histogram is positive (price moving up)
- SELL only fires if momentum histogram is negative (price moving down)

## Indicators

- **Williams %R (7)** — overbought/oversold oscillator
- **RSI (9)** — relative strength index
- **ATR (14)** — average true range (volatility)
- **TTM Squeeze** — Bollinger Bands vs Keltner Channels + linear regression momentum

## License

MIT — free to use, modify, and distribute.

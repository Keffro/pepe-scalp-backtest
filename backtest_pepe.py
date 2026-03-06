"""
backtest_pepe.py

Fetches 3 months of 1-minute PEPE candles from CryptoCompare,
then backtests two signal strategies:
  1. Current: WR7 + RSI9 only
  2. New:     WR7 + RSI9 + TTM Squeeze momentum confirmation

Signal evaluation:
  - BUY signal: did price rise >= 0.5% within next 5 candles?
  - SELL signal: did price fall >= 0.5% within next 5 candles?
  - Win = correct direction, Loss = wrong direction or stopped out
"""

import time
import json
import urllib.request
import math
import statistics
import sys

# ── Fetch candles ─────────────────────────────────────────────────────────────

def fetch_batch(fsym, toTs, limit=2000):
    url = f"https://min-api.cryptocompare.com/data/v2/histominute?fsym={fsym}&tsym=USD&limit={limit}&toTs={toTs}"
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            d = json.loads(r.read())
        if d.get("Response") != "Success":
            return []
        return d["Data"]["Data"]
    except Exception as e:
        print(f"  Fetch error: {e}")
        return []

def fetch_all_candles(fsym="PEPE", days=90):
    print(f"Fetching {days} days of {fsym} 1m candles from CryptoCompare...")
    now = int(time.time())
    target_start = now - days * 86400
    all_candles = []
    toTs = now

    while True:
        batch = fetch_batch(fsym, toTs)
        if not batch:
            break
        # Filter zero-volume candles at start (CryptoCompare pads with zeros)
        batch = [c for c in batch if c["close"] > 0]
        if not batch:
            break
        all_candles = batch + all_candles
        earliest = batch[0]["time"]
        print(f"  Got {len(all_candles):,} candles, earliest: {time.strftime('%Y-%m-%d %H:%M', time.gmtime(earliest))}")
        if earliest <= target_start:
            break
        toTs = earliest - 1
        time.sleep(0.3)  # be nice to the API

    # Trim to target window
    all_candles = [c for c in all_candles if c["time"] >= target_start]
    all_candles.sort(key=lambda x: x["time"])
    print(f"Total candles after trim: {len(all_candles):,}")
    return all_candles

# ── Indicators ────────────────────────────────────────────────────────────────

def williams_r(highs, lows, closes, period=7):
    results = [None] * len(closes)
    for i in range(period - 1, len(closes)):
        hh = max(highs[i - period + 1:i + 1])
        ll = min(lows[i - period + 1:i + 1])
        if hh == ll:
            results[i] = -50.0
        else:
            results[i] = ((hh - closes[i]) / (hh - ll)) * -100
    return results

def rsi(closes, period=9):
    results = [None] * len(closes)
    for i in range(period, len(closes)):
        gains = losses = 0
        for j in range(i - period + 1, i + 1):
            d = closes[j] - closes[j - 1]
            if d > 0:
                gains += d
            else:
                losses -= d
        ag = gains / period
        al = losses / period
        if al == 0:
            results[i] = 100.0
        else:
            results[i] = 100 - 100 / (1 + ag / al)
    return results

def ema(values, period):
    result = [None] * len(values)
    k = 2 / (period + 1)
    for i in range(len(values)):
        if values[i] is None:
            continue
        if result[i - 1] is None:
            # Seed with SMA
            if i >= period - 1:
                valid = [v for v in values[max(0, i - period + 1):i + 1] if v is not None]
                if len(valid) == period:
                    result[i] = sum(valid) / period
        else:
            result[i] = values[i] * k + result[i - 1] * (1 - k)
    return result

def ttm_squeeze(highs, lows, closes, bb_period=20, bb_mult=2.0, kc_period=20, kc_mult=1.5, mom_period=12):
    """
    TTM Squeeze:
    - squeeze_on: BB inside KC (low volatility, coiling)
    - squeeze_off: BB outside KC (breakout)
    - momentum: linear regression of (close - midpoint of BB/KC range)
    Returns: list of (squeeze_on: bool, momentum: float) per candle
    """
    n = len(closes)
    results = [(None, None)] * n

    for i in range(max(bb_period, kc_period, mom_period) + 5, n):
        # Bollinger Bands
        bb_slice = closes[i - bb_period + 1:i + 1]
        bb_mean = sum(bb_slice) / bb_period
        bb_std = math.sqrt(sum((x - bb_mean) ** 2 for x in bb_slice) / bb_period)
        bb_upper = bb_mean + bb_mult * bb_std
        bb_lower = bb_mean - bb_mult * bb_std

        # Keltner Channels (using True Range)
        kc_slice_h = highs[i - kc_period + 1:i + 1]
        kc_slice_l = lows[i - kc_period + 1:i + 1]
        kc_slice_c = closes[i - kc_period + 1:i + 1]
        kc_mean = sum(kc_slice_c) / kc_period
        trs = []
        for j in range(1, kc_period):
            tr = max(
                kc_slice_h[j] - kc_slice_l[j],
                abs(kc_slice_h[j] - kc_slice_c[j - 1]),
                abs(kc_slice_l[j] - kc_slice_c[j - 1])
            )
            trs.append(tr)
        atr_val = sum(trs) / len(trs) if trs else 0
        kc_upper = kc_mean + kc_mult * atr_val
        kc_lower = kc_mean - kc_mult * atr_val

        squeeze_on = (bb_upper < kc_upper) and (bb_lower > kc_lower)

        # Momentum: value of close relative to midpoint of highest high / lowest low over mom_period
        mom_slice_h = highs[i - mom_period + 1:i + 1]
        mom_slice_l = lows[i - mom_period + 1:i + 1]
        mom_slice_c = closes[i - mom_period + 1:i + 1]
        delta = closes[i] - (max(mom_slice_h) + min(mom_slice_l)) / 2
        # Simple linear regression of delta over mom_period
        xs = list(range(mom_period))
        ys = [closes[i - mom_period + 1 + j] - (max(mom_slice_h) + min(mom_slice_l)) / 2 for j in range(mom_period)]
        x_mean = sum(xs) / mom_period
        y_mean = sum(ys) / mom_period
        num = sum((xs[j] - x_mean) * (ys[j] - y_mean) for j in range(mom_period))
        den = sum((xs[j] - x_mean) ** 2 for j in range(mom_period))
        slope = num / den if den != 0 else 0
        momentum = slope  # positive = bullish, negative = bearish

        results[i] = (squeeze_on, momentum)

    return results

# ── Signal logic ──────────────────────────────────────────────────────────────

def signal_basic(wr_val, rsi_val):
    if wr_val is None or rsi_val is None:
        return "IDLE"
    if wr_val < -85 and rsi_val < 35:
        return "BUY"
    if wr_val > -15 and rsi_val > 65:
        return "SELL"
    return "IDLE"

def signal_squeeze(wr_val, rsi_val, squeeze_on, momentum):
    if wr_val is None or rsi_val is None or squeeze_on is None:
        return "IDLE"
    # BUY: oversold + momentum turning up (squeeze fired or momentum positive)
    if wr_val < -85 and rsi_val < 35:
        if momentum is not None and momentum > 0:
            return "BUY"
        return "IDLE"  # oversold but momentum still down — wait
    # SELL: overbought + momentum turning down
    if wr_val > -15 and rsi_val > 65:
        if momentum is not None and momentum < 0:
            return "SELL"
        return "IDLE"  # overbought but momentum still up — don't short the pump
    return "IDLE"

# ── Backtest ──────────────────────────────────────────────────────────────────

def evaluate_signal(candles, signal_idx, direction, lookahead=5, target_pct=0.003):
    """
    Returns True (win) if price moved target_pct in the signal direction
    within lookahead candles.
    """
    entry_price = candles[signal_idx]["close"]
    for j in range(1, lookahead + 1):
        if signal_idx + j >= len(candles):
            break
        future_close = candles[signal_idx + j]["close"]
        if direction == "BUY":
            if (future_close - entry_price) / entry_price >= target_pct:
                return True
        else:  # SELL
            if (entry_price - future_close) / entry_price >= target_pct:
                return True
    return False

def run_backtest(candles, use_squeeze=False, lookahead=5, target_pct=0.003, cooldown=3):
    closes = [c["close"] for c in candles]
    highs  = [c["high"]  for c in candles]
    lows   = [c["low"]   for c in candles]

    wr_vals  = williams_r(highs, lows, closes, period=7)
    rsi_vals = rsi(closes, period=9)
    squeeze_data = ttm_squeeze(highs, lows, closes) if use_squeeze else [(None, None)] * len(candles)

    signals = {"BUY": [], "SELL": []}
    last_signal = {"BUY": -999, "SELL": -999}
    prev_sig = "IDLE"

    for i in range(50, len(candles) - lookahead):
        sq_on, mom = squeeze_data[i]

        if use_squeeze:
            sig = signal_squeeze(wr_vals[i], rsi_vals[i], sq_on, mom)
        else:
            sig = signal_basic(wr_vals[i], rsi_vals[i])

        if sig in ("BUY", "SELL") and sig != prev_sig:
            if i - last_signal[sig] >= cooldown:
                win = evaluate_signal(candles, i, sig, lookahead, target_pct)
                signals[sig].append({
                    "idx": i,
                    "time": candles[i]["time"],
                    "price": closes[i],
                    "wr7": wr_vals[i],
                    "rsi9": rsi_vals[i],
                    "win": win,
                })
                last_signal[sig] = i
        prev_sig = sig

    return signals

def print_results(label, signals, candles):
    print(f"\n{'='*60}")
    print(f"  {label}")
    print(f"{'='*60}")
    total_buy  = len(signals["BUY"])
    total_sell = len(signals["SELL"])
    win_buy    = sum(1 for s in signals["BUY"]  if s["win"])
    win_sell   = sum(1 for s in signals["SELL"] if s["win"])
    total      = total_buy + total_sell
    total_wins = win_buy + win_sell

    print(f"  BUY  signals: {total_buy:4d}  |  Wins: {win_buy:4d}  |  Win rate: {win_buy/total_buy*100:.1f}%" if total_buy else "  BUY  signals:    0")
    print(f"  SELL signals: {total_sell:4d}  |  Wins: {win_sell:4d}  |  Win rate: {win_sell/total_sell*100:.1f}%" if total_sell else "  SELL signals:    0")
    print(f"  TOTAL:        {total:4d}  |  Wins: {total_wins:4d}  |  Win rate: {total_wins/total*100:.1f}%" if total else "  TOTAL: 0")

    # Show 5 worst false signals (SELL during pumps)
    false_sells = [s for s in signals["SELL"] if not s["win"]]
    if false_sells:
        print(f"\n  Sample false SELL signals ({min(5,len(false_sells))} of {len(false_sells)}):")
        for s in false_sells[:5]:
            t = time.strftime("%Y-%m-%d %H:%M", time.gmtime(s["time"]))
            print(f"    {t}  price={s['price']:.8f}  WR7={s['wr7']:.1f}  RSI9={s['rsi9']:.1f}")

# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    candles = fetch_all_candles("PEPE", days=90)

    if len(candles) < 1000:
        print("Not enough candle data — check API limits")
        sys.exit(1)

    print(f"\nBacktesting on {len(candles):,} candles ({len(candles)/1440:.1f} days)")
    print(f"Date range: {time.strftime('%Y-%m-%d', time.gmtime(candles[0]['time']))} → {time.strftime('%Y-%m-%d', time.gmtime(candles[-1]['time']))}")

    print("\nRunning Strategy 1: WR7 + RSI9 only...")
    sig1 = run_backtest(candles, use_squeeze=False, lookahead=5, target_pct=0.003, cooldown=3)
    print_results("Strategy 1: WR7 + RSI9 only", sig1, candles)

    print("\nRunning Strategy 2: WR7 + RSI9 + TTM Squeeze momentum...")
    sig2 = run_backtest(candles, use_squeeze=True, lookahead=5, target_pct=0.003, cooldown=3)
    print_results("Strategy 2: WR7 + RSI9 + TTM Squeeze", sig2, candles)

    print("\n\nComparison Summary:")
    print("-" * 60)
    t1 = len(sig1["BUY"]) + len(sig1["SELL"])
    t2 = len(sig2["BUY"]) + len(sig2["SELL"])
    w1 = sum(1 for s in sig1["BUY"] + sig1["SELL"] if s["win"])
    w2 = sum(1 for s in sig2["BUY"] + sig2["SELL"] if s["win"])
    print(f"  Strategy 1: {t1} signals, {w1/t1*100:.1f}% win rate" if t1 else "  Strategy 1: 0 signals")
    print(f"  Strategy 2: {t2} signals, {w2/t2*100:.1f}% win rate" if t2 else "  Strategy 2: 0 signals")
    if t1 and t2:
        reduction = (t1 - t2) / t1 * 100
        wr_improvement = (w2/t2 - w1/t1) * 100 if t2 else 0
        print(f"\n  Signal reduction: {reduction:.1f}% fewer signals with Squeeze filter")
        print(f"  Win rate change:  {wr_improvement:+.1f}% with Squeeze filter")
        print(f"\n  Verdict: {'Squeeze filter IMPROVES accuracy' if wr_improvement > 0 else 'Squeeze filter does NOT improve accuracy'}")

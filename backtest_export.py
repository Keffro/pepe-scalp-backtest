"""
backtest_export.py

Re-runs the full PEPE backtest and exports:
  1. pepe_candles.csv          — all 10,080 1-minute candles with indicators
  2. strategy1_signals.csv     — all WR7+RSI9 signals with win/loss
  3. strategy2_signals.csv     — all WR7+RSI9+Squeeze signals with win/loss
  4. backtest_results.xlsx     — all sheets in one Excel workbook
"""

import time
import json
import urllib.request
import math
import csv
import sys

try:
    import openpyxl
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False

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
    print(f"Fetching {days} days of {fsym} 1m candles...")
    now = int(time.time())
    target_start = now - days * 86400
    all_candles = []
    toTs = now

    while True:
        batch = fetch_batch(fsym, toTs)
        if not batch:
            break
        batch = [c for c in batch if c["close"] > 0]
        # Normalize volume key
        for c in batch:
            if "volumeto" in c and "volume" not in c:
                c["volume"] = c["volumeto"]
        if not batch:
            break
        all_candles = batch + all_candles
        earliest = batch[0]["time"]
        print(f"  {len(all_candles):,} candles, earliest: {time.strftime('%Y-%m-%d %H:%M', time.gmtime(earliest))}")
        if earliest <= target_start:
            break
        toTs = earliest - 1
        time.sleep(0.3)

    all_candles = [c for c in all_candles if c["time"] >= target_start]
    # Ensure volume key exists
    for c in all_candles:
        if "volume" not in c:
            c["volume"] = c.get("volumeto", 0)
    all_candles.sort(key=lambda x: x["time"])
    print(f"Total: {len(all_candles):,} candles")
    return all_candles

# ── Indicators ────────────────────────────────────────────────────────────────

def williams_r(highs, lows, closes, period=7):
    results = [None] * len(closes)
    for i in range(period - 1, len(closes)):
        hh = max(highs[i - period + 1:i + 1])
        ll = min(lows[i - period + 1:i + 1])
        results[i] = -50.0 if hh == ll else ((hh - closes[i]) / (hh - ll)) * -100
    return results

def rsi(closes, period=9):
    results = [None] * len(closes)
    for i in range(period, len(closes)):
        gains = losses = 0
        for j in range(i - period + 1, i + 1):
            d = closes[j] - closes[j - 1]
            if d > 0: gains += d
            else: losses -= d
        ag = gains / period
        al = losses / period
        results[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return results

def atr(highs, lows, closes, period=14):
    results = [None] * len(closes)
    for i in range(period, len(closes)):
        trs = []
        for j in range(i - period + 1, i + 1):
            tr = max(highs[j] - lows[j],
                     abs(highs[j] - closes[j-1]),
                     abs(lows[j] - closes[j-1]))
            trs.append(tr)
        results[i] = sum(trs) / period
    return results

def ttm_squeeze(highs, lows, closes, bb_period=20, bb_mult=2.0, kc_period=20, kc_mult=1.5, mom_period=12):
    n = len(closes)
    squeeze_on_arr = [None] * n
    momentum_arr   = [None] * n

    for i in range(max(bb_period, kc_period, mom_period) + 5, n):
        bb_slice = closes[i - bb_period + 1:i + 1]
        bb_mean  = sum(bb_slice) / bb_period
        bb_std   = math.sqrt(sum((x - bb_mean) ** 2 for x in bb_slice) / bb_period)
        bb_upper = bb_mean + bb_mult * bb_std
        bb_lower = bb_mean - bb_mult * bb_std

        kc_slice_h = highs[i - kc_period + 1:i + 1]
        kc_slice_l = lows[i - kc_period + 1:i + 1]
        kc_slice_c = closes[i - kc_period + 1:i + 1]
        kc_mean    = sum(kc_slice_c) / kc_period
        trs = [max(kc_slice_h[j] - kc_slice_l[j],
                   abs(kc_slice_h[j] - kc_slice_c[j-1]),
                   abs(kc_slice_l[j] - kc_slice_c[j-1]))
               for j in range(1, kc_period)]
        atr_val  = sum(trs) / len(trs) if trs else 0
        kc_upper = kc_mean + kc_mult * atr_val
        kc_lower = kc_mean - kc_mult * atr_val

        squeeze_on = (bb_upper < kc_upper) and (bb_lower > kc_lower)

        mom_slice_h = highs[i - mom_period + 1:i + 1]
        mom_slice_l = lows[i - mom_period + 1:i + 1]
        midpoint    = (max(mom_slice_h) + min(mom_slice_l)) / 2
        xs = list(range(mom_period))
        ys = [closes[i - mom_period + 1 + j] - midpoint for j in range(mom_period)]
        x_mean = sum(xs) / mom_period
        y_mean = sum(ys) / mom_period
        num = sum((xs[j] - x_mean) * (ys[j] - y_mean) for j in range(mom_period))
        den = sum((xs[j] - x_mean) ** 2 for j in range(mom_period))
        momentum = num / den if den != 0 else 0

        squeeze_on_arr[i] = squeeze_on
        momentum_arr[i]   = momentum

    return squeeze_on_arr, momentum_arr

# ── Signal logic ──────────────────────────────────────────────────────────────

def signal_basic(wr_val, rsi_val):
    if wr_val is None or rsi_val is None: return "IDLE"
    if wr_val < -85 and rsi_val < 35:    return "BUY"
    if wr_val > -15 and rsi_val > 65:    return "SELL"
    return "IDLE"

def signal_squeeze(wr_val, rsi_val, sq_on, mom):
    if any(v is None for v in [wr_val, rsi_val, sq_on, mom]): return "IDLE"
    if wr_val < -85 and rsi_val < 35:
        return "BUY" if mom > 0 else "IDLE"
    if wr_val > -15 and rsi_val > 65:
        return "SELL" if mom < 0 else "IDLE"
    return "IDLE"

def evaluate_signal(candles, idx, direction, lookahead=5, target_pct=0.003):
    entry = candles[idx]["close"]
    for j in range(1, lookahead + 1):
        if idx + j >= len(candles): break
        fut = candles[idx + j]["close"]
        if direction == "BUY"  and (fut - entry) / entry >= target_pct: return True
        if direction == "SELL" and (entry - fut) / entry >= target_pct: return True
    return False

def run_backtest(candles, wr_vals, rsi_vals, atr_vals, sq_on_arr, mom_arr,
                 use_squeeze=False, lookahead=5, target_pct=0.003, cooldown=3):
    signals = []
    last_signal = {"BUY": -999, "SELL": -999}
    prev_sig = "IDLE"

    for i in range(50, len(candles) - lookahead):
        if use_squeeze:
            sig = signal_squeeze(wr_vals[i], rsi_vals[i], sq_on_arr[i], mom_arr[i])
        else:
            sig = signal_basic(wr_vals[i], rsi_vals[i])

        if sig in ("BUY", "SELL") and sig != prev_sig:
            if i - last_signal[sig] >= cooldown:
                win = evaluate_signal(candles, i, sig, lookahead, target_pct)
                entry = candles[i]["close"]
                # Find actual outcome price
                outcome_price = candles[min(i + lookahead, len(candles)-1)]["close"]
                pct_move = (outcome_price - entry) / entry * 100

                signals.append({
                    "datetime_utc":  time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(candles[i]["time"])),
                    "unix_time":     candles[i]["time"],
                    "signal":        sig,
                    "entry_price":   entry,
                    "wr7":           round(wr_vals[i], 2) if wr_vals[i] else None,
                    "rsi9":          round(rsi_vals[i], 2) if rsi_vals[i] else None,
                    "atr14":         round(atr_vals[i], 10) if atr_vals[i] else None,
                    "squeeze_on":    sq_on_arr[i],
                    "momentum":      round(mom_arr[i], 10) if mom_arr[i] else None,
                    "outcome_price": outcome_price,
                    "pct_move_5c":   round(pct_move, 4),
                    "win":           win,
                    "result":        "WIN" if win else "LOSS",
                })
                last_signal[sig] = i
        prev_sig = sig

    return signals

# ── CSV export ────────────────────────────────────────────────────────────────

def export_candles_csv(candles, wr_vals, rsi_vals, atr_vals, sq_on_arr, mom_arr, path):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["datetime_utc", "unix_time", "open", "high", "low", "close", "volume",
                    "wr7", "rsi9", "atr14", "squeeze_on", "momentum"])
        for i, c in enumerate(candles):
            w.writerow([
                time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(c["time"])),
                c["time"], c["open"], c["high"], c["low"], c["close"], c["volume"],
                round(wr_vals[i], 4) if wr_vals[i] is not None else "",
                round(rsi_vals[i], 4) if rsi_vals[i] is not None else "",
                round(atr_vals[i], 12) if atr_vals[i] is not None else "",
                sq_on_arr[i] if sq_on_arr[i] is not None else "",
                round(mom_arr[i], 12) if mom_arr[i] is not None else "",
            ])
    print(f"  Saved: {path}")

def export_signals_csv(signals, path):
    if not signals:
        print(f"  No signals to export: {path}")
        return
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=signals[0].keys())
        w.writeheader()
        w.writerows(signals)
    print(f"  Saved: {path} ({len(signals)} signals)")

def export_excel(candles, wr_vals, rsi_vals, atr_vals, sq_on_arr, mom_arr,
                 sig1, sig2, path):
    if not HAS_OPENPYXL:
        print("  openpyxl not available, skipping Excel export")
        return

    wb = openpyxl.Workbook()

    # Summary sheet
    ws = wb.active
    ws.title = "Summary"
    t1 = len(sig1); t2 = len(sig2)
    w1 = sum(1 for s in sig1 if s["win"]); w2 = sum(1 for s in sig2 if s["win"])
    b1 = [s for s in sig1 if s["signal"]=="BUY"]; s1 = [s for s in sig1 if s["signal"]=="SELL"]
    b2 = [s for s in sig2 if s["signal"]=="BUY"]; s2 = [s for s in sig2 if s["signal"]=="SELL"]

    rows = [
        ["PEPE 1-Minute Backtest — 90 Days", ""],
        ["Generated", time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())],
        ["Candles", len(candles)],
        ["Date Range", f"{time.strftime('%Y-%m-%d', time.gmtime(candles[0]['time']))} → {time.strftime('%Y-%m-%d', time.gmtime(candles[-1]['time']))}"],
        ["", ""],
        ["Metric", "Strategy 1: WR7+RSI9", "Strategy 2: WR7+RSI9+Squeeze"],
        ["Total Signals", t1, t2],
        ["BUY Signals",  len(b1), len(b2)],
        ["SELL Signals", len(s1), len(s2)],
        ["Total Wins",   w1, w2],
        ["Overall Win Rate", f"{w1/t1*100:.1f}%" if t1 else "N/A", f"{w2/t2*100:.1f}%" if t2 else "N/A"],
        ["BUY Win Rate",  f"{sum(1 for s in b1 if s['win'])/len(b1)*100:.1f}%" if b1 else "N/A",
                          f"{sum(1 for s in b2 if s['win'])/len(b2)*100:.1f}%" if b2 else "N/A"],
        ["SELL Win Rate", f"{sum(1 for s in s1 if s['win'])/len(s1)*100:.1f}%" if s1 else "N/A",
                          f"{sum(1 for s in s2 if s['win'])/len(s2)*100:.1f}%" if s2 else "N/A"],
        ["Signal Reduction", "", f"{(t1-t2)/t1*100:.1f}% fewer signals" if t1 else ""],
        ["Win Rate Change", "", f"{(w2/t2-w1/t1)*100:+.1f}%" if t1 and t2 else ""],
        ["", ""],
        ["Parameters", ""],
        ["WR7 BUY threshold", "< -85"],
        ["RSI9 BUY threshold", "< 35"],
        ["WR7 SELL threshold", "> -15"],
        ["RSI9 SELL threshold", "> 65"],
        ["Lookahead candles", 5],
        ["Target move (win)", "0.3%"],
        ["Signal cooldown", "3 candles"],
    ]
    for row in rows:
        ws.append(row)

    # Strategy 1 signals
    if sig1:
        ws1 = wb.create_sheet("Strategy1_WR7_RSI9")
        ws1.append(list(sig1[0].keys()))
        for s in sig1:
            ws1.append(list(s.values()))

    # Strategy 2 signals
    if sig2:
        ws2 = wb.create_sheet("Strategy2_Squeeze")
        ws2.append(list(sig2[0].keys()))
        for s in sig2:
            ws2.append(list(s.values()))

    # Candles sheet (last 5000 to keep file size reasonable)
    wsc = wb.create_sheet("Candles_Last5000")
    wsc.append(["datetime_utc","unix_time","open","high","low","close","volume",
                "wr7","rsi9","atr14","squeeze_on","momentum"])
    for i, c in enumerate(candles[-5000:]):
        idx = len(candles) - 5000 + i
        wsc.append([
            time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(c["time"])),
            c["time"], c["open"], c["high"], c["low"], c["close"], c["volume"],
            round(wr_vals[idx], 4) if wr_vals[idx] is not None else "",
            round(rsi_vals[idx], 4) if rsi_vals[idx] is not None else "",
            round(atr_vals[idx], 12) if atr_vals[idx] is not None else "",
            sq_on_arr[idx] if sq_on_arr[idx] is not None else "",
            round(mom_arr[idx], 12) if mom_arr[idx] is not None else "",
        ])

    wb.save(path)
    print(f"  Saved: {path}")

# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    candles = fetch_all_candles("PEPE", days=90)

    if len(candles) < 1000:
        print("Not enough data")
        sys.exit(1)

    closes = [c["close"] for c in candles]
    highs  = [c["high"]  for c in candles]
    lows   = [c["low"]   for c in candles]

    print("Computing indicators...")
    wr_vals  = williams_r(highs, lows, closes, 7)
    rsi_vals = rsi(closes, 9)
    atr_vals = atr(highs, lows, closes, 14)
    sq_on_arr, mom_arr = ttm_squeeze(highs, lows, closes)
    print("  Done.")

    print("Running Strategy 1: WR7 + RSI9...")
    sig1 = run_backtest(candles, wr_vals, rsi_vals, atr_vals, sq_on_arr, mom_arr,
                        use_squeeze=False)
    print(f"  {len(sig1)} signals")

    print("Running Strategy 2: WR7 + RSI9 + TTM Squeeze...")
    sig2 = run_backtest(candles, wr_vals, rsi_vals, atr_vals, sq_on_arr, mom_arr,
                        use_squeeze=True)
    print(f"  {len(sig2)} signals")

    print("\nExporting files...")
    export_candles_csv(candles, wr_vals, rsi_vals, atr_vals, sq_on_arr, mom_arr,
                       "/home/ubuntu/pepe_candles.csv")
    export_signals_csv(sig1, "/home/ubuntu/strategy1_wr7_rsi9_signals.csv")
    export_signals_csv(sig2, "/home/ubuntu/strategy2_squeeze_signals.csv")
    export_excel(candles, wr_vals, rsi_vals, atr_vals, sq_on_arr, mom_arr,
                 sig1, sig2, "/home/ubuntu/pepe_backtest_results.xlsx")

    # Print summary
    t1 = len(sig1); t2 = len(sig2)
    w1 = sum(1 for s in sig1 if s["win"]); w2 = sum(1 for s in sig2 if s["win"])
    print(f"""
============================================================
  BACKTEST RESULTS — PEPE 1m — {len(candles):,} candles
  {time.strftime('%Y-%m-%d', time.gmtime(candles[0]['time']))} → {time.strftime('%Y-%m-%d', time.gmtime(candles[-1]['time']))}
============================================================

  Strategy 1 (WR7 + RSI9):
    Total signals : {t1}
    BUY  signals  : {len([s for s in sig1 if s['signal']=='BUY'])}  wins: {sum(1 for s in sig1 if s['signal']=='BUY' and s['win'])}  ({sum(1 for s in sig1 if s['signal']=='BUY' and s['win'])/max(1,len([s for s in sig1 if s['signal']=='BUY']))*100:.1f}%)
    SELL signals  : {len([s for s in sig1 if s['signal']=='SELL'])}  wins: {sum(1 for s in sig1 if s['signal']=='SELL' and s['win'])}  ({sum(1 for s in sig1 if s['signal']=='SELL' and s['win'])/max(1,len([s for s in sig1 if s['signal']=='SELL']))*100:.1f}%)
    Overall win % : {w1/t1*100:.1f}%

  Strategy 2 (WR7 + RSI9 + TTM Squeeze):
    Total signals : {t2}
    BUY  signals  : {len([s for s in sig2 if s['signal']=='BUY'])}  wins: {sum(1 for s in sig2 if s['signal']=='BUY' and s['win'])}  ({sum(1 for s in sig2 if s['signal']=='BUY' and s['win'])/max(1,len([s for s in sig2 if s['signal']=='BUY']))*100:.1f}%)
    SELL signals  : {len([s for s in sig2 if s['signal']=='SELL'])}  wins: {sum(1 for s in sig2 if s['signal']=='SELL' and s['win'])}  ({sum(1 for s in sig2 if s['signal']=='SELL' and s['win'])/max(1,len([s for s in sig2 if s['signal']=='SELL']))*100:.1f}%)
    Overall win % : {w2/t2*100:.1f}%

  Signal reduction : {(t1-t2)/t1*100:.1f}% fewer signals with Squeeze
  Win rate change  : {(w2/t2-w1/t1)*100:+.1f}%
  Verdict          : {'Squeeze IMPROVES accuracy' if w2/t2 > w1/t1 else 'Squeeze does NOT improve accuracy — need different approach'}
============================================================
""")

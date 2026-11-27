"""
Price Action Pro — Python reference implementation & backtester.

A bar-by-bar port of pine/price_action_pro.pine so the signal / SL / TP logic can be
tested and tuned on any OHLCV data outside TradingView.

Usage:
    python pa_pro.py data.csv                 # CSV with open,high,low,close[,volume] columns
    python pa_pro.py --sample                 # bundled sample data (pip install backtesting)
    python pa_pro.py data.csv --min-score 5 --sl-mode swing --trades
    python pa_pro.py --sample --breakdown     # which confluence factors helped on this data

Fill model (identical to the Pine script):
  * Entry at the close of the signal bar.
  * Exits are checked from the next bar on. If a bar touches both the stop and a
    target, the stop is assumed to fill first (conservative).
"""
from __future__ import annotations

import argparse
import math
from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd


# ─────────────────────────────────────────────────────────────────────────────
# Parameters (mirror the Pine inputs)
# ─────────────────────────────────────────────────────────────────────────────
@dataclass
class Params:
    pivot_len: int = 5
    max_zones: int = 12
    zone_half_atr: float = 0.25
    zone_tol_atr: float = 0.10
    use_pin: bool = True
    pin_wick: float = 0.60
    use_eng: bool = True
    use_ib: bool = True
    use_sweep: bool = True
    min_range_atr: float = 0.5
    min_score: int = 4
    ema_len: int = 200
    req_trend: bool = True
    req_zone: bool = False
    vol_len: int = 20
    vol_mult: float = 1.3
    cooldown: int = 3
    sl_mode: str = "candle"          # candle | swing | atr
    sl_buf_atr: float = 0.2
    sl_atr_mult: float = 1.5
    min_risk_atr: float = 0.5
    max_risk_atr: float = 3.0
    tp1_r: float = 1.0
    tp1_pct: int = 33
    tp2_r: float = 2.0
    tp2_pct: int = 33
    tp3_r: float = 3.0
    be_after_tp1: bool = True
    trail_tp2: bool = True
    opp_exit: bool = True
    max_bars: int = 0


@dataclass
class Zone:
    top: float
    bot: float
    hits: int
    last_bar: int


@dataclass
class Trade:
    dir: int
    entry_bar: int
    entry: float
    sl: float
    risk: float
    tp1: float
    tp2: float
    tp3: float
    score: int
    triggers: str
    flags: dict = field(default_factory=dict)
    stage: int = 0
    rem: float = 1.0
    booked: float = 0.0
    exit_bar: int | None = None
    exit_price: float | None = None
    reason: str = ""


@dataclass
class Result:
    trades: list[Trade] = field(default_factory=list)

    @property
    def r(self) -> np.ndarray:
        return np.array([t.booked for t in self.trades])

    def summary(self) -> dict:
        r = self.r
        n = len(r)
        if n == 0:
            return {"trades": 0}
        wins, losses = r[r > 1e-9], r[r < -1e-9]
        eq = np.cumsum(r)
        dd = np.max(np.maximum.accumulate(np.concatenate([[0], eq])) - np.concatenate([[0], eq]))
        return {
            "trades": n,
            "win_rate": round(100 * len(wins) / max(1, len(wins) + len(losses)), 1),
            "tp1_rate": round(100 * sum(t.stage >= 1 for t in self.trades) / n, 1),
            "tp3_rate": round(100 * sum(t.stage >= 3 for t in self.trades) / n, 1),
            "profit_factor": round(float(wins.sum() / -losses.sum()), 2) if len(losses) else float("inf"),
            "net_R": round(float(r.sum()), 2),
            "avg_R": round(float(r.mean()), 3),
            "max_dd_R": round(float(dd), 2),
        }


# ─────────────────────────────────────────────────────────────────────────────
# Indicator helpers (TradingView-compatible)
# ─────────────────────────────────────────────────────────────────────────────
def rma(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full_like(x, np.nan, dtype=float)
    if len(x) < n:
        return out
    out[n - 1] = np.nanmean(x[:n])
    a = 1.0 / n
    for i in range(n, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def ema(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full_like(x, np.nan, dtype=float)
    if len(x) < n:
        return out
    out[n - 1] = x[:n].mean()
    a = 2.0 / (n + 1)
    for i in range(n, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def pivots(h: np.ndarray, l: np.ndarray, n: int):
    """Value at bar i is the pivot confirmed AT bar i (located at i - n), else NaN."""
    ph = np.full(len(h), np.nan)
    pl = np.full(len(l), np.nan)
    for i in range(2 * n, len(h)):
        c = i - n
        wh, wl = h[c - n:i + 1], l[c - n:i + 1]
        if h[c] == wh.max() and h[c] > h[c - n:c].max() and h[c] > h[c + 1:i + 1].max():
            ph[i] = h[c]
        if l[c] == wl.min() and l[c] < l[c - n:c].min() and l[c] < l[c + 1:i + 1].min():
            pl[i] = l[c]
    return ph, pl


# ─────────────────────────────────────────────────────────────────────────────
# Engine
# ─────────────────────────────────────────────────────────────────────────────
def run(df: pd.DataFrame, p: Params = Params()) -> Result:
    o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    v = df["volume"].to_numpy(float) if "volume" in df else np.full(len(c), np.nan)
    n = len(c)

    prev_c = np.concatenate([[np.nan], c[:-1]])
    tr_ = np.nanmax(np.vstack([h - l, np.abs(h - prev_c), np.abs(l - prev_c)]), axis=0)
    atr = rma(tr_, 14)
    trend_ema = ema(c, p.ema_len)
    vol_avg = pd.Series(v).rolling(p.vol_len).mean().to_numpy()
    ph, pl = pivots(h, l, p.pivot_len)

    rng = h - l
    body = np.abs(c - o)
    up_w = h - np.maximum(o, c)
    dn_w = np.minimum(o, c) - l

    p1 = p.tp1_pct / 100
    p2 = min(p.tp2_pct / 100, 1 - p1)

    sw_high = sw_low = math.nan
    sw_high_bar = sw_low_bar = 0
    sw_high_broken = sw_low_broken = True
    trend = 0
    zones: list[Zone] = []
    last_sig = -10**9
    tr: Trade | None = None
    res = Result()

    def close_trade(t: Trade, px: float, i: int, reason: str):
        t.booked += t.rem * (px - t.entry) * t.dir / t.risk
        t.rem = 0.0
        t.exit_bar, t.exit_price, t.reason = i, px, reason
        res.trades.append(t)

    def add_zone(lvl: float, bi: int, hw: float):
        for z in zones:
            if z.bot - hw <= lvl <= z.top + hw:
                mid = (z.top + z.bot) / 2
                new_mid = (mid * z.hits + lvl) / (z.hits + 1)
                z.top, z.bot = new_mid + hw, new_mid - hw
                z.hits += 1
                z.last_bar = bi
                return
        zones.append(Zone(lvl + hw, lvl - hw, 1, bi))
        if len(zones) > p.max_zones:
            zones.pop(min(range(len(zones)), key=lambda k: zones[k].last_bar))

    for i in range(2, n):
        a = atr[i]
        if np.isnan(a):
            continue
        big = rng[i] >= p.min_range_atr * a and rng[i] > 0
        cpos = (c[i] - l[i]) / rng[i] if rng[i] > 0 else 0.5

        # ── structure
        if not np.isnan(ph[i]):
            sw_high, sw_high_bar, sw_high_broken = ph[i], i - p.pivot_len, False
        if not np.isnan(pl[i]):
            sw_low, sw_low_bar, sw_low_broken = pl[i], i - p.pivot_len, False

        sweep_bull = p.use_sweep and not sw_low_broken and l[i] < sw_low and c[i] > sw_low and cpos >= 0.5 and big
        sweep_bear = p.use_sweep and not sw_high_broken and h[i] > sw_high and c[i] < sw_high and cpos <= 0.5 and big

        if not sw_high_broken and c[i] > sw_high:
            trend, sw_high_broken = 1, True
        if not sw_low_broken and c[i] < sw_low:
            trend, sw_low_broken = -1, True

        # ── zones
        tol = a * p.zone_tol_atr
        at_sup = at_res = False
        near_res = near_sup = math.nan
        for z in zones:
            if l[i] <= z.top + tol and c[i] > z.bot and c[i - 1] > z.bot:
                at_sup = True
            if h[i] >= z.bot - tol and c[i] < z.top and c[i - 1] < z.top:
                at_res = True
            if z.bot > c[i]:
                near_res = z.bot if math.isnan(near_res) else min(near_res, z.bot)
            if z.top < c[i]:
                near_sup = z.top if math.isnan(near_sup) else max(near_sup, z.top)

        # ── triggers
        pin_bull = p.use_pin and big and dn_w[i] >= p.pin_wick * rng[i] and up_w[i] <= 0.25 * rng[i] and l[i] < l[i - 1]
        pin_bear = p.use_pin and big and up_w[i] >= p.pin_wick * rng[i] and dn_w[i] <= 0.25 * rng[i] and h[i] > h[i - 1]
        eng_bull = p.use_eng and big and c[i] > o[i] and c[i - 1] < o[i - 1] and c[i] > o[i - 1] and o[i] <= c[i - 1] and body[i] > body[i - 1]
        eng_bear = p.use_eng and big and c[i] < o[i] and c[i - 1] > o[i - 1] and c[i] < o[i - 1] and o[i] >= c[i - 1] and body[i] > body[i - 1]
        inside = h[i - 1] <= h[i - 2] and l[i - 1] >= l[i - 2]
        ib_bull = p.use_ib and big and inside and c[i] > h[i - 2] and c[i] > o[i]
        ib_bear = p.use_ib and big and inside and c[i] < l[i - 2] and c[i] < o[i]
        trig_bull = pin_bull or eng_bull or ib_bull or sweep_bull
        trig_bear = pin_bear or eng_bear or ib_bear or sweep_bear

        # ── risk geometry
        buf = p.sl_buf_atr * a
        if p.sl_mode == "swing":
            sl_l_raw = min(sw_low, l[i]) - buf if (not math.isnan(sw_low) and sw_low < c[i]) else min(l[i], l[i - 1]) - buf
            sl_s_raw = max(sw_high, h[i]) + buf if (not math.isnan(sw_high) and sw_high > c[i]) else max(h[i], h[i - 1]) + buf
        elif p.sl_mode == "atr":
            sl_l_raw, sl_s_raw = c[i] - p.sl_atr_mult * a, c[i] + p.sl_atr_mult * a
        else:
            sl_l_raw, sl_s_raw = min(l[i], l[i - 1]) - buf, max(h[i], h[i - 1]) + buf
        risk_l = max(c[i] - sl_l_raw, p.min_risk_atr * a)
        risk_s = max(sl_s_raw - c[i], p.min_risk_atr * a)
        ok_l = 0 < risk_l <= p.max_risk_atr * a
        ok_s = 0 < risk_s <= p.max_risk_atr * a
        room_l = math.isnan(near_res) or near_res - c[i] >= p.tp1_r * risk_l
        room_s = math.isnan(near_sup) or c[i] - near_sup >= p.tp1_r * risk_s

        room2_l = math.isnan(near_res) or near_res - c[i] >= p.tp2_r * risk_l
        room2_s = math.isnan(near_sup) or c[i] - near_sup >= p.tp2_r * risk_s

        # ── score
        ema_ok = not np.isnan(trend_ema[i])
        vol_spike = not np.isnan(vol_avg[i]) and vol_avg[i] > 0 and v[i] > vol_avg[i] * p.vol_mult
        ema_l = ema_ok and c[i] > trend_ema[i]
        ema_s = ema_ok and c[i] < trend_ema[i]
        score_l = sum([trig_bull, trend == 1, ema_l, room_l, room2_l, vol_spike])
        score_s = sum([trig_bear, trend == -1, ema_s, room_s, room2_s, vol_spike])
        cool = i - last_sig > p.cooldown
        setup_l = trig_bull and ok_l and score_l >= p.min_score and (not p.req_trend or trend == 1) and (not p.req_zone or at_sup) and cool
        setup_s = trig_bear and ok_s and score_s >= p.min_score and (not p.req_trend or trend == -1) and (not p.req_zone or at_res) and cool

        # ── manage open trade
        if tr is not None and i > tr.entry_bar:
            is_l = tr.dir == 1
            if (l[i] <= tr.sl) if is_l else (h[i] >= tr.sl):
                why = "Stop loss" if tr.stage == 0 else ("Breakeven stop" if tr.sl == tr.entry else "Trailing stop")
                # a bar that opens beyond the stop (gap) fills at the worse open price
                fill = min(tr.sl, o[i]) if is_l else max(tr.sl, o[i])
                close_trade(tr, fill, i, why)
                tr = None
            else:
                hit = (lambda lvl: h[i] >= lvl) if is_l else (lambda lvl: l[i] <= lvl)
                if tr.stage == 0 and hit(tr.tp1):
                    tr.stage = 1
                    f = min(p1, tr.rem); tr.booked += f * (tr.tp1 - tr.entry) * tr.dir / tr.risk; tr.rem -= f
                    if p.be_after_tp1:
                        tr.sl = tr.entry
                if tr.stage == 1 and hit(tr.tp2):
                    tr.stage = 2
                    f = min(p2, tr.rem); tr.booked += f * (tr.tp2 - tr.entry) * tr.dir / tr.risk; tr.rem -= f
                    if p.trail_tp2:
                        tr.sl = tr.tp1
                if tr.stage == 2 and hit(tr.tp3):
                    tr.stage = 3
                    close_trade(tr, tr.tp3, i, "TP3")
                    tr = None
                elif (c[i] <= tr.sl) if is_l else (c[i] >= tr.sl):
                    # stop was moved this bar and the bar closed back through it → it was hit
                    close_trade(tr, tr.sl, i, "Breakeven stop" if tr.sl == tr.entry else "Trailing stop")
                    tr = None
                elif tr.rem <= 1e-9:
                    close_trade(tr, c[i], i, "Fully scaled out")
                    tr = None
                elif p.max_bars > 0 and i - tr.entry_bar >= p.max_bars:
                    close_trade(tr, c[i], i, "Time stop")
                    tr = None

        # ── new signals
        can_l = setup_l and (tr is None or (tr.dir == -1 and p.opp_exit))
        can_s = setup_s and (tr is None or (tr.dir == 1 and p.opp_exit))
        if can_l and can_s:
            can_l, can_s = score_l > score_s, score_s > score_l
        if can_l or can_s:
            d = 1 if can_l else -1
            if tr is not None:
                close_trade(tr, c[i], i, "Opposite signal")
            risk = risk_l if d == 1 else risk_s
            names = [nm for nm, f in (("pin", pin_bull if d == 1 else pin_bear), ("engulf", eng_bull if d == 1 else eng_bear),
                                      ("ib", ib_bull if d == 1 else ib_bear), ("sweep", sweep_bull if d == 1 else sweep_bear)) if f]
            tr = Trade(d, i, c[i], c[i] - d * risk, risk,
                       c[i] + d * p.tp1_r * risk, c[i] + d * p.tp2_r * risk, c[i] + d * p.tp3_r * risk,
                       score_l if d == 1 else score_s, "+".join(names),
                       flags=dict(structure=trend == d,
                                  ema=ema_l if d == 1 else ema_s,
                                  room_tp1=room_l if d == 1 else room_s,
                                  room_tp2=room2_l if d == 1 else room2_s,
                                  volume=vol_spike,
                                  zone=at_sup if d == 1 else at_res))
            last_sig = i

        # ── register zones after signals
        if not np.isnan(ph[i]):
            add_zone(ph[i], i - p.pivot_len, p.zone_half_atr * a)
        if not np.isnan(pl[i]):
            add_zone(pl[i], i - p.pivot_len, p.zone_half_atr * a)

    return res


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────
def load_csv(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    df.columns = [col.strip().lower() for col in df.columns]
    missing = {"open", "high", "low", "close"} - set(df.columns)
    if missing:
        raise SystemExit(f"CSV is missing columns: {sorted(missing)}")
    return df


def load_samples() -> dict[str, pd.DataFrame]:
    try:
        from backtesting.test import EURUSD, GOOG
    except ImportError as e:  # pragma: no cover
        raise SystemExit("--sample needs `pip install backtesting` (it ships the sample OHLC data)") from e
    out = {}
    for name, d in (("GOOG daily", GOOG), ("EURUSD 1h", EURUSD)):
        d = d.rename(columns=str.lower)
        out[name] = d
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", nargs="?")
    ap.add_argument("--sample", action="store_true", help="run on bundled sample data")
    ap.add_argument("--min-score", type=int)
    ap.add_argument("--sl-mode", choices=["candle", "swing", "atr"])
    ap.add_argument("--pivot-len", type=int)
    ap.add_argument("--no-trend-filter", action="store_true", help="allow counter-trend signals")
    ap.add_argument("--req-zone", action="store_true")
    ap.add_argument("--trades", action="store_true", help="print every trade")
    ap.add_argument("--breakdown", action="store_true", help="avg R with / without each confluence factor")
    a = ap.parse_args()

    p = Params()
    for k in ("min_score", "sl_mode", "pivot_len"):
        if getattr(a, k) is not None:
            p = replace(p, **{k: getattr(a, k)})
    p = replace(p, req_trend=not a.no_trend_filter, req_zone=a.req_zone)

    datasets = load_samples() if a.sample else {a.csv: load_csv(a.csv)} if a.csv else None
    if not datasets:
        ap.error("give a CSV path or --sample")
    for name, df in datasets.items():
        res = run(df, p)
        print(f"{name:12s} {res.summary()}")
        if a.breakdown and res.trades:
            for f in res.trades[0].flags:
                w = [t.booked for t in res.trades if t.flags[f]]
                wo = [t.booked for t in res.trades if not t.flags[f]]
                fmt = lambda x: f"n={len(x):4d} avg={np.mean(x):+.3f}R" if x else "n=   0"
                print(f"    {f:10s} with: {fmt(w)}   without: {fmt(wo)}")
        if a.trades:
            for t in res.trades:
                print(f"  {'L' if t.dir == 1 else 'S'} bar {t.entry_bar:5d}→{t.exit_bar:5d} score {t.score} "
                      f"{t.triggers:14s} {t.booked:+.2f}R  {t.reason}")


if __name__ == "__main__":
    main()

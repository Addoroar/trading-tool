# Price Action Pro

A price-action indicator for **TradingView (Pine Script v6)**. It produces graded buy/sell signals with a structural **stop-loss**, **three take-profit targets**, partial exits, breakeven and trailing stops. It also scores its own past signals on your chart.

It comes with a **Python port of the same logic** (`python/pa_pro.py`), so you can backtest on your own data and check the claims below yourself.

```
pine/price_action_pro.pine      ← paste into TradingView
python/pa_pro.py                ← same engine in Python: backtest any OHLCV CSV
python/tests/                   ← look-ahead / accounting sanity tests
```

---

## Quick start: put it on your chart in 5 minutes

### What you need

* A free **TradingView** account: <https://www.tradingview.com>. TradingView is the charting website the indicator runs on.
* A computer browser. The steps below don't work in the phone app, but once the indicator is added it shows up on your phone too.

> **What is "Pine"?** Pine Script is TradingView's own language for writing indicators. The file `pine/price_action_pro.pine` is just text. You copy it into TradingView and TradingView runs it for you. You don't need to know any programming, and you don't install anything on your computer.

### Step 1: Copy the indicator code

1. On GitHub, open the folder **`pine`**, then click the file **`price_action_pro.pine`**.
2. Click the **copy icon** (two overlapping squares, "Copy raw file") at the top right of the code.
   *Alternative:* click **Raw**, press `Ctrl + A` (Mac: `Cmd + A`) to select everything, then `Ctrl + C` (Mac: `Cmd + C`) to copy.

### Step 2: Paste it into TradingView

1. Log in to TradingView and open any chart (top menu **Products → Supercharts**, or search a symbol such as `AAPL` or `EURUSD`).
2. At the **bottom** of the chart, click the **Pine Editor** tab. A code panel opens.
   (If you don't see the tab, click the small arrow `^` at the bottom edge of the screen to show the bottom panel.)
3. Click inside the editor, select all the example code with `Ctrl + A` and delete it.
4. Paste the indicator code with `Ctrl + V` (Mac: `Cmd + V`).
5. Click **Save** (top right of the editor) and name it, for example, `PA Pro`.
6. Click **Add to chart**.

The signals, stop-loss and take-profit lines, zones and the stats dashboard (top right) now appear on your chart.
You only need to do this once. Next time, open **Indicators** (top toolbar) → **My scripts** → **PA Pro**.

> If a red error message appears at the bottom of the editor, copy it and send it to me (or open an issue). It's usually a one-line fix.

### Step 3: Reading the chart

| You see | Meaning |
|---|---|
| Green **BUY B** / red **SELL A** label | A signal. The letter is its quality grade (A+ best, then A, then B). Hover the label to see why it fired. |
| Grey line | Entry price |
| Red line + red shaded box | **Stop-loss**: where the trade is closed if it goes wrong |
| Green dashed lines **TP1 / TP2 / TP3** | **Take-profit** targets. A third of the position closes at each. |
| `✓ TP1`, `+2.01R`, `-1R` labels | What happened to the trade. "R" is the amount you risked, so +2R means you won twice what you risked. |
| Grey / green / red shaded bands | Support (green, below price) and resistance (red, above price) zones |
| `BOS`, `CHoCH`, `HH`, `HL`, `LH`, `LL` | Market structure: breaks of trend and higher/lower highs and lows |
| Table in the corner | How past signals on **this** chart performed: win rate, profit, drawdown |

### Step 4: Change settings (optional)

Hover the indicator's name at the top-left of the chart and click the **gear icon ⚙**. Useful settings:

* **Minimum confluence score**: raise it to 5 for fewer but stricter signals.
* **TP1 / TP2 / TP3**: how far the targets are, in multiples of the risk.
* **Trend EMA timeframe**: set a higher timeframe (for example `240` = 4 hours, or `D` = daily) when you trade small timeframes.

### Step 5: Get alerts on your phone or email (optional)

1. Click the **alarm-clock icon** (Alerts) in the right sidebar, then **Create alert**. You can also press `Alt + A`.
2. Under **Condition**, choose **PA Pro**, then **Any alert() function call**.
3. Under **Notifications**, tick *Notify in app* and/or *Send email*, then click **Create**.

Every new signal, with its entry, stop-loss and targets, and every TP or stop hit is now sent to you.
(Free TradingView accounts have a limit on how many alerts can be active.)

## What it does

| Layer | What it does |
|---|---|
| **1. Market structure** | Confirms swing highs/lows, labels **HH / HL / LH / LL**, and marks **BOS** (break of structure) and **CHoCH** (change of character). The last break sets the trend bias. |
| **2. S/R zones** | Every swing becomes a zone. Later swings that land in the same area merge into it, and the touch count (`3×`) is printed on the zone. Zones are tinted green below price (support) and red above it (resistance). |
| **3. Triggers** | **Pin bar** (rejection wick that takes out the prior bar's low/high) · **Engulfing** · **Inside-bar breakout** (close beyond the mother bar) · **Liquidity sweep & reclaim** (wick through the last swing, close back inside). |
| **4. Confluence score (0–6)** | +1 trigger · +1 structure trend aligned · +1 EMA/HTF trend aligned · +1 room to TP1 · +1 room to TP2 (no opposing zone in the way) · +1 volume spike. Graded **A+ (6) / A (5) / B (4) / C**. Hover a signal label to see which boxes were ticked. |
| **5. Risk engine** | SL beyond the signal candle (or swing point / ATR) plus an ATR buffer. Stops that are too tight get widened, and setups that would need a too-wide stop are **skipped**. TP1/TP2/TP3 are set at 1R/2R/3R, with ⅓ of the position closed at each. After TP1 the stop moves to breakeven, and after TP2 it trails to TP1. Optional exit on an opposite signal and optional time stop. |
| **6. Dashboard** | Live structure and EMA trend, open position and its P/L in R, plus **closed-trade stats for your chart**: win rate, TP1 hit rate, profit factor, net R, average R and max drawdown. |

**Non-repainting:** everything is evaluated on closed bars. Swing pivots are only used once confirmed, and the HTF EMA uses the previous HTF bar (`[1]` + `lookahead_on`).

**Conservative fills:** entry is at the signal bar's close. If a bar touches both the stop and a target, the stop is assumed to hit first. A bar that gaps through the stop fills at its open. If a stop is moved (to breakeven or trailing) on a bar that then closes back through it, the stop counts as hit.

## Alerts

* **Recommended:** create one alert with the condition **PA Pro → "Any alert() function call"**. It fires once per bar close, with full details such as:
  `AAPL [60] LONG B (4/6) | Entry 189.20 | SL 187.95 | TP1 190.45 | TP2 191.70 | TP3 192.95`
  It also sends a message for every TP1/TP2/TP3 hit, stop hit, and opposite-signal or time-stop exit.
* Separate conditions also exist: *Long signal*, *Short signal*, *Take profit hit*, *Stop hit*, *Other exit*.

## Key settings

| Setting | Default | Notes |
|---|---|---|
| Swing pivot length | 5 | Raise it for fewer, larger swings (higher timeframes). Lower it for scalping. |
| Minimum confluence score | 4 | 4 = B grade or better. 5+ gives fewer signals. |
| Require structure-trend alignment | **On** | The most important filter (see below). |
| Stop-loss placement | Signal candle | *Swing point* gives fewer, wider-stop trades. *ATR* gives a fixed volatility stop. |
| Max stop distance | 3 × ATR | Setups that need a wider stop are skipped, not forced. |
| TP1 / TP2 / TP3 | 1R / 2R / 3R, 33% / 33% / rest | |
| Breakeven after TP1 / trail after TP2 | On / On | |

## How the defaults were chosen (and what didn't make the cut)

I didn't want the score to be a pile of popular price-action ideas, so I backtested the Python port on two very different markets (bundled with the `backtesting` package):
**GOOG daily, 2004–2013** (2,148 bars) and **EURUSD 1-hour, 2017–2018** (5,000 bars).

1. **Look-ahead check first.** On 30 synthetic random walks (~8,500 trades) the strategy averages **+0.002R ± 0.012R**, which is zero edge on pure noise, as it should be. This is enforced in `python/tests/`.
2. **Each candidate component was tested separately.** A component was kept only if it helped on *both* markets:

| Component | Result | Decision |
|---|---|---|
| Structure-trend alignment | Strongly positive on both | **Required by default** |
| Room to TP1 / TP2 (no opposing zone in the way) | Positive on both | Scored |
| Volume spike | Weakly positive | Scored |
| EMA trend | Strong on GOOG, neutral on EURUSD | Scored (useful as an HTF filter) |
| "At S/R zone" / "zone touched 2+ times" | **Negative on both** | Removed from score (optional *Require S/R zone* filter kept) |
| Counter-trend liquidity-sweep reversals | **Negative on both** | Sweep kept only as a trigger in the trend's direction |
| Break-and-retest, discount/premium, strong close | Inconsistent or negative | Not used |

3. **Results with the defaults:**

| | Trades | Win rate | Profit factor | Avg R / trade | Net R | Max DD |
|---|---|---|---|---|---|---|
| GOOG daily | 70 | 65.7% | 2.46 | +0.52R | +36.3R | 3.7R |
| EURUSD 1h | 188 | 51.6% | 1.15 | +0.07R | +13.8R | 10.3R |

Both halves of each dataset were profitable separately. Nearby settings (pivot 3–8, score 3–5, any SL mode) are also positive, so the defaults sit on a plateau rather than a lucky spike.

**Before you trade it:** these results are in-sample, on two markets, and exclude spread, commission and slippage. On EURUSD 1h the edge (+0.07R/trade) is small enough that costs could erase it. Higher timeframes and trending instruments did noticeably better. No indicator is "the best" everywhere. Use the on-chart dashboard and the Python backtester to check it on the markets and timeframes **you** trade, and forward-test before risking money. This is a tool, not financial advice.

## Python backtester (optional, for advanced users)

**You do not need this to use the indicator.** It's a copy of the same logic written in Python, a general programming language. It lets you test the strategy on your own price history, saved as a CSV file, outside TradingView. To use it you need Python 3 installed (<https://www.python.org/downloads/>). Then open a terminal (Windows: *Command Prompt*; Mac: *Terminal*) in the downloaded project folder and run:

```bash
cd python
pip install -r requirements.txt
python pa_pro.py --sample --breakdown              # bundled GOOG + EURUSD data
python pa_pro.py my_data.csv --trades              # CSV with open,high,low,close[,volume]
python pa_pro.py my_data.csv --min-score 5 --sl-mode swing
python -m pytest -q tests                          # look-ahead & accounting checks
```

`--breakdown` shows average R with and without each confluence factor, so you can see what matters on *your* market. The Python port matches the Pine logic. Small differences can come from EMA seeding and from how equal-high pivots are handled.

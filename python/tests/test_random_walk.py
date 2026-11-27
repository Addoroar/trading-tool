"""Look-ahead / fill-model sanity check: on a driftless random walk the strategy must have ~zero edge."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pa_pro import Params, run  # noqa: E402


def random_walk(seed: int, n: int = 3000) -> pd.DataFrame:
    rs = np.random.default_rng(seed)
    steps = rs.normal(0, 1, (n, 64)).cumsum(axis=1) * 0.0354      # 64 intrabar ticks per bar (fine enough that level fills are exact)
    base = np.concatenate([[100.0], 100 + np.cumsum(steps[:-1, -1])])  # open = previous close
    path = base[:, None] + steps
    return pd.DataFrame(dict(open=base, high=np.maximum(path.max(1), base), low=np.minimum(path.min(1), base),
                             close=path[:, -1], volume=rs.integers(500, 1500, n)))


def test_no_edge_on_random_walk():
    r = np.concatenate([run(random_walk(s), Params()).r for s in range(30)])
    se = r.std() / np.sqrt(len(r))
    assert len(r) > 3000
    assert r.mean() < 2 * se, f"suspicious positive edge on noise: {r.mean():.3f}R ± {se:.3f}"


if __name__ == "__main__":
    r = np.concatenate([run(random_walk(s), Params()).r for s in range(30)])
    print(f"trades {len(r)}  avg {r.mean():+.4f}R  stderr {r.std() / np.sqrt(len(r)):.4f}")


def test_trade_accounting_invariants():
    p = Params()
    best = p.tp1_pct / 100 * p.tp1_r + p.tp2_pct / 100 * p.tp2_r + (1 - (p.tp1_pct + p.tp2_pct) / 100) * p.tp3_r
    for s in range(5):
        df = random_walk(s)
        for t in run(df, p).trades:
            assert t.exit_bar is not None and t.exit_bar >= t.entry_bar
            assert abs(t.rem) < 1e-9
            gap_slack = abs(df.open.iloc[t.exit_bar] - t.sl) / t.risk   # stop can fill worse on a gap
            assert -1 - gap_slack - 1e-9 <= t.booked <= best + 1e-9
            if t.reason == "TP3":
                assert abs(t.booked - best) < 1e-9

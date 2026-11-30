"""Performance, risk, and classification evaluation metrics."""

import numpy as np


def sharpe(returns, rf: float = 0.065, periods: int = 12) -> float:
    """Annualised Sharpe ratio for a periodic return series."""
    arr = np.asarray(returns, dtype=float)
    if len(arr) < 2 or arr.std(ddof=1) == 0:
        return 0.0
    ex = arr - rf / periods
    return float(ex.mean() / ex.std(ddof=1) * np.sqrt(periods))


def max_drawdown(values) -> float:
    """Maximum peak-to-trough fractional drawdown of a value series."""
    v = np.asarray(values, dtype=float)
    if len(v) == 0:
        return 0.0
    return float((v / np.maximum.accumulate(v) - 1).min())


def var_cvar(losses, alpha: float = 0.95) -> tuple[float, float]:
    """Value-at-Risk and Conditional Value-at-Risk at confidence level alpha."""
    arr = np.asarray(losses, dtype=float)
    var = float(np.quantile(arr, alpha))
    tail = arr[arr >= var]
    cvar = float(tail.mean()) if len(tail) else var
    return var, cvar


def expected_calibration_error(y_true, y_prob, n_bins: int = 10) -> float:
    """Compute Expected Calibration Error across n_bins equal-width probability bins."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    n = len(yt)
    if n == 0:
        return 0.0
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for b in range(n_bins):
        if b == n_bins - 1:
            mask = (yp >= bins[b]) & (yp <= bins[b + 1])
        else:
            mask = (yp >= bins[b]) & (yp < bins[b + 1])
        cnt = int(mask.sum())
        if cnt > 0:
            ece += (cnt / n) * abs(float(yt[mask].mean()) - float(yp[mask].mean()))
    return float(ece)


def precision_at_top_decile(y_true, y_prob) -> float:
    """Fraction of true positives in the top 10% highest-scored predictions."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_prob, dtype=float)
    n = len(yt)
    if n == 0:
        return 0.0
    k = max(1, int(np.ceil(0.10 * n)))
    top_idx = np.argsort(yp)[-k:]
    return float(yt[top_idx].mean())

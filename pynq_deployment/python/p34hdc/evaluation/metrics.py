"""Detection metrics, confidence intervals and paired statistics."""
from __future__ import annotations

import numpy as np


def binary_metrics(y_true, y_pred, pos: int = 1, negative_hours: float | None = None) -> dict:
    """Window-level detection metrics.  `negative_hours` = hours of true-negative-class
    signal scored, needed for false alarms per hour."""
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)
    tp = int(((y_true == pos) & (y_pred == pos)).sum())
    fn = int(((y_true == pos) & (y_pred != pos)).sum())
    fp = int(((y_true != pos) & (y_pred == pos)).sum())
    tn = int(((y_true != pos) & (y_pred != pos)).sum())
    div = lambda a, b: float(a / b) if b else float("nan")       # noqa: E731
    sens, spec, prec = div(tp, tp + fn), div(tn, tn + fp), div(tp, tp + fp)
    out = {"tp": tp, "fn": fn, "fp": fp, "tn": tn,
           "sensitivity": sens, "recall": sens, "specificity": spec, "precision": prec,
           "accuracy": div(tp + tn, tp + tn + fp + fn),
           "balanced_accuracy": float(np.nanmean([sens, spec])),
           "f1": div(2 * tp, 2 * tp + fp + fn)}
    if negative_hours:
        out["false_alarms_per_hour"] = fp / negative_hours
    return out


def multiclass_metrics(y_true, y_pred, n_class: int) -> dict:
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)
    f1s, recs = [], []
    for c in range(n_class):
        tp = ((y_true == c) & (y_pred == c)).sum()
        fp = ((y_true != c) & (y_pred == c)).sum()
        fn = ((y_true == c) & (y_pred != c)).sum()
        if tp + fn:
            recs.append(tp / (tp + fn))
            f1s.append(2 * tp / (2 * tp + fp + fn))
    return {"accuracy": float((y_true == y_pred).mean()), "balanced_accuracy": float(np.mean(recs)),
            "macro_f1": float(np.mean(f1s))}


def mean_ci(values, confidence: float = 0.95) -> dict:
    """Mean and Student-t confidence interval across independent units (subjects)."""
    from scipy import stats

    v = np.asarray([x for x in values if not np.isnan(x)], dtype=float)
    n = len(v)
    if n == 0:
        return {"mean": float("nan"), "ci_lo": float("nan"), "ci_hi": float("nan"), "n": 0, "sd": float("nan")}
    m = float(v.mean())
    if n == 1:
        return {"mean": m, "ci_lo": float("nan"), "ci_hi": float("nan"), "n": 1, "sd": float("nan")}
    sd = float(v.std(ddof=1))
    h = float(stats.t.ppf(0.5 + confidence / 2, n - 1) * sd / np.sqrt(n))
    return {"mean": m, "ci_lo": m - h, "ci_hi": m + h, "n": n, "sd": sd}


def bootstrap_ci(y_true, y_pred, fn, n_boot: int = 1000, seed: int = 0, groups=None) -> tuple[float, float]:
    """Percentile bootstrap CI of fn(y_true, y_pred).  With `groups`, whole groups
    (e.g. trials) are resampled so correlated windows are not treated as independent."""
    rng = np.random.default_rng(seed)
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)
    vals = []
    if groups is None:
        n = len(y_true)
        for _ in range(n_boot):
            i = rng.integers(0, n, n)
            vals.append(fn(y_true[i], y_pred[i]))
    else:
        groups = np.asarray(groups)
        ug = np.unique(groups)
        members = {g: np.flatnonzero(groups == g) for g in ug}
        for _ in range(n_boot):
            i = np.concatenate([members[g] for g in rng.choice(ug, len(ug))])
            vals.append(fn(y_true[i], y_pred[i]))
    lo, hi = np.nanpercentile(vals, [2.5, 97.5])
    return float(lo), float(hi)


def paired_test(a, b) -> dict:
    """Paired comparison across subjects: Wilcoxon signed-rank (exact) + paired t-test.
    With n = 5 subjects the smallest attainable two-sided Wilcoxon p is 0.0625."""
    from scipy import stats

    a, b = np.asarray(a, float), np.asarray(b, float)
    d = a - b
    out = {"n": int(len(d)), "mean_diff": float(d.mean())}
    if len(d) < 2 or np.allclose(d, 0):
        out.update(wilcoxon_p=float("nan"), ttest_p=float("nan"))
        return out
    try:
        out["wilcoxon_p"] = float(stats.wilcoxon(a, b).pvalue)
    except ValueError:
        out["wilcoxon_p"] = float("nan")
    out["ttest_p"] = float(stats.ttest_rel(a, b).pvalue)
    return out

"""Shared sampling summaries."""
import numpy as np
from scipy import stats


def summarize_mean(values, confidence):
    n = len(values)
    if n < 2:
        return dict(n=n, mean=float(values[0]) if n else None, std=None, se=None,
                    ci_low=None, ci_high=None)
    mean = float(np.mean(values))
    std = float(np.std(values, ddof=1))
    se = std / np.sqrt(n)
    margin = stats.t.ppf((1+confidence)/2, n-1)*se
    return dict(n=n, mean=mean, std=std, se=se, ci_low=mean-margin, ci_high=mean+margin)

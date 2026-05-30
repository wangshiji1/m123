import numpy as np
import pandas as pd
from typing import Any


def calc_extremes(values: list[float]) -> dict[str, Any]:
    arr = np.array(values, dtype=float)
    if len(arr) == 0:
        return {"max": None, "min": None, "mean": None, "std": None, "range": None}
    return {
        "max": float(np.max(arr)),
        "min": float(np.min(arr)),
        "mean": float(np.mean(arr)),
        "std": float(np.std(arr)),
        "range": float(np.max(arr) - np.min(arr)),
    }


def calc_volatility(values: list[float]) -> dict[str, Any]:
    arr = np.array(values, dtype=float)
    if len(arr) < 2:
        return {"volatility": None, "cv": None}
    mean_val = np.mean(arr)
    std_val = np.std(arr)
    diffs = np.diff(arr)
    volatility = float(np.std(diffs))
    cv = float(std_val / mean_val) if mean_val != 0 else None
    return {
        "volatility": volatility,
        "cv": cv,
    }


def calc_steady_state_duration(
    timestamps: list[str], values: list[float], threshold: float = 0.05
) -> dict[str, Any]:
    if len(timestamps) < 2 or len(values) < 2:
        return {"steady_duration_seconds": 0, "steady_segments": []}
    ts = pd.to_datetime(timestamps)
    arr = np.array(values, dtype=float)
    mean_val = np.mean(arr)
    lower = mean_val * (1 - threshold)
    upper = mean_val * (1 + threshold)

    is_steady = (arr >= lower) & (arr <= upper)
    segments = []
    seg_start = None

    for i, steady in enumerate(is_steady):
        if steady and seg_start is None:
            seg_start = i
        elif not steady and seg_start is not None:
            segments.append({"start": str(ts[seg_start]), "end": str(ts[i - 1])})
            seg_start = None
    if seg_start is not None:
        segments.append({"start": str(ts[seg_start]), "end": str(ts[-1])})

    total_steady = 0
    for seg in segments:
        duration = (pd.Timestamp(seg["end"]) - pd.Timestamp(seg["start"])).total_seconds()
        total_steady += duration

    return {
        "steady_duration_seconds": total_steady,
        "steady_segments": segments,
    }


def calc_all_metrics(timestamps: list[str], values: list[float], steady_threshold: float = 0.05) -> dict[str, Any]:
    extremes = calc_extremes(values)
    volatility = calc_volatility(values)
    steady = calc_steady_state_duration(timestamps, values, steady_threshold)
    return {
        "extremes": extremes,
        "volatility": volatility,
        "steady_state": steady,
        "data_points": len(values),
    }

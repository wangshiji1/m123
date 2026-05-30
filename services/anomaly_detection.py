import numpy as np
import pandas as pd
from typing import Any


def detect_outliers_zscore(values: list[float], threshold: float = 3.0) -> list[int]:
    """Z-score 异常检测：超过 threshold 个标准差为异常"""
    if len(values) < 3:
        return []
    arr = np.array(values, dtype=float)
    mean = np.mean(arr)
    std = np.std(arr)
    if std == 0:
        return []
    z_scores = np.abs((arr - mean) / std)
    return [int(i) for i in np.where(z_scores > threshold)[0]]


def detect_outliers_iqr(values: list[float], k: float = 1.5) -> list[int]:
    """IQR 四分位距异常检测：超出 [Q1 - k*IQR, Q3 + k*IQR] 为异常"""
    if len(values) < 4:
        return []
    arr = np.array(values, dtype=float)
    q1 = np.percentile(arr, 25)
    q3 = np.percentile(arr, 75)
    iqr = q3 - q1
    lower = q1 - k * iqr
    upper = q3 + k * iqr
    outliers = np.where((arr < lower) | (arr > upper))[0]
    return [int(i) for i in outliers]


def detect_outliers_rolling(
    values: list[float],
    window_size: int = 10,
    threshold: float = 3.0,
    min_periods: int = 5,
) -> list[int]:
    """滚动窗口 Z-score 异常检测：适合时序数据流"""
    if len(values) < window_size:
        return []
    arr = np.array(values, dtype=float)
    series = pd.Series(arr)

    rolling_mean = series.rolling(window=window_size, min_periods=min_periods).mean()
    rolling_std = series.rolling(window=window_size, min_periods=min_periods).std()

    z_scores = np.abs((arr - rolling_mean.values) / (rolling_std.values + 1e-10))
    outliers = np.where(z_scores > threshold)[0]
    return [int(i) for i in outliers]


def detect_spikes(values: list[float], sensitivity: float = 2.0) -> list[int]:
    """突变点检测：基于差分的尖峰识别"""
    if len(values) < 3:
        return []
    arr = np.array(values, dtype=float)
    diffs = np.diff(arr)
    diff_std = np.std(diffs)
    if diff_std == 0:
        return []
    spikes = np.where(np.abs(diffs) > sensitivity * diff_std)[0] + 1
    return [int(i) for i in spikes]


def detect_level_shift(values: list[float], threshold: float = 2.0) -> list[int]:
    """水平漂移检测：前后窗口均值变化显著"""
    if len(values) < 10:
        return []
    arr = np.array(values, dtype=float)
    half = len(arr) // 2
    left_mean = np.mean(arr[:half])
    right_mean = np.mean(arr[half:])
    left_std = np.std(arr[:half])
    right_std = np.std(arr[half:])
    pooled_std = np.sqrt((left_std ** 2 + right_std ** 2) / 2)
    if pooled_std == 0:
        return []
    z = abs(right_mean - left_mean) / pooled_std
    if z > threshold:
        return [half]
    return []


def detect_anomalies(
    timestamps: list[str],
    values: list[float],
    method: str = "combined",
    z_threshold: float = 3.0,
    iqr_k: float = 1.5,
    rolling_window: int = 10,
) -> dict[str, Any]:
    """
    综合异常检测

    Args:
        timestamps: 时间戳列表
        values: 数值列表
        method: 检测方法 - zscore/iqr/rolling/spike/combined
        z_threshold: Z-score 阈值
        iqr_k: IQR 系数
        rolling_window: 滚动窗口大小

    Returns:
        异常点索引、类型、位置信息
    """
    if len(values) < 5:
        return {
            "anomaly_count": 0,
            "anomalies": [],
            "method": method,
            "data_points": len(values),
        }

    outlier_indices: set[int] = set()
    anomaly_details: list[dict] = []

    if method in ["zscore", "combined"]:
        outliers = detect_outliers_zscore(values, z_threshold)
        for idx in outliers:
            if idx not in outlier_indices:
                outlier_indices.add(idx)
                anomaly_details.append({
                    "index": idx,
                    "timestamp": timestamps[idx] if idx < len(timestamps) else "",
                    "value": values[idx],
                    "type": "zscore",
                    "severity": "high",
                })

    if method in ["iqr", "combined"]:
        outliers = detect_outliers_iqr(values, iqr_k)
        for idx in outliers:
            if idx not in outlier_indices:
                outlier_indices.add(idx)
                anomaly_details.append({
                    "index": idx,
                    "timestamp": timestamps[idx] if idx < len(timestamps) else "",
                    "value": values[idx],
                    "type": "iqr",
                    "severity": "medium",
                })

    if method in ["rolling", "combined"]:
        outliers = detect_outliers_rolling(values, rolling_window, z_threshold)
        for idx in outliers:
            if idx not in outlier_indices:
                outlier_indices.add(idx)
                anomaly_details.append({
                    "index": idx,
                    "timestamp": timestamps[idx] if idx < len(timestamps) else "",
                    "value": values[idx],
                    "type": "rolling",
                    "severity": "medium",
                })

    if method in ["spike", "combined"]:
        spikes = detect_spikes(values, sensitivity=z_threshold)
        for idx in spikes:
            if idx not in outlier_indices:
                outlier_indices.add(idx)
                anomaly_details.append({
                    "index": idx,
                    "timestamp": timestamps[idx] if idx < len(timestamps) else "",
                    "value": values[idx],
                    "type": "spike",
                    "severity": "high",
                })

    anomaly_details.sort(key=lambda x: x["index"])

    return {
        "anomaly_count": len(anomaly_details),
        "anomalies": anomaly_details,
        "method": method,
        "data_points": len(values),
        "stats": {
            "mean": float(np.mean(values)),
            "std": float(np.std(values)),
            "min": float(np.min(values)),
            "max": float(np.max(values)),
        },
    }


def mark_anomalies_in_series(
    data: list[dict],
    value_key: str = "value",
    time_key: str = "time",
    method: str = "combined",
) -> list[dict]:
    """在时序数据中标记异常点，返回带 anomaly 标记的完整列表"""
    if len(data) == 0:
        return []

    timestamps = [d.get(time_key, "") for d in data]
    values = [d.get(value_key, 0) for d in data]

    result = detect_anomalies(timestamps, values, method=method)

    anomaly_indices = {a["index"] for a in result["anomalies"]}

    marked_data = []
    for idx, item in enumerate(data):
        marked_item = dict(item)
        marked_item["is_anomaly"] = idx in anomaly_indices
        if idx in anomaly_indices:
            anomaly_info = next((a for a in result["anomalies"] if a["index"] == idx), None)
            if anomaly_info:
                marked_item["anomaly_type"] = anomaly_info["type"]
                marked_item["anomaly_severity"] = anomaly_info["severity"]
        marked_data.append(marked_item)

    return {
        "marked_data": marked_data,
        "anomaly_summary": result,
    }

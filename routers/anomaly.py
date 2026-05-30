from fastapi import APIRouter, HTTPException, Query
from services.influxdb import query_flux
from services.anomaly_detection import detect_anomalies, mark_anomalies_in_series
from config import INFLUXDB_BUCKET

router = APIRouter(prefix="/api/anomaly", tags=["异常检测"])


def _query_series(sensor_id: str, sensor_type: str, start: str, stop: str):
    flux = f'''
    from(bucket: "{INFLUXDB_BUCKET}")
      |> range(start: {start}, stop: {stop})
      |> filter(fn: (r) => r._measurement == "sensor_reading")
      |> filter(fn: (r) => r.sensor_id == "{sensor_id}")
    '''
    if sensor_type:
        flux += f'\n  |> filter(fn: (r) => r.sensor_type == "{sensor_type}")'
    flux += '\n  |> sort(columns: ["_time"])'

    tables = query_flux(flux)
    records = []
    for table in tables:
        for record in table.records:
            records.append({
                "time": str(record.get_time()),
                "sensor_id": record.values.get("sensor_id", ""),
                "sensor_type": record.values.get("sensor_type", ""),
                "value": record.get_value(),
                "unit": record.values.get("unit", ""),
            })
    return records


@router.get("/detect", summary="检测异常数据点")
def detect(
    sensor_id: str = Query(..., description="传感器ID"),
    sensor_type: str = Query(default=None, description="传感器类型"),
    start: str = Query(default="-1h", description="起始时间"),
    stop: str = Query(default="now()", description="结束时间"),
    method: str = Query(default="combined", description="检测方法: zscore/iqr/rolling/spike/combined"),
    z_threshold: float = Query(default=3.0, description="Z-score 阈值"),
    iqr_k: float = Query(default=1.5, description="IQR 系数"),
    rolling_window: int = Query(default=10, description="滚动窗口大小"),
):
    try:
        records = _query_series(sensor_id, sensor_type, start, stop)
        if len(records) < 5:
            return {"message": "数据量不足，需要至少5个数据点", "anomaly_count": 0, "anomalies": []}

        timestamps = [r["time"] for r in records]
        values = [r["value"] for r in records]

        result = detect_anomalies(
            timestamps, values, method, z_threshold, iqr_k, rolling_window
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/series-marked", summary="获取带异常标记的时序数据")
def get_series_marked(
    sensor_id: str = Query(..., description="传感器ID"),
    sensor_type: str = Query(default=None, description="传感器类型"),
    start: str = Query(default="-1h", description="起始时间"),
    stop: str = Query(default="now()", description="结束时间"),
    method: str = Query(default="combined", description="检测方法"),
):
    try:
        records = _query_series(sensor_id, sensor_type, start, stop)
        if len(records) == 0:
            return {"marked_data": [], "anomaly_summary": {"anomaly_count": 0}}

        result = mark_anomalies_in_series(records, method=method)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

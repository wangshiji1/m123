import io
from datetime import datetime
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from services.influxdb import query_flux
from services.metrics import calc_all_metrics
from config import INFLUXDB_BUCKET

router = APIRouter(prefix="/api/dashboard", tags=["可视化看板"])


def _build_range(start: str, stop: str) -> str:
    return f'start: {start}, stop: {stop}'


def _parse_tables(tables) -> list[dict]:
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


@router.get("/series", summary="查询时序数据")
def get_series(
    sensor_id: str = Query(..., description="传感器ID"),
    sensor_type: str = Query(default=None, description="传感器类型"),
    start: str = Query(default="-1h", description="起始时间"),
    stop: str = Query(default="now()", description="结束时间"),
):
    try:
        flux = f'''
        from(bucket: "{INFLUXDB_BUCKET}")
          |> range({_build_range(start, stop)})
          |> filter(fn: (r) => r._measurement == "sensor_reading")
          |> filter(fn: (r) => r.sensor_id == "{sensor_id}")
        '''
        if sensor_type:
            flux += f'\n  |> filter(fn: (r) => r.sensor_type == "{sensor_type}")'
        flux += '\n  |> sort(columns: ["_time"])'

        tables = query_flux(flux)
        records = _parse_tables(tables)
        return {"data": records, "count": len(records)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/metrics", summary="计算指标（极值/波动率/稳态时长）")
def get_metrics(
    sensor_id: str = Query(..., description="传感器ID"),
    sensor_type: str = Query(default=None, description="传感器类型"),
    start: str = Query(default="-1h", description="起始时间"),
    stop: str = Query(default="now()", description="结束时间"),
    steady_threshold: float = Query(default=0.05, description="稳态判定阈值（相对均值的百分比）"),
):
    try:
        flux = f'''
        from(bucket: "{INFLUXDB_BUCKET}")
          |> range({_build_range(start, stop)})
          |> filter(fn: (r) => r._measurement == "sensor_reading")
          |> filter(fn: (r) => r.sensor_id == "{sensor_id}")
        '''
        if sensor_type:
            flux += f'\n  |> filter(fn: (r) => r.sensor_type == "{sensor_type}")'
        flux += '\n  |> sort(columns: ["_time"])'

        tables = query_flux(flux)
        records = _parse_tables(tables)
        if not records:
            return {"metrics": None, "message": "无数据"}

        timestamps = [r["time"] for r in records]
        values = [r["value"] for r in records]
        metrics = calc_all_metrics(timestamps, values, steady_threshold)
        return {"metrics": metrics, "data_points": len(records)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/sensors", summary="列出所有传感器")
def list_sensors(
    start: str = Query(default="-1h", description="起始时间"),
    stop: str = Query(default="now()", description="结束时间"),
):
    try:
        flux = f'''
        from(bucket: "{INFLUXDB_BUCKET}")
          |> range({_build_range(start, stop)})
          |> filter(fn: (r) => r._measurement == "sensor_reading")
          |> group(columns: ["sensor_id", "sensor_type"])
          |> distinct(column: "sensor_id")
          |> group()
          |> sort(columns: ["sensor_id"])
        '''
        tables = query_flux(flux)
        sensors = []
        for table in tables:
            for record in table.records:
                sensors.append({
                    "sensor_id": record.values.get("sensor_id", ""),
                    "sensor_type": record.values.get("sensor_type", ""),
                })
        return {"sensors": sensors}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/overview", summary="多传感器概览数据")
def get_overview(
    start: str = Query(default="-1h", description="起始时间"),
    stop: str = Query(default="now()", description="结束时间"),
):
    try:
        flux = f'''
        from(bucket: "{INFLUXDB_BUCKET}")
          |> range({_build_range(start, stop)})
          |> filter(fn: (r) => r._measurement == "sensor_reading")
          |> sort(columns: ["_time"])
        '''
        tables = query_flux(flux)
        records = _parse_tables(tables)
        return {"data": records, "count": len(records)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/drilldown", summary="数据下钻 - 获取指定时间区间明细")
def drilldown(
    sensor_id: str = Query(..., description="传感器ID"),
    drill_start: str = Query(..., description="下钻起始时间（RFC3339）"),
    drill_stop: str = Query(..., description="下钻结束时间（RFC3339）"),
    sensor_type: str = Query(default=None, description="传感器类型"),
):
    try:
        flux = f'''
        from(bucket: "{INFLUXDB_BUCKET}")
          |> range(start: {drill_start}, stop: {drill_stop})
          |> filter(fn: (r) => r._measurement == "sensor_reading")
          |> filter(fn: (r) => r.sensor_id == "{sensor_id}")
        '''
        if sensor_type:
            flux += f'\n  |> filter(fn: (r) => r.sensor_type == "{sensor_type}")'
        flux += '\n  |> sort(columns: ["_time"])'

        tables = query_flux(flux)
        records = _parse_tables(tables)
        return {"data": records, "count": len(records)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/export", summary="报表导出 - CSV格式")
def export_csv(
    sensor_id: str = Query(..., description="传感器ID"),
    start: str = Query(default="-1h", description="起始时间"),
    stop: str = Query(default="now()", description="结束时间"),
    sensor_type: str = Query(default=None, description="传感器类型"),
):
    try:
        flux = f'''
        from(bucket: "{INFLUXDB_BUCKET}")
          |> range({_build_range(start, stop)})
          |> filter(fn: (r) => r._measurement == "sensor_reading")
          |> filter(fn: (r) => r.sensor_id == "{sensor_id}")
        '''
        if sensor_type:
            flux += f'\n  |> filter(fn: (r) => r.sensor_type == "{sensor_type}")'
        flux += '\n  |> sort(columns: ["_time"])'

        tables = query_flux(flux)
        records = _parse_tables(tables)

        output = io.StringIO()
        output.write("时间,传感器ID,传感器类型,数值,单位\n")
        for r in records:
            output.write(f'{r["time"]},{r["sensor_id"]},{r["sensor_type"]},{r["value"]},{r["unit"]}\n')
        output.seek(0)

        filename = f"sensor_{sensor_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}.csv"
        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/export/excel", summary="报表导出 - Excel格式")
def export_excel(
    sensor_id: str = Query(..., description="传感器ID"),
    start: str = Query(default="-1h", description="起始时间"),
    stop: str = Query(default="now()", description="结束时间"),
    sensor_type: str = Query(default=None, description="传感器类型"),
):
    try:
        import pandas as pd

        flux = f'''
        from(bucket: "{INFLUXDB_BUCKET}")
          |> range({_build_range(start, stop)})
          |> filter(fn: (r) => r._measurement == "sensor_reading")
          |> filter(fn: (r) => r.sensor_id == "{sensor_id}")
        '''
        if sensor_type:
            flux += f'\n  |> filter(fn: (r) => r.sensor_type == "{sensor_type}")'
        flux += '\n  |> sort(columns: ["_time"])'

        tables = query_flux(flux)
        records = _parse_tables(tables)

        df = pd.DataFrame(records)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="传感器数据")
        output.seek(0)

        filename = f"sensor_{sensor_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}.xlsx"
        return StreamingResponse(
            output,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

import asyncio
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from influxdb_client import Point
from services.influxdb import get_client, get_write_api, query_flux, write_points_immediate
from config import INFLUXDB_ORG, INFLUXDB_BUCKET


ARCHIVE_DIR = Path(__file__).parent.parent / "archive"
ARCHIVE_DIR.mkdir(exist_ok=True)


def get_archive_bucket_name(base_bucket: str, period: str) -> str:
    """生成归档 bucket 名称"""
    return f"{base_bucket}_archive_{period}"


def get_time_range(period: str, end_time: datetime = None) -> tuple[datetime, datetime]:
    """
    获取归档时间范围

    period: 归档粒度 - daily/weekly/monthly/quarterly/yearly
    """
    if end_time is None:
        end_time = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

    if period == "daily":
        start_time = end_time - timedelta(days=1)
    elif period == "weekly":
        start_time = end_time - timedelta(weeks=1)
    elif period == "monthly":
        start_time = (end_time.replace(day=1) - timedelta(days=1)).replace(day=1)
    elif period == "quarterly":
        quarter = (end_time.month - 1) // 3
        start_month = quarter * 3 + 1
        start_time = end_time.replace(month=start_month, day=1)
        if start_time >= end_time:
            start_time = start_time.replace(year=start_time.year - 1)
    elif period == "yearly":
        start_time = end_time.replace(year=end_time.year - 1, month=1, day=1)
    else:
        raise ValueError(f"不支持的归档粒度: {period}")

    return start_time, end_time


def ensure_archive_bucket(bucket_name: str):
    """确保归档 bucket 存在"""
    client = get_client()
    buckets_api = client.buckets_api()
    try:
        bucket = buckets_api.find_bucket_by_name(bucket_name)
        if not bucket:
            buckets_api.create_bucket(bucket_name=bucket_name, org=INFLUXDB_ORG)
    except Exception:
        pass


def query_data_for_archive(
    start_time: datetime,
    end_time: datetime,
    sensor_id: str = None,
) -> list[dict]:
    """查询指定时间范围内的数据用于归档"""
    start_str = start_time.isoformat() + "Z"
    end_str = end_time.isoformat() + "Z"

    flux = f'''
    from(bucket: "{INFLUXDB_BUCKET}")
      |> range(start: {start_str}, stop: {end_str})
      |> filter(fn: (r) => r._measurement == "sensor_reading")
    '''
    if sensor_id:
        flux += f'\n  |> filter(fn: (r) => r.sensor_id == "{sensor_id}")'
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


def archive_to_file(
    records: list[dict],
    period: str,
    start_time: datetime,
    end_time: datetime,
) -> str:
    """将数据归档到 JSON 文件"""
    period_dir = ARCHIVE_DIR / period
    period_dir.mkdir(exist_ok=True)

    filename = f"{start_time.strftime('%Y%m%d')}_{end_time.strftime('%Y%m%d')}_{len(records)}.json"
    filepath = period_dir / filename

    archive_data = {
        "archive_period": period,
        "start_time": start_time.isoformat(),
        "end_time": end_time.isoformat(),
        "record_count": len(records),
        "created_at": datetime.utcnow().isoformat(),
        "records": records,
    }

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(archive_data, f, ensure_ascii=False, indent=2)

    return str(filepath)


def archive_to_influxdb(
    records: list[dict],
    period: str,
) -> int:
    """将数据归档到独立的 InfluxDB bucket"""
    if len(records) == 0:
        return 0

    archive_bucket = get_archive_bucket_name(INFLUXDB_BUCKET, period)
    ensure_archive_bucket(archive_bucket)

    points = []
    for r in records:
        try:
            time_obj = datetime.fromisoformat(r["time"].replace("Z", "+00:00"))
            p = Point("sensor_reading")
            p.tag("sensor_id", r["sensor_id"])
            p.tag("sensor_type", r["sensor_type"])
            p.field("value", r["value"])
            p.field("unit", r["unit"])
            p.time(time_obj)
            points.append(p)
        except Exception:
            continue

    if points:
        api = get_write_api()
        api.write(bucket=archive_bucket, org=INFLUXDB_ORG, record=points)

    return len(points)


def delete_archived_data(
    start_time: datetime,
    end_time: datetime,
    sensor_id: str = None,
) -> bool:
    """从主 bucket 删除已归档的数据"""
    client = get_client()
    delete_api = client.delete_api()

    predicate = '_measurement="sensor_reading"'
    if sensor_id:
        predicate += f' AND sensor_id="{sensor_id}"'

    try:
        delete_api.delete(
            start=start_time,
            stop=end_time,
            predicate=predicate,
            bucket=INFLUXDB_BUCKET,
            org=INFLUXDB_ORG,
        )
        return True
    except Exception as e:
        print(f"删除归档数据失败: {e}")
        return False


def execute_archive(
    period: str,
    sensor_id: str = None,
    archive_to: str = "both",
    delete_after: bool = False,
) -> dict[str, Any]:
    """
    执行归档操作

    Args:
        period: 归档粒度 daily/weekly/monthly/quarterly/yearly
        sensor_id: 可选，只归档指定传感器
        archive_to: 归档位置 file/influxdb/both
        delete_after: 归档后是否从主 bucket 删除

    Returns:
        归档统计信息
    """
    start_time, end_time = get_time_range(period)

    records = query_data_for_archive(start_time, end_time, sensor_id)
    if len(records) == 0:
        return {
            "status": "no_data",
            "period": period,
            "record_count": 0,
            "time_range": {"start": start_time.isoformat(), "end": end_time.isoformat()},
        }

    file_path = None
    influxdb_count = 0

    if archive_to in ["file", "both"]:
        file_path = archive_to_file(records, period, start_time, end_time)

    if archive_to in ["influxdb", "both"]:
        influxdb_count = archive_to_influxdb(records, period)

    deleted = False
    if delete_after:
        deleted = delete_archived_data(start_time, end_time, sensor_id)

    return {
        "status": "success",
        "period": period,
        "record_count": len(records),
        "time_range": {"start": start_time.isoformat(), "end": end_time.isoformat()},
        "file_path": file_path,
        "influxdb_archived": influxdb_count,
        "data_deleted": deleted,
    }


def list_archives(period: str = None) -> dict[str, Any]:
    """列出所有归档文件"""
    result = {}

    if period:
        period_dir = ARCHIVE_DIR / period
        if period_dir.exists():
            files = []
            for f in sorted(period_dir.glob("*.json"), reverse=True):
                stat = f.stat()
                files.append({
                    "filename": f.name,
                    "size_bytes": stat.st_size,
                    "created_at": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                    "path": str(f),
                })
            result[period] = files
    else:
        for p in ["daily", "weekly", "monthly", "quarterly", "yearly"]:
            period_dir = ARCHIVE_DIR / p
            if period_dir.exists():
                result[p] = len(list(period_dir.glob("*.json")))

    return result


def get_archive_info(filepath: str) -> dict:
    """获取归档文件信息"""
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)
    return {
        "archive_period": data.get("archive_period"),
        "start_time": data.get("start_time"),
        "end_time": data.get("end_time"),
        "record_count": data.get("record_count"),
        "created_at": data.get("created_at"),
    }


def restore_from_archive(
    filepath: str,
    target_bucket: str = None,
) -> int:
    """从归档文件恢复数据"""
    if target_bucket is None:
        target_bucket = INFLUXDB_BUCKET

    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)

    records = data.get("records", [])
    points = []
    for r in records:
        try:
            time_obj = datetime.fromisoformat(r["time"].replace("Z", "+00:00"))
            p = Point("sensor_reading")
            p.tag("sensor_id", r["sensor_id"])
            p.tag("sensor_type", r["sensor_type"])
            p.field("value", r["value"])
            p.field("unit", r["unit"])
            p.time(time_obj)
            points.append(p)
        except Exception:
            continue

    if points:
        write_points_immediate(points)

    return len(points)


def get_storage_stats() -> dict[str, Any]:
    """获取存储统计信息"""
    archive_stats = {}
    total_size = 0
    total_files = 0

    for period in ["daily", "weekly", "monthly", "quarterly", "yearly"]:
        period_dir = ARCHIVE_DIR / period
        if period_dir.exists():
            files = list(period_dir.glob("*.json"))
            size = sum(f.stat().st_size for f in files)
            archive_stats[period] = {
                "file_count": len(files),
                "size_bytes": size,
                "size_mb": round(size / 1024 / 1024, 2),
            }
            total_files += len(files)
            total_size += size

    return {
        "archive_dir": str(ARCHIVE_DIR),
        "total_files": total_files,
        "total_size_bytes": total_size,
        "total_size_mb": round(total_size / 1024 / 1024, 2),
        "by_period": archive_stats,
    }

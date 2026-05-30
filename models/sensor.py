from datetime import datetime
from pydantic import BaseModel, Field
from typing import Optional
from influxdb_client import Point


class SensorDataIn(BaseModel):
    sensor_id: str = Field(..., description="传感器唯一标识")
    sensor_type: str = Field(..., description="传感器类型: temperature/humidity/pressure/vibration")
    value: float = Field(..., description="传感器读数")
    unit: str = Field(default="", description="单位")
    timestamp: Optional[datetime] = Field(default=None, description="数据时间戳，为空则使用服务端时间")
    tags: Optional[dict[str, str]] = Field(default=None, description="附加标签")


class SensorDataBatchIn(BaseModel):
    records: list[SensorDataIn] = Field(..., description="批量传感器数据")


class SensorDataOut(BaseModel):
    time: str
    sensor_id: str
    sensor_type: str
    value: float
    unit: str


def to_point(data: SensorDataIn) -> Point:
    p = Point("sensor_reading")
    p.tag("sensor_id", data.sensor_id)
    p.tag("sensor_type", data.sensor_type)
    p.field("value", data.value)
    p.field("unit", data.unit)
    if data.tags:
        for k, v in data.tags.items():
            p.tag(k, v)
    if data.timestamp:
        p.time(data.timestamp)
    else:
        p.time(datetime.utcnow())
    return p

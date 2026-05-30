from fastapi import APIRouter, HTTPException
from models.sensor import SensorDataIn, SensorDataBatchIn, to_point
from services.influxdb import write_point_async, write_points_async

router = APIRouter(prefix="/api/data", tags=["数据接收"])


@router.post("/ingest", summary="单条数据上报")
async def ingest_single(data: SensorDataIn):
    try:
        point = to_point(data)
        ok = await write_point_async(point)
        if not ok:
            raise HTTPException(status_code=503, detail="写入队列已满，请稍后重试")
        return {"status": "ok", "message": "数据已进入写入队列"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/ingest/batch", summary="批量数据上报")
async def ingest_batch(batch: SensorDataBatchIn):
    try:
        points = [to_point(r) for r in batch.records]
        ok = await write_points_async(points)
        if not ok:
            raise HTTPException(status_code=503, detail="写入队列已满，请稍后重试")
        return {"status": "ok", "message": f"{len(points)} 条数据已进入写入队列"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

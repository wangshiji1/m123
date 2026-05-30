from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from services import archive as archive_service

router = APIRouter(prefix="/api/archive", tags=["数据归档"])


@router.post("/execute", summary="执行数据归档")
def execute_archive(
    period: str = Query(..., description="归档粒度: daily/weekly/monthly/quarterly/yearly"),
    sensor_id: str = Query(default=None, description="指定传感器（可选）"),
    archive_to: str = Query(default="both", description="归档位置: file/influxdb/both"),
    delete_after: bool = Query(default=False, description="归档后是否从主库删除"),
):
    try:
        result = archive_service.execute_archive(
            period=period,
            sensor_id=sensor_id,
            archive_to=archive_to,
            delete_after=delete_after,
        )
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/list", summary="列出归档文件")
def list_archives(
    period: str = Query(default=None, description="指定归档粒度，空则返回统计"),
):
    try:
        result = archive_service.list_archives(period)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/stats", summary="获取存储统计")
def get_stats():
    try:
        result = archive_service.get_storage_stats()
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/info", summary="获取归档文件信息")
def get_file_info(
    filepath: str = Query(..., description="归档文件路径"),
):
    try:
        result = archive_service.get_archive_info(filepath)
        return result
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="归档文件不存在")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/restore", summary="从归档恢复数据")
def restore_archive(
    filepath: str = Query(..., description="归档文件路径"),
    target_bucket: str = Query(default=None, description="目标 bucket，默认主 bucket"),
):
    try:
        count = archive_service.restore_from_archive(filepath, target_bucket)
        return {"status": "success", "restored_count": count}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="归档文件不存在")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/download", summary="下载归档文件")
def download_archive(
    filepath: str = Query(..., description="归档文件路径"),
):
    try:
        import os
        if not os.path.exists(filepath):
            raise HTTPException(status_code=404, detail="归档文件不存在")
        return FileResponse(
            filepath,
            media_type="application/json",
            filename=os.path.basename(filepath),
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

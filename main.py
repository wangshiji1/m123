from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from routers import data, dashboard, anomaly, archive
from services.influxdb import close, start_queue
from config import APP_HOST, APP_PORT
import uvicorn


@asynccontextmanager
async def lifespan(app: FastAPI):
    start_queue()
    yield
    close()


app = FastAPI(
    title="工业传感器时序数据平台",
    description="实时接收多类型传感器上报数据，计算极值、波动率、稳态时长，前端实现多维度图表展示、数据下钻、报表导出",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(data.router)
app.include_router(dashboard.router)
app.include_router(anomaly.router)
app.include_router(archive.router)

app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/", include_in_schema=False)
async def root():
    return FileResponse("static/index.html")


if __name__ == "__main__":
    uvicorn.run("main:app", host=APP_HOST, port=APP_PORT, reload=True)

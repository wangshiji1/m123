import asyncio
import threading
import queue
import time
from influxdb_client import InfluxDBClient, Point, WriteOptions
from influxdb_client.client.write_api import SYNCHRONOUS, ASYNCHRONOUS
from config import INFLUXDB_URL, INFLUXDB_TOKEN, INFLUXDB_ORG, INFLUXDB_BUCKET


_client: InfluxDBClient | None = None
_write_api = None
_query_api = None
_queue: queue.Queue | None = None
_queue_thread: threading.Thread | None = None
_queue_running = False

BATCH_SIZE = 500
FLUSH_INTERVAL = 0.5
MAX_QUEUE_SIZE = 100000


def get_client() -> InfluxDBClient:
    global _client
    if _client is None:
        _client = InfluxDBClient(url=INFLUXDB_URL, token=INFLUXDB_TOKEN, org=INFLUXDB_ORG)
    return _client


def get_write_api():
    global _write_api
    if _write_api is None:
        _write_api = get_client().write_api(
            write_options=WriteOptions(
                batch_size=BATCH_SIZE,
                flush_interval=int(FLUSH_INTERVAL * 1000),
                jitter_interval=0,
                retry_interval=500,
                max_retries=5,
                max_retry_delay=30000,
                exponential_base=2,
            )
        )
    return _write_api


def get_query_api():
    global _query_api
    if _query_api is None:
        _query_api = get_client().query_api()
    return _query_api


def _queue_worker():
    global _queue_running
    while _queue_running:
        batch = []
        try:
            while len(batch) < BATCH_SIZE and _queue_running:
                try:
                    item = _queue.get(timeout=FLUSH_INTERVAL)
                    batch.append(item)
                    _queue.task_done()
                except queue.Empty:
                    break
            if batch:
                _flush_batch(batch)
        except Exception as e:
            print(f"[InfluxDB Queue Worker] Error: {e}")
            time.sleep(1)


def _flush_batch(points: list[Point]):
    try:
        api = get_write_api()
        api.write(bucket=INFLUXDB_BUCKET, org=INFLUXDB_ORG, record=points)
    except Exception as e:
        print(f"[InfluxDB Flush] Error: {e}")


def start_queue():
    global _queue, _queue_thread, _queue_running
    if _queue is None:
        _queue = queue.Queue(maxsize=MAX_QUEUE_SIZE)
    if not _queue_running:
        _queue_running = True
        _queue_thread = threading.Thread(target=_queue_worker, daemon=True)
        _queue_thread.start()


def enqueue_point(point: Point) -> bool:
    if _queue is None:
        start_queue()
    try:
        _queue.put(point, block=False)
        return True
    except queue.Full:
        return False


def enqueue_points(points: list[Point]) -> bool:
    if _queue is None:
        start_queue()
    try:
        for p in points:
            _queue.put(p, block=False)
        return True
    except queue.Full:
        return False


def flush_queue():
    if _queue is not None:
        _queue.join()


def write_point(point: Point):
    enqueue_point(point)


def write_points(points: list[Point]):
    enqueue_points(points)


def write_point_immediate(point: Point):
    api = get_write_api()
    api.write(bucket=INFLUXDB_BUCKET, org=INFLUXDB_ORG, record=point)


def write_points_immediate(points: list[Point]):
    api = get_write_api()
    api.write(bucket=INFLUXDB_BUCKET, org=INFLUXDB_ORG, record=points)


async def write_point_async(point: Point) -> bool:
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, enqueue_point, point)


async def write_points_async(points: list[Point]) -> bool:
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, enqueue_points, points)


def query_flux(flux: str) -> list:
    api = get_query_api()
    tables = api.query(query=flux, org=INFLUXDB_ORG)
    return tables


async def query_flux_async(flux: str) -> list:
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, query_flux, flux)


def close():
    global _client, _write_api, _query_api, _queue_running
    _queue_running = False
    if _queue_thread and _queue_thread.is_alive():
        _queue_thread.join(timeout=5)
    if _write_api:
        _write_api.close()
    if _client:
        _client.close()
        _client = None
        _write_api = None
        _query_api = None

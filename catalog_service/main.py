import os
import sys
import time
from fastapi import FastAPI, HTTPException
from opentelemetry import trace

# Ensure root directory is in sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common.telemetry import (
    setup_telemetry,
    setup_logger,
    get_metrics_response,
    ObservabilityMiddleware,
)

SERVICE_NAME = "catalog-service"
setup_telemetry(SERVICE_NAME)
logger = setup_logger(SERVICE_NAME)
tracer = trace.get_tracer(SERVICE_NAME)

app = FastAPI(title="Catalog Service", version="1.0.0")
app.add_middleware(ObservabilityMiddleware, service_name=SERVICE_NAME, logger=logger)

# Catalog database
CATALOG_ITEMS = {
    "101": {"id": "101", "name": "Laptop ThinkPad T14", "price": 1200.0, "stock": 15},
    "102": {"id": "102", "name": "Mechanical Keyboard RGB", "price": 95.0, "stock": 42},
    "103": {"id": "103", "name": "Wireless Mouse Master 3S", "price": 80.0, "stock": 50},
    "104": {"id": "104", "name": "UltraWide Monitor 34-inch", "price": 450.0, "stock": 8},
}


@app.get("/health")
async def health():
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/metrics")
async def metrics():
    return get_metrics_response()


@app.get("/items")
async def list_items():
    with tracer.start_as_current_span("query_catalog_db") as span:
        time.sleep(0.01)  # simulate db query latency
        span.set_attribute("catalog.total_items", len(CATALOG_ITEMS))
        logger.info(f"Retrieved {len(CATALOG_ITEMS)} catalog items from database")
        return list(CATALOG_ITEMS.values())


@app.get("/items/{item_id}")
async def get_item(item_id: str):
    with tracer.start_as_current_span("fetch_item_details") as span:
        span.set_attribute("item.id", item_id)
        item = CATALOG_ITEMS.get(item_id)
        if not item:
            logger.warning(f"Catalog item '{item_id}' not found")
            raise HTTPException(status_code=404, detail="Item not found")
        logger.info(f"Found catalog item '{item_id}': {item['name']}")
        return item


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8002"))
    uvicorn.run(app, host="0.0.0.0", port=port)

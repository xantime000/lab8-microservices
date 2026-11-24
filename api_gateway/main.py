import os
import sys
import httpx
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

# Ensure root directory is in sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common.telemetry import (
    setup_telemetry,
    setup_logger,
    inject_trace_context,
    get_metrics_response,
    ObservabilityMiddleware,
)

SERVICE_NAME = "api-gateway"
setup_telemetry(SERVICE_NAME)
logger = setup_logger(SERVICE_NAME)

app = FastAPI(title="API Gateway", version="1.0.0")
app.add_middleware(ObservabilityMiddleware, service_name=SERVICE_NAME, logger=logger)

# Internal URLs
AUTH_SERVICE_URL = os.getenv("AUTH_SERVICE_URL", "http://localhost:8001")
CATALOG_SERVICE_URL = os.getenv("CATALOG_SERVICE_URL", "http://localhost:8002")
ORDER_SERVICE_URL = os.getenv("ORDER_SERVICE_URL", "http://localhost:8003")


@app.get("/health")
async def health():
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/metrics")
async def metrics():
    return get_metrics_response()


@app.post("/api/auth/login")
async def login_proxy(request: Request):
    body = await request.json()
    headers = inject_trace_context({})
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(f"{AUTH_SERVICE_URL}/login", json=body, headers=headers)
        return JSONResponse(status_code=resp.status_code, content=resp.json())


@app.get("/api/catalog")
async def catalog_proxy(request: Request):
    headers = inject_trace_context({})
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(f"{CATALOG_SERVICE_URL}/items", headers=headers)
        return JSONResponse(status_code=resp.status_code, content=resp.json())


@app.post("/api/orders")
async def create_order_proxy(request: Request):
    body = await request.json()
    headers = inject_trace_context({})
    logger.info("Gateway routing order creation request to Order Service", extra={"custom_data": {"order_data": body}})
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(f"{ORDER_SERVICE_URL}/orders", json=body, headers=headers)
        return JSONResponse(status_code=resp.status_code, content=resp.json())


@app.get("/api/orders/{order_id}")
async def get_order_proxy(order_id: str, request: Request):
    headers = inject_trace_context({})
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(f"{ORDER_SERVICE_URL}/orders/{order_id}", headers=headers)
        return JSONResponse(status_code=resp.status_code, content=resp.json())


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)

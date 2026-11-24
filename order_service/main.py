import os
import sys
import time
import uuid
import httpx
from typing import List, Optional
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

# Ensure root directory is in sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common.telemetry import (
    setup_telemetry,
    setup_logger,
    inject_trace_context,
    get_metrics_response,
    ObservabilityMiddleware,
    ORDERS_CREATED,
    ERRORS_COUNT,
)

SERVICE_NAME = "order-service"
setup_telemetry(SERVICE_NAME)
logger = setup_logger(SERVICE_NAME)
tracer = trace.get_tracer(SERVICE_NAME)

app = FastAPI(title="Order Service", version="1.0.0")
app.add_middleware(ObservabilityMiddleware, service_name=SERVICE_NAME, logger=logger)

PAYMENT_SERVICE_URL = os.getenv("PAYMENT_SERVICE_URL", "http://localhost:8004")

# In-memory orders store
ORDERS_STORE = {}


class OrderItem(BaseModel):
    item_id: str
    quantity: int
    price: float


class CreateOrderRequest(BaseModel):
    user_id: str
    items: List[OrderItem]
    simulate_payment_error: Optional[bool] = False


@app.get("/health")
async def health():
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/metrics")
async def metrics():
    return get_metrics_response()


@app.post("/orders")
async def create_order(req: CreateOrderRequest):
    # Span requirement: create_order
    with tracer.start_as_current_span("create_order") as span:
        order_id = f"ord-{uuid.uuid4().hex[:8]}"
        span.set_attribute("order.id", order_id)
        span.set_attribute("order.user_id", req.user_id)

        # 1. Calculation & validation child span
        with tracer.start_as_current_span("calculate_order_total") as calc_span:
            total_amount = sum(item.price * item.quantity for item in req.items)
            calc_span.set_attribute("order.items_count", len(req.items))
            calc_span.set_attribute("order.total_amount", total_amount)
            time.sleep(0.01)

        logger.info(
            f"Created preliminary order {order_id} for user {req.user_id}, total: ${total_amount:.2f}",
            extra={"custom_data": {"order_id": order_id, "amount": total_amount}}
        )

        # 2. Call Payment Service with W3C Trace Context propagation
        payment_payload = {
            "order_id": order_id,
            "user_id": req.user_id,
            "amount": total_amount,
            "simulate_error": req.simulate_payment_error
        }

        headers = inject_trace_context({})
        logger.info(f"Dispatching payment request to {PAYMENT_SERVICE_URL}/payments for order {order_id}")

        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                resp = await client.post(
                    f"{PAYMENT_SERVICE_URL}/payments",
                    json=payment_payload,
                    headers=headers
                )
                payment_result = resp.json()
            except Exception as exc:
                span.set_status(Status(StatusCode.ERROR, f"Payment service connection failed: {exc}"))
                logger.error(f"Failed to communicate with Payment Service for order {order_id}: {exc}")
                ORDERS_CREATED.labels(status="failed").inc()
                ERRORS_COUNT.labels(service=SERVICE_NAME, error_type="PaymentServiceUnavailable").inc()
                raise HTTPException(status_code=503, detail="Payment service unavailable")

        # 3. Check payment status
        if resp.status_code != 200 or payment_result.get("status") != "success":
            error_reason = payment_result.get("detail", "Payment declined")
            span.set_status(Status(StatusCode.ERROR, error_reason))
            logger.error(
                f"Order {order_id} failed: payment was declined. Reason: {error_reason}",
                extra={"custom_data": {"order_id": order_id, "error": error_reason}}
            )
            ORDERS_CREATED.labels(status="failed").inc()
            ERRORS_COUNT.labels(service=SERVICE_NAME, error_type="PaymentDeclined").inc()
            
            order_record = {
                "order_id": order_id,
                "user_id": req.user_id,
                "amount": total_amount,
                "status": "cancelled",
                "reason": error_reason
            }
            ORDERS_STORE[order_id] = order_record
            raise HTTPException(status_code=400, detail=f"Order rejected: {error_reason}")

        # 4. Successful order finalization
        span.set_attribute("order.payment_id", payment_result.get("payment_id", "unknown"))
        ORDERS_CREATED.labels(status="completed").inc()
        
        order_record = {
            "order_id": order_id,
            "user_id": req.user_id,
            "amount": total_amount,
            "status": "confirmed",
            "payment_id": payment_result.get("payment_id")
        }
        ORDERS_STORE[order_id] = order_record

        logger.info(
            f"Order {order_id} confirmed and successfully completed!",
            extra={"custom_data": {"order_id": order_id, "payment_id": payment_result.get("payment_id")}}
        )

        return {
            "order_id": order_id,
            "status": "confirmed",
            "amount": total_amount,
            "payment": payment_result
        }


@app.get("/orders/{order_id}")
async def get_order(order_id: str):
    order = ORDERS_STORE.get(order_id)
    if not order:
        logger.warning(f"Order query failed: {order_id} not found")
        raise HTTPException(status_code=404, detail="Order not found")
    return order


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8003"))
    uvicorn.run(app, host="0.0.0.0", port=port)

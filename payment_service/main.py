import os
import sys
import time
import uuid
import httpx
from typing import Optional
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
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
    PAYMENTS_PROCESSED,
    ERRORS_COUNT,
)

SERVICE_NAME = "payment-service"
setup_telemetry(SERVICE_NAME)
logger = setup_logger(SERVICE_NAME)
tracer = trace.get_tracer(SERVICE_NAME)

app = FastAPI(title="Payment Service", version="1.0.0")
app.add_middleware(ObservabilityMiddleware, service_name=SERVICE_NAME, logger=logger)

NOTIFICATION_SERVICE_URL = os.getenv("NOTIFICATION_SERVICE_URL", "http://localhost:8005")


class ProcessPaymentRequest(BaseModel):
    order_id: str
    user_id: str
    amount: float
    simulate_error: Optional[bool] = False


@app.get("/health")
async def health():
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/metrics")
async def metrics():
    return get_metrics_response()


@app.post("/payments")
async def process_payment(req: ProcessPaymentRequest):
    # Span requirement: process_payment
    with tracer.start_as_current_span("process_payment") as span:
        payment_id = f"pay-{uuid.uuid4().hex[:8]}"
        span.set_attribute("payment.id", payment_id)
        span.set_attribute("payment.order_id", req.order_id)
        span.set_attribute("payment.amount", req.amount)

        logger.info(
            f"Initiating payment {payment_id} for order {req.order_id}, amount: ${req.amount:.2f}",
            extra={"custom_data": {"payment_id": payment_id, "amount": req.amount}}
        )

        # 1. Processing / gateway simulation
        with tracer.start_as_current_span("charge_credit_card") as charge_span:
            charge_span.set_attribute("payment.provider", "AcquiringBank")
            time.sleep(0.03)  # simulate bank latency

            if req.simulate_error or req.amount > 10000.0:
                error_msg = "Card declined: insufficient funds or credit limit exceeded"
                charge_span.set_status(Status(StatusCode.ERROR, error_msg))
                span.set_status(Status(StatusCode.ERROR, error_msg))
                
                logger.error(
                    f"Payment failure for order {req.order_id}: {error_msg}",
                    extra={"custom_data": {"payment_id": payment_id, "error": error_msg}}
                )
                PAYMENTS_PROCESSED.labels(status="failed").inc()
                ERRORS_COUNT.labels(service=SERVICE_NAME, error_type="CardDeclined").inc()

                return JSONResponse(
                    status_code=400,
                    content={"status": "failed", "payment_id": payment_id, "detail": error_msg}
                )

        PAYMENTS_PROCESSED.labels(status="success").inc()
        logger.info(
            f"Payment {payment_id} charged successfully for order {req.order_id}",
            extra={"custom_data": {"payment_id": payment_id, "status": "approved"}}
        )

        # 2. Call Notification Service with W3C Trace Context propagation
        notification_payload = {
            "user_id": req.user_id,
            "order_id": req.order_id,
            "payment_id": payment_id,
            "message": f"Payment of ${req.amount:.2f} for order {req.order_id} was successfully processed!"
        }

        headers = inject_trace_context({})
        logger.info(f"Triggering payment receipt notification for user {req.user_id}")

        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                await client.post(
                    f"{NOTIFICATION_SERVICE_URL}/notifications",
                    json=notification_payload,
                    headers=headers
                )
            except Exception as exc:
                logger.warning(f"Notification service call failed for payment {payment_id}: {exc}")

        return {
            "status": "success",
            "payment_id": payment_id,
            "order_id": req.order_id,
            "amount": req.amount
        }


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8004"))
    uvicorn.run(app, host="0.0.0.0", port=port)

import os
import sys
import time
import uuid
from typing import Optional
from fastapi import FastAPI
from pydantic import BaseModel
from opentelemetry import trace

# Ensure root directory is in sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common.telemetry import (
    setup_telemetry,
    setup_logger,
    get_metrics_response,
    ObservabilityMiddleware,
    NOTIFICATIONS_SENT,
)

SERVICE_NAME = "notification-service"
setup_telemetry(SERVICE_NAME)
logger = setup_logger(SERVICE_NAME)
tracer = trace.get_tracer(SERVICE_NAME)

app = FastAPI(title="Notification Service", version="1.0.0")
app.add_middleware(ObservabilityMiddleware, service_name=SERVICE_NAME, logger=logger)


class NotificationRequest(BaseModel):
    user_id: str
    order_id: str
    payment_id: Optional[str] = None
    message: str


@app.get("/health")
async def health():
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/metrics")
async def metrics():
    return get_metrics_response()


@app.post("/notifications")
async def send_notification(req: NotificationRequest):
    # Span requirement: send_notification
    with tracer.start_as_current_span("send_notification") as span:
        notif_id = f"notif-{uuid.uuid4().hex[:8]}"
        span.set_attribute("notification.id", notif_id)
        span.set_attribute("notification.user_id", req.user_id)
        span.set_attribute("notification.order_id", req.order_id)

        with tracer.start_as_current_span("render_and_dispatch_email"):
            time.sleep(0.02)  # simulate email dispatch latency

        logger.info(
            f"Notification {notif_id} dispatched to user {req.user_id} regarding order {req.order_id}",
            extra={"custom_data": {"notif_id": notif_id, "order_id": req.order_id}}
        )

        NOTIFICATIONS_SENT.labels(channel="email").inc()

        return {
            "status": "sent",
            "notification_id": notif_id,
            "user_id": req.user_id,
            "order_id": req.order_id
        }


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8005"))
    uvicorn.run(app, host="0.0.0.0", port=port)

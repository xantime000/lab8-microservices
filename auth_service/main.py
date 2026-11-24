import os
import sys
import uuid
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from opentelemetry import trace

# Ensure root directory is in sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common.telemetry import (
    setup_telemetry,
    setup_logger,
    get_metrics_response,
    ObservabilityMiddleware,
)

SERVICE_NAME = "auth-service"
setup_telemetry(SERVICE_NAME)
logger = setup_logger(SERVICE_NAME)
tracer = trace.get_tracer(SERVICE_NAME)

app = FastAPI(title="Auth Service", version="1.0.0")
app.add_middleware(ObservabilityMiddleware, service_name=SERVICE_NAME, logger=logger)


class LoginRequest(BaseModel):
    username: str
    password: str


# In-memory user database
USERS_DB = {
    "admin": "admin123",
    "alex": "secret123",
    "daniil": "secret456",
}


@app.get("/health")
async def health():
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/metrics")
async def metrics():
    return get_metrics_response()


@app.post("/login")
async def login(req: LoginRequest):
    with tracer.start_as_current_span("verify_credentials") as span:
        span.set_attribute("user.username", req.username)
        logger.info(f"Authenticating user '{req.username}'")
        
        expected_pass = USERS_DB.get(req.username)
        if not expected_pass or expected_pass != req.password:
            logger.warning(f"Failed login attempt for user '{req.username}': invalid credentials")
            raise HTTPException(status_code=401, detail="Invalid credentials")

        token = f"jwt-mock-token-{uuid.uuid4().hex[:16]}"
        logger.info(f"User '{req.username}' authenticated successfully, token generated")
        return {"token": token, "username": req.username, "status": "authenticated"}


@app.get("/verify")
async def verify(token: str):
    with tracer.start_as_current_span("validate_token"):
        if token.startswith("jwt-mock-token-"):
            return {"valid": True, "user": "verified_user"}
        logger.warning(f"Rejected invalid authentication token: {token}")
        raise HTTPException(status_code=401, detail="Invalid token")


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8001"))
    uvicorn.run(app, host="0.0.0.0", port=port)

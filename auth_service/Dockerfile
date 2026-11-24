FROM python:3.10-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY common/ ./common/
COPY auth_service/ ./auth_service/

ENV PYTHONPATH=/app
ENV LOG_DIR=/var/log/services
ENV PORT=8001

CMD ["python", "auth_service/main.py"]

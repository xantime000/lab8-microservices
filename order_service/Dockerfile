FROM python:3.10-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY common/ ./common/
COPY order_service/ ./order_service/

ENV PYTHONPATH=/app
ENV LOG_DIR=/var/log/services
ENV PORT=8003

CMD ["python", "order_service/main.py"]

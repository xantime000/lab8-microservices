FROM python:3.10-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY common/ ./common/
COPY payment_service/ ./payment_service/

ENV PYTHONPATH=/app
ENV LOG_DIR=/var/log/services
ENV PORT=8004

CMD ["python", "payment_service/main.py"]

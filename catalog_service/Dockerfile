FROM python:3.10-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY common/ ./common/
COPY catalog_service/ ./catalog_service/

ENV PYTHONPATH=/app
ENV LOG_DIR=/var/log/services
ENV PORT=8002

CMD ["python", "catalog_service/main.py"]

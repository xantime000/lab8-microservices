# Лабораторная работа №8: Observability в микросервисной архитектуре

**Тема:** Централизованное логирование (Loki/Promtail), распределенная трассировка (Jaeger + OpenTelemetry) и сбор метрик (Prometheus + Grafana).  
**Учебное заведение:** Национальный исследовательский Томский политехнический университет (ТПУ)  
**Инженерная школа:** ИШИТР, Отделение информационных технологий  
**Группа:** 8И42  
**Авторы:** Довидович Александр, Петрушенко Даниил  

---

## 1. Архитектура системы

Проект реализует распределенную систему интернет-магазина из 6 микросервисов и полноценный инфраструктурный стек Observability:

```
[ Покупатель / Клиент ]
           │
           ▼
    [ API Gateway (8000) ]
     │      │         │
     ▼      ▼         ▼
[Auth:8001] [Catalog:8002] [Order Service (8003)]
                              │ (W3C traceparent)
                              ▼
                           [Payment Service (8004)]
                              │ (W3C traceparent)
                              ▼
                           [Notification Service (8005)]

═══════════════════════════════════════════════════════════════════════
ИНФРАСТРУКТУРА OBSERVABILITY:
• Метрики:     Микросервисы (/metrics) ──[Pull: 5s]──> Prometheus (9090)
• Трейсинг:    Микросервисы (OTel SDK) ──[OTLP HTTP]──> Jaeger (16686 / 4318)
• Логирование: Микросервисы (JSON) ──> Promtail (9080) ──> Loki (3100)
• Визуализация: Grafana (3000) <── DataSources: Prometheus, Loki, Jaeger
```

---

## 2. Быстрый запуск

### Вариант 1: Запуск полного стека через Docker Compose
```bash
docker-compose up --build -d
```
После старта доступны следующие сервисы:
- **Grafana UI:** [http://localhost:3000](http://localhost:3000) (логин: `admin`, пароль: `admin`)
  - *Технический дашборд:* [http://localhost:3000/d/technical-observability](http://localhost:3000/d/technical-observability)
  - *Бизнес-дашборд:* [http://localhost:3000/d/business-observability](http://localhost:3000/d/business-observability)
- **Jaeger UI:** [http://localhost:16686](http://localhost:16686)
- **Prometheus UI:** [http://localhost:9090](http://localhost:9090)
- **API Gateway Docs:** [http://localhost:8000/docs](http://localhost:8000/docs)

### Вариант 2: Локальный запуск на Windows (без Docker)
```bash
pip install -r requirements.txt
python run_local.py
```

---

## 3. Запуск автоматизированного тестового набора

В отдельном окне терминала выполните команду:
```bash
python test_observability.py
```

Скрипт последовательно выполняет:
1. Проверку доступности всех 6 микросервисов (`/health`).
2. Аутентификацию и запрос каталога через API Gateway.
3. Сквозной трейс создания заказа: `Gateway` -> `Order Service` -> `Payment Service` -> `Notification Service` с фиксацией единого `TraceID`.
4. Симуляцию отклонения оплаты и проверку фиксации ошибки в логах Loki, статуса `error=true` в Jaeger и роста счетчика `errors_total` в Prometheus.
5. Генерацию серийного трафика для заполнения графиков дашбордов Grafana.
6. Верификацию метрик `http_requests_total`, `http_request_duration_seconds`, `orders_created_total`, `payments_processed_total`, `notifications_sent_total`.

---

## 4. Особенности реализации Observability

### 1. Распределенная трассировка (OpenTelemetry + Jaeger)
- Реализована инициализация `TracerProvider` с экспортером `OTLPSpanExporter` в коллектор Jaeger по протоколу OTLP HTTP.
- Настроен `W3CTraceContextPropagator` для проброса заголовка `traceparent` сквозь сетевые вызовы между микросервисами.
- Сформированы вложенные спаны ключевых операций:
  - `create_order`, `calculate_order_total`
  - `process_payment`, `charge_credit_card`
  - `send_notification`, `render_and_dispatch_email`

### 2. Централизованное логирование (Loki + Promtail)
- Все микросервисы формируют структурированные JSON-логи с полями:
  `timestamp`, `service_name`, `level`, `trace_id`, `span_id`, `message`, `data`.
- Настроена сквозная корреляция: в Grafana из лога Loki с `trace_id` можно в 1 клик перейти к трейсу в Jaeger, и обратно из Jaeger к логам в Loki (`tracesToLogsV2`).

### 3. Сбор метрик (Prometheus + Grafana)
- Каждый микросервис предоставляет эндпоинт `/metrics` в формате OpenMetrics.
- Обязательные метрики:
  - `http_requests_total` (с лейблами method, endpoint, status, service)
  - `http_request_duration_seconds` (гистограмма задержек по корзинам)
  - `errors_total` (счетчик ошибок по типам)
  - Бизнес-метрики: `orders_created_total`, `payments_processed_total`, `notifications_sent_total`.
- Автоматический провижининг двух дашбордов в Grafana:
  - **Технический:** RPS, квантили p50/p95, ошибки, живой поток логов.
  - **Бизнесовый:** Число заказов, успешные и отклоненные платежи, отправленные уведомления.

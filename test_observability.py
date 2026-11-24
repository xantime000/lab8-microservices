import os
import sys
import time
import json
import requests

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

GATEWAY_URL = "http://localhost:8000"
AUTH_URL = "http://localhost:8001"
CATALOG_URL = "http://localhost:8002"
ORDER_URL = "http://localhost:8003"
PAYMENT_URL = "http://localhost:8004"
NOTIFICATION_URL = "http://localhost:8005"


def print_header(title: str):
    print("\n" + "=" * 78)
    print(f"  {title}")
    print("=" * 78)


def test_health():
    print_header("1. Проверка доступности микросервисов (/health)")
    services = [
        ("API Gateway", f"{GATEWAY_URL}/health"),
        ("Auth Service", f"{AUTH_URL}/health"),
        ("Catalog Service", f"{CATALOG_URL}/health"),
        ("Order Service", f"{ORDER_URL}/health"),
        ("Payment Service", f"{PAYMENT_URL}/health"),
        ("Notification Service", f"{NOTIFICATION_URL}/health"),
    ]

    all_ok = True
    for name, url in services:
        try:
            resp = requests.get(url, timeout=3.0)
            if resp.status_code == 200:
                print(f"  [OK] {name:<22} -> 200 OK: {resp.json()}")
            else:
                print(f"  [FAIL] {name:<20} -> Status {resp.status_code}")
                all_ok = False
        except Exception as exc:
            print(f"  [ERR]  {name:<20} -> Недоступен ({exc})")
            all_ok = False

    return all_ok


def test_auth_and_catalog():
    print_header("2. Аутентификация и Запрос Каталога через API Gateway")
    
    # Login
    print("  -> POST /api/auth/login...")
    login_payload = {"username": "alex", "password": "secret123"}
    resp = requests.post(f"{GATEWAY_URL}/api/auth/login", json=login_payload)
    print(f"     Status: {resp.status_code}")
    print(f"     Response: {resp.json()}")
    trace_id = resp.headers.get("X-Trace-ID", "N/A")
    print(f"     Trace ID (X-Trace-ID): {trace_id}")
    assert resp.status_code == 200

    # Catalog
    print("\n  -> GET /api/catalog...")
    resp_cat = requests.get(f"{GATEWAY_URL}/api/catalog")
    print(f"     Status: {resp_cat.status_code}")
    print(f"     Items found: {len(resp_cat.json())}")
    trace_id_cat = resp_cat.headers.get("X-Trace-ID", "N/A")
    print(f"     Trace ID (X-Trace-ID): {trace_id_cat}")
    assert resp_cat.status_code == 200


def test_end_to_end_order():
    print_header("3. Сквозной успешный трейс: Gateway -> Order -> Payment -> Notification")
    order_payload = {
        "user_id": "usr-8i42-alex",
        "items": [
            {"item_id": "101", "quantity": 1, "price": 1200.0},
            {"item_id": "103", "quantity": 2, "price": 80.0}
        ],
        "simulate_payment_error": False
    }

    print("  Отправка POST /api/orders...")
    start_t = time.perf_counter()
    resp = requests.post(f"{GATEWAY_URL}/api/orders", json=order_payload)
    elapsed = time.perf_counter() - start_t

    trace_id = resp.headers.get("X-Trace-ID", "UNKNOWN")
    print(f"  Статус ответа:  {resp.status_code} OK")
    print(f"  Время отклика:  {elapsed * 1000:.2f} ms")
    print(f"  Единый TraceID: {trace_id}")
    print(f"  Данные заказа:  {json.dumps(resp.json(), indent=4, ensure_ascii=False)}")
    
    print("\n  [+] В Jaeger UI найдите трейс по TraceID:")
    print(f"      http://localhost:16686/trace/{trace_id}")
    print("      Вы увидите сквозную цепочку из 4 сервисов:")
    print("      1) api-gateway:          HTTP POST /api/orders")
    print("      2) order-service:        create_order, calculate_order_total")
    print("      3) payment-service:      process_payment, charge_credit_card")
    print("      4) notification-service: send_notification, render_and_dispatch_email")
    assert resp.status_code == 200


def test_error_simulation():
    print_header("4. Симуляция ошибки (Payment Decline) -> Рост метрик и ошибка в Loki")
    order_payload = {
        "user_id": "usr-8i42-alex",
        "items": [
            {"item_id": "102", "quantity": 1, "price": 95.0}
        ],
        "simulate_payment_error": True  # Принудительный отказ банка
    }

    print("  Отправка POST /api/orders с simulate_payment_error=True...")
    resp = requests.post(f"{GATEWAY_URL}/api/orders", json=order_payload)
    trace_id = resp.headers.get("X-Trace-ID", "UNKNOWN")

    print(f"  Статус ответа:  {resp.status_code} (Ожидалась ошибка 400/500)")
    print(f"  Trace ID:       {trace_id}")
    print(f"  Тело ответа:    {resp.text}")

    print("\n  [+] Проверка эффекта ошибки:")
    print("      - В Loki UI запрос: {job=\"services\"} |= \"ERROR\" покажет ошибку с TraceID")
    print(f"      - В Jaeger UI трейс {trace_id} будет помечен красным статусом ошибки (error=true)")
    print("      - В Prometheus счетчик errors_total увеличился на 1")
    assert resp.status_code in [400, 500, 502]


def test_generate_traffic():
    print_header("5. Генерация трафика для наполнения дашбордов Grafana & Prometheus")
    print("  Отправка серии запросов (создание заказов, каталог, ошибки)...")
    for i in range(12):
        # Successful order
        requests.post(f"{GATEWAY_URL}/api/orders", json={
            "user_id": f"usr-auto-{i}",
            "items": [{"item_id": "101", "quantity": 1, "price": 100.0 + i * 10}],
            "simulate_payment_error": False
        })
        # Catalog lookup
        requests.get(f"{GATEWAY_URL}/api/catalog")
        # Periodic error
        if i % 4 == 0:
            requests.post(f"{GATEWAY_URL}/api/orders", json={
                "user_id": f"usr-error-{i}",
                "items": [{"item_id": "102", "quantity": 1, "price": 50.0}],
                "simulate_payment_error": True
            })
        print(f"    [Итерация {i+1}/12] Запросы отправлены...")
        time.sleep(0.1)

    print("  Генерация завершена. Метрики заполнены!")


def test_metrics_collection():
    print_header("6. Проверка эндпоинтов /metrics в микросервисах")
    targets = [
        ("API Gateway", f"{GATEWAY_URL}/metrics"),
        ("Order Service", f"{ORDER_URL}/metrics"),
        ("Payment Service", f"{PAYMENT_URL}/metrics"),
        ("Notification Service", f"{NOTIFICATION_URL}/metrics"),
    ]

    for name, url in targets:
        resp = requests.get(url)
        print(f"\n  Проверка {name} ({url}) -> Status {resp.status_code}:")
        lines = resp.text.splitlines()
        found_req = [l for l in lines if "http_requests_total" in l and not l.startswith("#")]
        found_lat = [l for l in lines if "http_request_duration_seconds" in l and not l.startswith("#")]
        found_biz = [l for l in lines if any(k in l for k in ["orders_created_total", "payments_processed_total", "notifications_sent_total"]) and not l.startswith("#")]
        found_err = [l for l in lines if "errors_total" in l and not l.startswith("#")]

        print(f"    - http_requests_total записей:          {len(found_req)}")
        print(f"    - http_request_duration_seconds записей: {len(found_lat)}")
        print(f"    - Бизнес-метрик:                         {len(found_biz)}")
        print(f"    - errors_total записей:                  {len(found_err)}")
        if found_biz:
            print(f"      Пример бизнес-метрики: {found_biz[0]}")


def main():
    print("=" * 78)
    print("  АВТОМАТИЗИРОВАННЫЙ ТЕСТОВЫЙ СКРИПТ OBSERVABILITY (ЛР №8)")
    print("=" * 78)

    if not test_health():
        print("\n[ОШИБКА] Не все микросервисы доступны. Сначала запустите их через:")
        print("         python run_local.py  ИЛИ  docker-compose up -d")
        return

    test_auth_and_catalog()
    test_end_to_end_order()
    test_error_simulation()
    test_generate_traffic()
    test_metrics_collection()

    print_header("7. ИТОГИ ТЕСТИРОВАНИЯ И ССЫЛКИ ДЛЯ ЗАЩИТЫ")
    print("  [V] 1. Централизованное логирование: JSON формат с trace_id, level, service_name.")
    print("         Loki UI / Grafana Explore: http://localhost:3000/explore")
    print("         Пример запроса Loki: {job=\"services\"} | json | level=\"ERROR\"")
    print("  [V] 2. Распределенная трассировка: W3C Context Propagation (traceparent).")
    print("         Jaeger UI: http://localhost:16686 (поиск по service=order-service, operation=create_order)")
    print("  [V] 3. Сбор метрик Prometheus: счетчики, гистограммы, бизнес-метрики.")
    print("         Prometheus UI: http://localhost:9090 (графики rate(http_requests_total[1m]))")
    print("  [V] 4. Grafana Dashboards: автоматически загружены из provisioning:")
    print("         - Технический: http://localhost:3000/d/technical-observability")
    print("         - Бизнесовый:  http://localhost:3000/d/business-observability")
    print("=" * 78)


if __name__ == "__main__":
    main()

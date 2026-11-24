import os
import sys
import time
import subprocess

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))


def main():
    print("=" * 75)
    print("  ЛОКАЛЬНЫЙ ЗАПУСК ЛАБОРАТОРНОЙ РАБОТЫ №8 (OBSERVABILITY STACK)")
    print("  TPU | Кафедра ИС | Довидович А., Петрушенко Д. (Группа 8И42)")
    print("=" * 75)

    env = os.environ.copy()
    env["PYTHONPATH"] = CURRENT_DIR
    env["LOG_DIR"] = os.path.join(CURRENT_DIR, "logs")
    env["JAEGER_OTLP_ENDPOINT"] = os.getenv("JAEGER_OTLP_ENDPOINT", "http://localhost:4318/v1/traces")
    env["AUTH_SERVICE_URL"] = "http://127.0.0.1:8001"
    env["CATALOG_SERVICE_URL"] = "http://127.0.0.1:8002"
    env["ORDER_SERVICE_URL"] = "http://127.0.0.1:8003"
    env["PAYMENT_SERVICE_URL"] = "http://127.0.0.1:8004"
    env["NOTIFICATION_SERVICE_URL"] = "http://127.0.0.1:8005"

    services = [
        ("Auth Service (8001)", "auth_service.main:app", "8001"),
        ("Catalog Service (8002)", "catalog_service.main:app", "8002"),
        ("Notification Service (8005)", "notification_service.main:app", "8005"),
        ("Payment Service (8004)", "payment_service.main:app", "8004"),
        ("Order Service (8003)", "order_service.main:app", "8003"),
        ("API Gateway (8000)", "api_gateway.main:app", "8000"),
    ]

    processes = []
    try:
        for idx, (name, target, port) in enumerate(services, 1):
            print(f"[{idx}/{len(services)}] Запуск {name}...")
            proc = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", target, "--host", "127.0.0.1", "--port", port, "--log-level", "warning"],
                env=env,
                cwd=CURRENT_DIR
            )
            processes.append((name, proc))
            time.sleep(0.6)

        print("\n" + "=" * 75)
        print("  ВСЕ 6 МИКРОСЕРВИСОВ УСПЕШНО ЗАПУЩЕНЫ!")
        print("  -> API Gateway:        http://localhost:8000/docs")
        print("  -> Auth Service:       http://localhost:8001/docs")
        print("  -> Catalog Service:    http://localhost:8002/docs")
        print("  -> Order Service:      http://localhost:8003/docs")
        print("  -> Payment Service:    http://localhost:8004/docs")
        print("  -> Notification:       http://localhost:8005/docs")
        print("-" * 75)
        print("  ИНФРАСТРУКТУРА OBSERVABILITY (если запущена через docker-compose):")
        print("  -> Grafana UI:         http://localhost:3000 (admin / admin)")
        print("  -> Jaeger UI:          http://localhost:16686 (Трассировка W3C)")
        print("  -> Prometheus UI:      http://localhost:9090 (Метрики TSDB)")
        print("  -> Loki API:           http://localhost:3100 (Централизованные логи)")
        print("-" * 75)
        print("  Запуск сквозных тестов: python test_observability.py")
        print("=" * 75)
        print("\nНажмите Ctrl+C для плавной остановки микросервисов...\n")

        while True:
            time.sleep(1)
            for name, proc in processes:
                if proc.poll() is not None:
                    print(f"Внимание: процесс {name} завершился с кодом {proc.returncode}")
                    return

    except KeyboardInterrupt:
        print("\nОстановка сервисов...")
    finally:
        for name, proc in processes:
            print(f"Останавливаю {name} (PID {proc.pid})...")
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        print("Все микросервисы остановлены.")


if __name__ == "__main__":
    main()

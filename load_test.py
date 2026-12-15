"""Проверка отдельного процесса с временной базой, без изменения очереди."""

import asyncio
import math
import os
import subprocess
import sys
import tempfile
import time

import httpx


async def run():
    url = "http://127.0.0.1:31751"
    async with httpx.AsyncClient(base_url=url, timeout=10, trust_env=False) as client:
        for _ in range(200):
            if server.poll() is not None:
                raise RuntimeError("Сервер не запущен")
            try:
                if (await client.get("/options")).json()["online"]:
                    break
            except httpx.ConnectError:
                pass
            await asyncio.sleep(0.1)
        else:
            raise TimeoutError("Сервер не готов")

        async def measure(i):
            await asyncio.sleep(start + i / 10 - time.perf_counter())
            before = time.perf_counter()
            response = await client.post(
                "/predict", json={"text": ("Не работает оплата картой. " * 120)[:3000]}
            )
            response.raise_for_status()
            return (time.perf_counter() - before) * 1000

        start = time.perf_counter()
        times = sorted(await asyncio.gather(*(measure(i) for i in range(100))))
        p95 = times[math.ceil(0.95 * len(times)) - 1]
        print("# Нагрузочный тест\n")
        print(
            "Локальный Uvicorn, 1 процесс, SQLite, после старта. POST /predict, 3 000 символов."
        )
        print("100 запросов с частотой 10 запросов/с. Все ответы HTTP 200.\n")
        print(
            f"p95 — {p95:.1f} мс, максимум — {max(times):.1f} мс. Цель p95 ≤ 2 000 мс."
        )
        print("\nПовторный запуск — `.venv/bin/python load_test.py`.")
        assert p95 <= 2000


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app:app",
                "--port",
                "31751",
                "--log-level",
                "warning",
            ],
            env=dict(os.environ, DEMO="0", TICKETS_DB=tmp + "/test.db"),
        )
        try:
            asyncio.run(run())
        finally:
            server.terminate()
            server.wait()

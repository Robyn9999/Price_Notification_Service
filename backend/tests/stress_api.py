import asyncio
import statistics
import time
import httpx

API_BASE = "http://35.202.144.163:8000"
EMAIL = "onehitwonder193@gmail.com"
PASSWORD = "maow"  # Your Price Tracker account password
TOTAL_REQUESTS = 200
CONCURRENCY = 25


async def main():
    async with httpx.AsyncClient(base_url=API_BASE, timeout=15.0) as client:
        login = await client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
        login.raise_for_status()
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        sem = asyncio.Semaphore(CONCURRENCY)
        latencies = []
        errors = 0

        async def hit_bookmarks():
            nonlocal errors
            async with sem:
                t0 = time.perf_counter()
                try:
                    r = await client.get("/bookmarks", headers=headers)
                    if r.status_code != 200:
                        errors += 1
                except Exception:
                    errors += 1
                finally:
                    latencies.append((time.perf_counter() - t0) * 1000)

        wall_start = time.perf_counter()
        await asyncio.gather(*(hit_bookmarks() for _ in range(TOTAL_REQUESTS)))
        wall_elapsed = time.perf_counter() - wall_start

    latencies.sort()
    p50 = statistics.median(latencies)
    p95 = latencies[int(len(latencies) * 0.95) - 1]
    print(f"Completed {TOTAL_REQUESTS} requests (concurrency={CONCURRENCY}) in {wall_elapsed:.2f}s")
    print(f"Throughput: {TOTAL_REQUESTS / wall_elapsed:.1f} req/s | Errors: {errors}")
    print(f"Latency -> min: {latencies[0]:.1f}ms | p50: {p50:.1f}ms | p95: {p95:.1f}ms | max: {latencies[-1]:.1f}ms")


if __name__ == "__main__":
    asyncio.run(main())
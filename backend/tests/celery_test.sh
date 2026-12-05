docker compose exec celery_worker python -c "
import time
from app.tasks import check_price

job_list = [1, 2, 5, 6, 4, 3, 1, 2, 5, 6, 4, 3]

t0 = time.perf_counter()
tasks = [check_price.delay(bid) for bid in job_list]
for t in tasks:
    t.get(timeout=120)
elapsed = time.perf_counter() - t0
print(f'1 container (2 processes): 12 live scrapes across 4 domains in {elapsed:.2f}s -> {12 / elapsed:.2f} scrapes/s')
"
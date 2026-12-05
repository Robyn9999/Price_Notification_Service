import uuid
import redis
from app.celery_app import celery_app
from app.config import settings
from app.database import SessionLocal
from app.logging_config import get_logger
from app.models import Bookmark, PriceHistory, User
from app.scraper import fetch_product_price
from app.notifier import send_price_drop_email
from app.scraper import ScrapeBlockedError, fetch_product_price, PriceNotFoundError

logger = get_logger(__name__, service="celery_worker")
cache_client = redis.Redis.from_url(settings.redis_cache_url, decode_responses=True)


@celery_app.task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def check_price(self, bookmark_id: int, request_id: str | None = None):
    req_id = request_id or f"beat-{uuid.uuid4().hex[:8]}"
    db = SessionLocal()
    try:
        bookmark = db.query(Bookmark).filter(Bookmark.id == bookmark_id).first()
        if not bookmark:
            return

        baseline = bookmark.last_price or (bookmark.target_price * 1.15)
        try:
            current_price = fetch_product_price(bookmark.url, baseline)
        except ScrapeBlockedError as exc:
            bookmark.scrape_status = "blocked"
            db.commit()
            logger.warning(
                f"Site blocked server scrape: {exc}",
                extra={"request_id": req_id, "bookmark_id": bookmark.id},
            )
            return {"status": "blocked", "reason": str(exc), "bookmark_id": bookmark_id}
        except PriceNotFoundError as exc:
            bookmark.scrape_status = "not_found"
            db.commit()
            logger.warning(
                f"Price not found on page: {exc}",
                extra={"request_id": req_id, "bookmark_id": bookmark.id},
            )
            return {"status": "not_found", "reason": str(exc), "bookmark_id": bookmark_id}

        # 1. Persist to PostgreSQL
        bookmark.last_price = current_price
        bookmark.scrape_status = "active"
        db.add(PriceHistory(bookmark_id=bookmark.id, price=current_price))
        db.commit()

        # 2. Update hot-price Redis cache (3600s TTL matching Beat schedule)
        cache_client.setex(f"price:{bookmark.id}", 3600, str(current_price))

        logger.info(
            f"Recorded price ${current_price} for {bookmark.url}",
            extra={"request_id": req_id, "bookmark_id": bookmark.id},
        )

        # 3. Chain alert evaluation
        evaluate_alert.delay(bookmark.id, current_price, req_id)
    finally:
        db.close()
        
@celery_app.task(name="app.tasks.schedule_all_bookmarks")
def schedule_all_bookmarks():
    db = SessionLocal()
    try:
        active_ids = [row.id for row in db.query(Bookmark.id).all()]
        for idx, bookmark_id in enumerate(active_ids):
            req_id = f"beat-{uuid.uuid4().hex[:8]}"
            # Stagger checks by 3s each to avoid burst traffic
            check_price.apply_async(args=[bookmark_id, req_id], countdown=idx * 3)
        logger.info(f"Scheduled {len(active_ids)} bookmarks for hourly check")
    finally:
        db.close()

@celery_app.task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def evaluate_alert(self, bookmark_id: int, current_price: float, request_id: str):
    db = SessionLocal()
    try:
        bookmark = db.query(Bookmark).filter(Bookmark.id == bookmark_id).first()
        if not bookmark or current_price > bookmark.target_price:
            return

        # Debounce duplicate alerts for the exact same price point for 1 hour
        debounce_key = f"alert_sent:{bookmark.id}:{current_price}"
        if not cache_client.set(debounce_key, "1", nx=True, ex=3600):
            logger.info(
                f"Alert suppressed (already notified at ${current_price})",
                extra={"request_id": request_id, "bookmark_id": bookmark.id},
            )
            return

        user = db.query(User).filter(User.id == bookmark.user_id).first()
        if not user:
            return

        try:
            send_price_drop_email(
                recipient=user.email,
                url=bookmark.url,
                current_price=current_price,
                target_price=bookmark.target_price,
                request_id=request_id,
                bookmark_id=bookmark.id,
                product_name=bookmark.name,
            )
        except Exception:
            cache_client.delete(debounce_key)
            raise
    finally:
        db.close()


@celery_app.task
def schedule_all_bookmarks():
    db = SessionLocal()
    try:
        active_ids = [row.id for row in db.query(Bookmark.id).all()]
        for b_id in active_ids:
            check_price.delay(b_id, f"cron-{uuid.uuid4().hex[:8]}")
    finally:
        db.close()
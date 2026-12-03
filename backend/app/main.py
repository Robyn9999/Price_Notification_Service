import uuid
import redis
from datetime import datetime, timedelta, timezone
from fastapi import Depends, FastAPI, HTTPException, Request, status, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.auth import create_access_token, get_current_user, hash_password, verify_password
from app.config import settings
from app.database import Base, engine, get_db
from app.logging_config import get_logger
from app.models import Bookmark, PriceHistory, User
from app.tasks import check_price, evaluate_alert



Base.metadata.create_all(bind=engine)

app = FastAPI(title="Online Price Tracking Notification Service")
logger = get_logger(__name__, service="fastapi")
cache_client = redis.Redis.from_url(settings.redis_cache_url, decode_responses=True)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


class AuthRequest(BaseModel):
    email: str
    password: str


class BookmarkCreate(BaseModel):
    name: str | None = None
    url: HttpUrl
    target_price: float = Field(..., gt=0)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", f"req-{uuid.uuid4().hex[:8]}")
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.post("/auth/register", status_code=201)
def register(payload: AuthRequest, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == payload.email).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")

    user = User(email=payload.email, password_hash=hash_password(payload.password))
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, user.email)
    return {"access_token": token, "token_type": "bearer", "email": user.email}


@app.post("/auth/login")
def login(payload: AuthRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    token = create_access_token(user.id, user.email)
    return {"access_token": token, "token_type": "bearer", "email": user.email}

class BookmarkTargetUpdate(BaseModel):
    target_price: float
@app.patch("/bookmarks/{bookmark_id}")
def update_target_price(
    bookmark_id: int,
    payload: BookmarkTargetUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if payload.target_price <= 0:
        raise HTTPException(status_code=400, detail="Target price must be greater than 0")

    bookmark = (
        db.query(Bookmark)
        .filter(Bookmark.id == bookmark_id, Bookmark.user_id == current_user.id)
        .first()
    )
    if not bookmark:
        raise HTTPException(status_code=404, detail="Bookmark not found")

    bookmark.target_price = round(payload.target_price, 2)
    db.commit()
    db.refresh(bookmark)

    # Invalidate cached bookmark list so GET /bookmarks returns fresh data
    cache_client.delete(f"user_bookmarks:{current_user.id}")

    # Re-evaluate alert immediately if we already have a recorded price
    if bookmark.last_price is not None:
        req_id = f"patch-{uuid.uuid4().hex[:8]}"
        evaluate_alert.delay(bookmark.id, bookmark.last_price, req_id)

    return {
        "id": bookmark.id,
        "name": bookmark.name,
        "url": bookmark.url,
        "target_price": bookmark.target_price,
        "current_price": bookmark.last_price,
        "scrape_status": getattr(bookmark, "scrape_status", "ok"),
    }

@app.post("/bookmarks", status_code=201)
def create_bookmark(
    payload: BookmarkCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    req_id = request.state.request_id
    clean_name = payload.name.strip() if payload.name and payload.name.strip() else None
    url_str = str(payload.url)

    bookmark = Bookmark(
        user_id=current_user.id,
        name=clean_name,
        url=url_str,
        target_price=round(payload.target_price, 2),
    )
    db.add(bookmark)
    db.commit()
    db.refresh(bookmark)

    logger.info(
        f"Created bookmark '{clean_name or url_str}' (target: ${payload.target_price})",
        extra={"request_id": req_id, "bookmark_id": bookmark.id},
    )

    check_price.delay(bookmark.id, req_id)

    return {
        "id": bookmark.id,
        "name": bookmark.name,
        "url": bookmark.url,
        "target_price": bookmark.target_price,
        "request_id": req_id,
    }


@app.get("/bookmarks")
def list_bookmarks(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bookmarks = db.query(Bookmark).filter(Bookmark.user_id == current_user.id).all()
    results = []
    for b in bookmarks:
        cached_price = cache_client.get(f"price:{b.id}")
        results.append({
            "id": b.id,
            "name": b.name,
            "url": b.url,
            "target_price": b.target_price,
            "current_price": float(cached_price) if cached_price else b.last_price,
            "scrape_status": b.scrape_status,
            "cache_hit": cached_price is not None,
        })
    return results


@app.delete("/bookmarks/{bookmark_id}", status_code=204)
def delete_bookmark(
    bookmark_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bookmark = (
        db.query(Bookmark)
        .filter(Bookmark.id == bookmark_id, Bookmark.user_id == current_user.id)
        .first()
    )
    if not bookmark:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bookmark not found")

    db.delete(bookmark)
    db.commit()
    cache_client.delete(f"price:{bookmark_id}")
    return None


@app.get("/bookmarks/{bookmark_id}/history")
def get_bookmark_history(
    bookmark_id: int,
    range: str = Query("30d", pattern="^(7d|30d|90d|all)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    bookmark = (
        db.query(Bookmark)
        .filter(Bookmark.id == bookmark_id, Bookmark.user_id == current_user.id)
        .first()
    )
    if not bookmark:
        raise HTTPException(status_code=404, detail="Bookmark not found")

    now = datetime.now(timezone.utc)
    cutoff_map = {
        "7d": now - timedelta(days=7),
        "30d": now - timedelta(days=30),
        "90d": now - timedelta(days=90),
        "all": None,
    }
    cutoff = cutoff_map[range]

    base_query = db.query(PriceHistory).filter(PriceHistory.bookmark_id == bookmark.id)
    if cutoff is not None:
        base_query = base_query.filter(PriceHistory.recorded_at >= cutoff)

    # Check total span of data in the selected window to pick bucket granularity
    min_ts, max_ts = (
        db.query(func.min(PriceHistory.recorded_at), func.max(PriceHistory.recorded_at))
        .filter(PriceHistory.bookmark_id == bookmark.id)
        .filter(PriceHistory.recorded_at >= cutoff if cutoff is not None else True)
        .first()
    )

    if not min_ts or not max_ts:
        return {
            "bookmark_id": bookmark.id,
            "name": bookmark.name,
            "url": bookmark.url,
            "target_price": bookmark.target_price,
            "granularity": "raw",
            "history": [],
        }

    span_days = (max_ts - min_ts).total_seconds() / 86400.0

    # 1. Under 3 days: return raw hourly points so brand-new items still plot a trend
    if span_days < 3:
        rows = base_query.order_by(PriceHistory.recorded_at.asc()).all()
        return {
            "bookmark_id": bookmark.id,
            "name": bookmark.name,
            "url": bookmark.url,
            "target_price": bookmark.target_price,
            "granularity": "hourly",
            "history": [
                {
                    "price": round(r.price, 2),
                    "recorded_at": r.recorded_at.isoformat(),
                }
                for r in rows
            ],
        }

    # 2. 3–60 days -> daily minimum; > 60 days -> weekly minimum
    bucket_unit = "week" if span_days > 60 else "day"
    bucket_col = func.date_trunc(bucket_unit, PriceHistory.recorded_at).label("bucket")

    grouped_rows = (
        db.query(
            bucket_col,
            func.min(PriceHistory.price).label("min_price"),
            func.max(PriceHistory.price).label("max_price"),
        )
        .filter(PriceHistory.bookmark_id == bookmark.id)
        .filter(PriceHistory.recorded_at >= cutoff if cutoff is not None else True)
        .group_by(bucket_col)
        .order_by(bucket_col.asc())
        .all()
    )

    return {
        "bookmark_id": bookmark.id,
        "name": bookmark.name,
        "url": bookmark.url,
        "target_price": bookmark.target_price,
        "granularity": "weekly" if bucket_unit == "week" else "daily",
        "history": [
            {
                "price": round(row.min_price, 2),
                "max_price": round(row.max_price, 2),
                "recorded_at": row.bucket.isoformat(),
            }
            for row in grouped_rows
        ],
    }
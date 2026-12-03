import random
from datetime import datetime, timedelta, timezone
from app.database import SessionLocal
from app.models import Bookmark, PriceHistory

def seed():
    db = SessionLocal()
    try:
        bookmarks = db.query(Bookmark).all()
        if not bookmarks:
            print("No bookmarks found. Create at least one bookmark in the extension first.")
            return

        now = datetime.now(timezone.utc)
        for bm in bookmarks:
            # Skip if this bookmark already has multi-day history
            existing = db.query(PriceHistory).filter(PriceHistory.bookmark_id == bm.id).count()
            if existing > 10:
                print(f"Skipping bookmark {bm.id} ({bm.name}) - already has {existing} points.")
                continue

            base_price = bm.last_price or bm.target_price * 1.15
            rows = []
            # Generate 45 days of price points (2 points per day to test daily MIN aggregation)
            for day_offset in range(45, 0, -1):
                day_ts = now - timedelta(days=day_offset)
                # Gentle downward trend with occasional flash dips near target_price
                trend = base_price * (1 + (day_offset / 180.0))
                dip = -0.12 * base_price if day_offset in (28, 14, 4) else 0
                morning_price = round(max(1.0, trend + random.uniform(-1.5, 2.0)), 2)
                evening_price = round(max(1.0, trend + dip + random.uniform(-2.0, 1.0)), 2)

                rows.append(PriceHistory(bookmark_id=bm.id, price=morning_price, recorded_at=day_ts.replace(hour=9)))
                rows.append(PriceHistory(bookmark_id=bm.id, price=evening_price, recorded_at=day_ts.replace(hour=21)))

            db.bulk_save_objects(rows)
            print(f"Seeded {len(rows)} points for bookmark {bm.id}: {bm.name or bm.url}")

        db.commit()
    finally:
        db.close()

if __name__ == "__main__":
    seed()
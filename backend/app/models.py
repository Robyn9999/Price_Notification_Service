from datetime import datetime, timezone
from sqlalchemy.orm import relationship
from app.database import Base
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, func

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    bookmarks = relationship("Bookmark", back_populates="owner")


class Bookmark(Base):
    __tablename__ = "bookmarks"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String, nullable=True)
    url = Column(String, nullable=False)
    target_price = Column(Float, nullable=False)
    last_price = Column(Float, nullable=True)
    scrape_status = Column(String(32), nullable=False, default="pending")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    owner = relationship("User", back_populates="bookmarks")
    history = relationship("PriceHistory", back_populates="bookmark", cascade="all, delete-orphan")


class PriceHistory(Base):
    __tablename__ = "price_history"

    id = Column(Integer, primary_key=True, index=True)
    bookmark_id = Column(Integer, ForeignKey("bookmarks.id"), nullable=False)
    price = Column(Float, nullable=False)
    recorded_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    bookmark = relationship("Bookmark", back_populates="history")
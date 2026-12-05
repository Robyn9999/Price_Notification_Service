
# Price Notification Service

A price-tracking Chrome extension backed by a FastAPI, PostgreSQL, Redis, and Celery stack.

## 1. Environment Variables

Create a `.env` file in the root directory before starting the containers:

```env
# PostgreSQL
POSTGRES_USER=tracker_user
POSTGRES_PASSWORD=your_db_password
POSTGRES_DB=price_tracker
DATABASE_URL=postgresql://tracker_user:your_db_password@db:5432/price_tracker

# Redis
CELERY_BROKER_URL=redis://redis:6379/0
CELERY_RESULT_BACKEND=redis://redis:6379/0
REDIS_CACHE_URL=redis://redis:6379/1

# Auth
SECRET_KEY=your_secret_key

# SMTP Email Alerts
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your_email@example.com
SMTP_PASSWORD=your_smtp_app_password
SMTP_FROM=your_email@example.com
(Note: If you modify .env after starting the containers, run docker compose up -d --force-recreate so the updated variables are loaded.)
```
2. Running the Backend
Start all services:
```
docker compose up -d --build
```
Check that all containers are running:


```
docker compose ps
```
API Docs: http://localhost:8000/docs

Flower Monitor: http://localhost:5555

3. Loading the Chrome Extension
Open Chrome and go to chrome://extensions.

Enable Developer mode (top right).

Click Load unpacked and select the extension/ folder from this repository.

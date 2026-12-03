import smtplib
from email.message import EmailMessage
from app.config import settings
from app.logging_config import get_logger

logger = get_logger(__name__, service="notifier")


def send_price_drop_email(
    recipient: str,
    url: str,
    current_price: float,
    target_price: float,
    request_id: str,
    bookmark_id: int,
    product_name: str | None = None,
) -> bool:
    display_name = product_name or url
    # ... existing dry-run and credential checks ...

    msg = EmailMessage()
    msg["Subject"] = f"Price Drop Alert ({display_name}): ${current_price:.2f}"
    msg["From"] = f"Price Drop Tracker <{settings.smtp_user}>"
    msg["To"] = recipient

    msg.set_content(
        f"Good news!\n\n"
        f"{display_name} dropped to ${current_price:.2f}, meeting your target of ${target_price:.2f}.\n\n"
        f"Product link: {url}\n"
        f"Trace ID: {request_id}\n"
    )
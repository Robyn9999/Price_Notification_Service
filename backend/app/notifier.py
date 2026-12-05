import smtplib
from email.message import EmailMessage
from app.config import settings
from app.logging_config import get_logger

logger = get_logger(__name__, service="notifier")


import smtplib
from email.message import EmailMessage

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

    if not settings.email_enabled or not settings.smtp_user or not settings.smtp_password:
        logger.info(
            f"[DRY-RUN] Email disabled or credentials missing; skipping alert to {recipient} for {display_name} (${current_price:.2f})",
            extra={"request_id": request_id, "bookmark_id": bookmark_id},
        )
        return False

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

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)

    logger.info(
        f"Sent price drop email to {recipient} for {display_name} (${current_price:.2f})",
        extra={"request_id": request_id, "bookmark_id": bookmark_id},
    )
    return True
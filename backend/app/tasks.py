"""Work that happens in the background, in the Celery worker."""
import logging
import smtplib
import uuid
from email.message import EmailMessage

from celery import Celery
from celery.schedules import crontab

from .config import settings

log = logging.getLogger("app")
worker = Celery("digital_lending", broker=settings.redis_url)
worker.conf.update(
    task_ignore_result=True, timezone="Asia/Kolkata", broker_connection_retry_on_startup=True,
    task_acks_late=True, worker_prefetch_multiplier=1, broker_transport_options={"max_retries": 2},
    beat_schedule={
        "nightly": {"task": "nightly", "schedule": crontab(hour=0, minute=30)},
        "retry-scores": {"task": "retry_scores", "schedule": 10.0},
    })


def send(task, *args) -> None:
    """Queues a task after the data is saved. A queue problem is logged and never undoes what was saved."""
    try:
        task.delay(*args)
    except Exception:
        log.exception("Could not queue %s", task.name)


@worker.task(name="email", bind=True, max_retries=5, default_retry_delay=20)
def email(self, to: str, subject: str, body: str):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = settings.mail_from, to, subject
    m.set_content(body)
    try:
        with smtplib.SMTP(settings.mail_host, settings.mail_port, timeout=10) as smtp:
            smtp.send_message(m)
    except (OSError, smtplib.SMTPException) as e:
        raise self.retry(exc=e) from e


@worker.task(name="score")
def score(application_id: str):
    from .applications import fetch_score
    fetch_score(uuid.UUID(application_id))


@worker.task(name="retry_scores")
def retry_scores():
    from .applications import waiting_for_score
    for application_id in waiting_for_score():
        score(str(application_id))


@worker.task(name="nightly")
def nightly():
    from .loans import run_nightly
    log.info("Nightly run: %s", run_nightly())


@worker.task(name="load_customers")
def load_customers(batch_id: str):
    from .imports import load
    load(uuid.UUID(batch_id))

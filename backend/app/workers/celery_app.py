from celery import Celery
from app.core.config import get_settings
from app.core.logging import configure_logging

configure_logging(get_settings().log_level)

celery_app = Celery('erp', broker=get_settings().redis_url.get_secret_value())
celery_app.conf.update(task_serializer='json', accept_content=['json'], result_serializer='json',
                       task_ignore_result=True, timezone='UTC', enable_utc=True,
                       broker_connection_retry_on_startup=True,
                       worker_hijack_root_logger=False)


@celery_app.task(name='erp.ping')
def ping():
    """Diagnostic only. Business jobs await real modules and an outbox."""
    return 'pong'


@celery_app.task(name='erp.inventory.scan_alerts')
def scan_inventory_alerts():
    from sqlalchemy import select
    from app.db.model_registry import Business
    from app.db.session import SessionLocal
    from app.modules.inventory.alerts import scan_business

    with SessionLocal() as db:
        business_ids = list(db.scalars(select(Business.id).where(Business.active)))
    for business_id in business_ids:
        with SessionLocal.begin() as db:
            scan_business(db, business_id)


@celery_app.task(name='erp.accounting.payment_reminders')
def payment_reminders():
    from sqlalchemy import select
    from app.db.model_registry import Business
    from app.db.session import SessionLocal
    from app.infrastructure.email import send_reminder
    from app.modules.accounting.reminders import deliver_pending, queue_due
    from app.modules.inventory.service import InventoryService

    settings = get_settings()
    if not (settings.payment_reminders_enabled and settings.reminder_transport_ready):
        return
    with SessionLocal() as db:
        businesses = list(db.scalars(select(Business.id).where(Business.active)))
    for business_id in businesses:
        with SessionLocal.begin() as db:
            queue_due(InventoryService(db, business_id))
    deliver_pending(SessionLocal, send_reminder, settings)


@celery_app.task(name='erp.manufacturing.generate_schedules')
def generate_production_schedules():
    from sqlalchemy import select
    from app.db.model_registry import Business
    from app.db.session import SessionLocal
    from app.modules.inventory.service import InventoryService
    from app.modules.manufacturing.models import ProductionSchedule
    from app.modules.master_data.repository import lock_business
    from app.modules.production_planning.service import generate, scheduled_actor
    from app.shared.errors import BusinessError
    import logging

    with SessionLocal() as db:
        schedules = db.execute(select(ProductionSchedule.business_id, ProductionSchedule.id).join(
            Business, Business.id == ProductionSchedule.business_id,
        ).where(Business.active.is_(True), ProductionSchedule.enabled.is_(True))).all()
    for business_id, record_id in schedules:
        try:
            with SessionLocal.begin() as db:
                lock_business(db, business_id)
                schedule = db.get(ProductionSchedule, record_id)
                actor = scheduled_actor(db, schedule)
                if actor:
                    generate(InventoryService(db, business_id, actor), schedule)
        except BusinessError as error:
            logging.getLogger(__name__).warning("Production schedule %s was skipped (%s)", record_id, error.code)


celery_app.conf.beat_schedule = {
    'accounting-reminders': {'task': 'erp.accounting.payment_reminders', 'schedule': 900.0},
    'production-schedules': {'task': 'erp.manufacturing.generate_schedules', 'schedule': 900.0},
    'inventory-alerts': {'task': 'erp.inventory.scan_alerts', 'schedule': 300.0},
}

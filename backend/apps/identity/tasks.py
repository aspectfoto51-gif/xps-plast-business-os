from celery import shared_task

from .models import User


@shared_task
def send_password_reset(user_id: str):
    from .services import deliver_password_reset

    user = User.objects.filter(pk=user_id, is_active=True).first()
    if user is not None:
        deliver_password_reset(user)

from celery import shared_task

from apps.identity.models import Organization

from .engine import run_rules


@shared_task
def run_all_rules() -> int:
    n = 0
    for org in Organization.objects.all():
        run_rules(org)
        n += 1
    return n

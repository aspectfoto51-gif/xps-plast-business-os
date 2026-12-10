"""Idempotency-Key для командных endpoints: повтор возвращает сохранённый ответ, другое тело — 409."""

import hashlib
import json
from functools import wraps

from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.response import Response

from .exceptions import BusinessRuleError
from .models import IdempotencyRecord


def idempotent(operation: str):
    def deco(fn):
        @wraps(fn)
        def wrapper(self, request, *args, **kwargs):
            key = request.headers.get("Idempotency-Key")
            if not key:
                return fn(self, request, *args, **kwargs)
            body = json.dumps({"args": kwargs, "data": request.data}, sort_keys=True, cls=DjangoJSONEncoder)
            digest = hashlib.sha256(body.encode()).hexdigest()
            org = request.user.organization
            existing = IdempotencyRecord.objects.filter(organization=org, operation=operation, key=key).first()
            if existing:
                if existing.request_hash != digest:
                    raise BusinessRuleError(
                        "Ключ идемпотентности уже использован с другими данными.", code="idempotency_conflict"
                    )
                return Response(existing.response_body, status=existing.response_status)
            with transaction.atomic():
                response = fn(self, request, *args, **kwargs)
                if response.status_code < 400:
                    try:
                        with transaction.atomic():
                            IdempotencyRecord.objects.create(
                                organization=org,
                                operation=operation,
                                key=key,
                                request_hash=digest,
                                response_status=response.status_code,
                                response_body=json.loads(json.dumps(response.data, cls=DjangoJSONEncoder)),
                            )
                    except IntegrityError:
                        return Response({"code": "duplicate"}, status=status.HTTP_409_CONFLICT)
            return response

        return wrapper

    return deco

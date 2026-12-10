from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, viewsets
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle

from apps.core.exceptions import BusinessRuleError

from .models import Department, User
from .serializers import DepartmentSerializer, LoginSerializer, MeSerializer, UserBriefSerializer


class LoginThrottle(SimpleRateThrottle):
    """Ограничение частоты входа по IP."""

    scope = "login"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


@extend_schema(request=None, responses={200: dict})
@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def csrf(request):
    """Выдаёт CSRF-cookie для SPA."""
    return Response({"csrfToken": get_token(request)})


@extend_schema(request=LoginSerializer, responses={200: MeSerializer})
@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([LoginThrottle])
def login_view(request):
    s = LoginSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    user = authenticate(request, **s.validated_data)
    if user is None or user.deactivated_at is not None:
        raise BusinessRuleError("Неверный логин или пароль.", code="invalid_credentials")
    login(request, user)
    return Response(MeSerializer(user).data)


@extend_schema(request=None, responses={204: None})
@api_view(["POST"])
def logout_view(request):
    logout(request)
    return Response(status=204)


@extend_schema(responses={200: MeSerializer})
@api_view(["GET"])
def me(request):
    return Response(MeSerializer(request.user).data)


class UserViewSet(viewsets.ReadOnlyModelViewSet):
    """Справочник сотрудников организации (для выбора исполнителя)."""

    serializer_class = UserBriefSerializer
    search_fields = ["username", "first_name", "last_name"]

    def get_queryset(self):
        return User.objects.filter(organization=self.request.user.organization, is_active=True).order_by(
            "last_name", "first_name"
        )


class DepartmentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = DepartmentSerializer
    pagination_class = None

    def get_queryset(self):
        return Department.objects.filter(organization=self.request.user.organization).order_by("name")

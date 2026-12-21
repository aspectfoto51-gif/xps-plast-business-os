from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.tokens import default_token_generator
from django.middleware.csrf import get_token
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers, viewsets
from rest_framework.decorators import action, api_view, permission_classes, throttle_classes
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle

from apps.core.exceptions import BusinessRuleError
from apps.core.permissions import require

from . import mfa, services
from .models import Department, Organization, Role, User
from .serializers import (
    AcceptInvitationSerializer,
    DepartmentSerializer,
    InvitationSerializer,
    LoginSerializer,
    MeSerializer,
    PasswordResetRequestSerializer,
    RecoveryEmailSerializer,
    StaffSerializer,
    UserBriefSerializer,
)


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
    if user.mfa_enabled:
        return Response({"mfa_required": True, "mfa_token": mfa.make_login_token(user)})
    login(request, user)
    return Response(MeSerializer(user).data)


@extend_schema(request=None, responses={200: MeSerializer})
@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([LoginThrottle])
def mfa_verify(request):
    """Второй шаг входа: код из приложения-аутентификатора."""
    uid = mfa.read_login_token(request.data.get("mfa_token", ""))
    user = User.objects.filter(pk=uid, is_active=True).first() if uid else None
    if user is None:
        raise BusinessRuleError("Сеанс входа истёк. Введите логин и пароль заново.", code="mfa_token_invalid")
    if not mfa.verify(user, request.data.get("code", "")):
        raise BusinessRuleError("Неверный код.", code="mfa_invalid", field_errors={"code": ["Неверный код."]})
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return Response(MeSerializer(user).data)


@extend_schema(request=None, responses={200: dict})
@api_view(["POST"])
def mfa_setup(request):
    """Выдаёт новый секрет и QR-код. Включается только после подтверждения кодом."""
    user = request.user
    if user.mfa_enabled:
        raise BusinessRuleError("Двухфакторный вход уже включён.")
    user.totp_secret = mfa.new_secret()
    user.save(update_fields=["totp_secret"])
    uri, svg = mfa.provisioning(user)
    return Response({"secret": user.totp_secret, "otpauth_uri": uri, "qr_svg": svg})


@extend_schema(request=None, responses={200: MeSerializer})
@api_view(["POST"])
def mfa_enable(request):
    user = request.user
    if not mfa.verify(user, request.data.get("code", "")):
        raise BusinessRuleError("Неверный код.", code="mfa_invalid", field_errors={"code": ["Неверный код."]})
    user.mfa_enabled = True
    user.save(update_fields=["mfa_enabled"])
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


@extend_schema(request=None, responses={200: dict})
@api_view(["GET", "POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([LoginThrottle])
def invitation(request, token):
    """GET — данные приглашения, POST — принять: задать логин и пароль."""
    if request.method == "GET":
        inv = services.get_active_invitation(token)
        return Response(
            {
                "first_name": inv.first_name,
                "last_name": inv.last_name,
                "organization": inv.organization.name,
                "expires_at": inv.expires_at,
            }
        )
    s = AcceptInvitationSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    user = services.accept_invitation(token, s.validated_data["username"], s.validated_data["password"])
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return Response(MeSerializer(user).data, status=201)


class PasswordResetThrottle(LoginThrottle):
    """Отдельный лимит на «Забыл пароль», чтобы не заваливать почту и Telegram."""

    scope = "password_reset"


@extend_schema(request=PasswordResetRequestSerializer, responses={200: dict})
@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([PasswordResetThrottle])
def password_reset_request(request):
    """«Забыл пароль»: отправляет одноразовую ссылку на почту и/или в Telegram сотрудника.
    Ответ всегда одинаковый — по нему нельзя узнать, существует ли логин."""
    s = PasswordResetRequestSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    services.request_password_reset(s.validated_data["login"])
    return Response({"ok": True})


@extend_schema(request=None, responses={200: dict})
@api_view(["GET", "PUT"])
def recovery_settings(request):
    """Куда придёт ссылка для смены пароля. Сменить почту можно только с текущим паролем."""
    user = request.user
    if request.method == "PUT":
        s = RecoveryEmailSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if not user.check_password(s.validated_data["password"]):
            raise BusinessRuleError("Неверный текущий пароль.", field_errors={"password": ["Неверный текущий пароль."]})
        email = s.validated_data["email"].strip()
        if email and User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists():
            raise BusinessRuleError(
                "Эта почта уже указана у другого сотрудника.", field_errors={"email": ["Почта уже занята."]}
            )
        user.email = email
        user.save(update_fields=["email"])
    return Response(
        {
            "email": user.email,
            "telegram_linked": bool(user.telegram_chat_id),
            "channels": services.recovery_channels(user),
        }
    )


@extend_schema(request=None, responses={200: dict})
@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([LoginThrottle])
def password_reset_confirm(request, uidb64, token):
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError

    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)), is_active=True)
    except (User.DoesNotExist, ValueError, TypeError) as e:
        raise BusinessRuleError("Ссылка недействительна.", code="reset_invalid") from e
    if not default_token_generator.check_token(user, token):
        raise BusinessRuleError("Ссылка недействительна или уже использована.", code="reset_invalid")
    password = request.data.get("password", "")
    try:
        validate_password(password, user)
    except ValidationError as e:
        raise BusinessRuleError("Пароль слишком простой.", field_errors={"password": e.messages}) from e
    user.set_password(password)
    user.save(update_fields=["password"])
    services.revoke_sessions(user)
    return Response({"ok": True})


class UserViewSet(viewsets.ReadOnlyModelViewSet):
    """Справочник сотрудников организации (для выбора исполнителя)."""

    serializer_class = UserBriefSerializer
    search_fields = ["username", "first_name", "last_name"]

    def get_queryset(self):
        return User.objects.filter(organization=self.request.user.organization, is_active=True).order_by(
            "last_name", "first_name"
        )


class DeactivateSerializer(serializers.Serializer):
    reassign_to = serializers.UUIDField(required=False, allow_null=True)


class StaffViewSet(viewsets.ReadOnlyModelViewSet):
    """Управление сотрудниками: приглашение, сброс пароля, деактивация с передачей дел."""

    serializer_class = StaffSerializer
    permission_classes = [require("admin.users")]
    search_fields = ["username", "first_name", "last_name", "email"]
    filterset_fields = ["is_active", "department"]

    def get_queryset(self):
        return (
            User.objects.filter(organization=self.request.user.organization)
            .select_related("department")
            .prefetch_related("roles")
            .order_by("-is_active", "last_name", "first_name")
        )

    @extend_schema(request=InvitationSerializer, responses={201: dict})
    @action(detail=False, methods=["post"])
    def invite(self, request):
        s = InvitationSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        org = request.user.organization
        roles = list(Role.objects.filter(organization=org, code__in=d.pop("roles")))
        dept = Department.objects.filter(organization=org, pk=d.pop("department", None)).first()
        inv, link = services.create_invitation(request.user, department=dept, roles=roles, **d)
        return Response(
            {"id": inv.pk, "link": link, "expires_at": inv.expires_at, "emailed": bool(inv.email)}, status=201
        )

    @action(detail=False, methods=["get"])
    def roles(self, request):
        return Response(
            [
                {"code": r.code, "name": r.name}
                for r in Role.objects.filter(organization=request.user.organization).order_by("name")
            ]
        )

    @action(detail=True, methods=["get"], url_path="active-work")
    def active_work(self, request, pk=None):
        return Response(services.active_work(self.get_object()))

    @extend_schema(request=DeactivateSerializer, responses={200: StaffSerializer})
    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        user = self.get_object()
        s = DeactivateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        target = None
        if s.validated_data.get("reassign_to"):
            target = User.objects.filter(pk=s.validated_data["reassign_to"]).first()
        services.deactivate(user, request.user, target, request)
        return Response(StaffSerializer(user).data)

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        user = self.get_object()
        user.is_active, user.deactivated_at = True, None
        user.save(update_fields=["is_active", "deactivated_at"])
        return Response(StaffSerializer(user).data)

    @action(detail=True, methods=["post"], url_path="reset-password-link")
    def reset_password_link(self, request, pk=None):
        return Response({"link": services.password_reset_link(self.get_object())})

    @action(detail=True, methods=["post"], url_path="reset-mfa")
    def reset_mfa(self, request, pk=None):
        user = self.get_object()
        user.mfa_enabled, user.totp_secret = False, ""
        user.save(update_fields=["mfa_enabled", "totp_secret"])
        return Response(StaffSerializer(user).data)


class DepartmentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = DepartmentSerializer
    pagination_class = None

    def get_queryset(self):
        return Department.objects.filter(organization=self.request.user.organization).order_by("name")


@api_view(["GET", "PUT"])
def org_settings(request):
    """Правила организации: денежный буфер, порог перегрузки, блок старта без сырья и т. п."""
    from apps.audit.services import record

    org = request.user.organization
    if request.method == "PUT":
        if not request.user.has_code("admin.settings"):
            raise BusinessRuleError("Недостаточно прав.", code="forbidden")
        before = dict(org.settings or {})
        clean = {}
        for k, default in Organization.DEFAULT_RULES.items():
            if k not in request.data:
                continue
            v = request.data[k]
            try:
                clean[k] = bool(v) if isinstance(default, bool) else max(0, int(v))
            except (TypeError, ValueError) as e:
                raise BusinessRuleError("Неверное значение.", field_errors={k: ["Число."]}) from e
        org.settings = {**before, **clean}
        org.save(update_fields=["settings"])
        org.organization_id = org.pk  # журнал аудита ожидает поле организации у сущности
        record(request, org, "settings", before=before, after=org.settings)
    return Response({k: org.rule(k) for k in Organization.DEFAULT_RULES})

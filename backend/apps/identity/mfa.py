"""TOTP (Google Authenticator, Яндекс Ключ и др.) и подписанный токен второго шага входа."""

import io

import pyotp
import qrcode
import qrcode.image.svg
from django.conf import settings
from django.core import signing

SALT = "mfa-login"


def needs_mfa_setup(user) -> bool:
    return bool(settings.MFA_REQUIRED_FOR_OWNERS and user.is_authenticated and user.is_owner and not user.mfa_enabled)


def new_secret() -> str:
    return pyotp.random_base32()


def provisioning(user) -> tuple[str, str]:
    uri = pyotp.TOTP(user.totp_secret).provisioning_uri(name=user.username, issuer_name="XPS-PLAST")
    img = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage, box_size=8)
    buf = io.BytesIO()
    img.save(buf)
    return uri, buf.getvalue().decode()


def verify(user, code: str) -> bool:
    code = (code or "").replace(" ", "")
    return bool(user.totp_secret) and pyotp.TOTP(user.totp_secret).verify(code, valid_window=1)


def make_login_token(user) -> str:
    return signing.dumps({"uid": str(user.pk)}, salt=SALT)


def read_login_token(token: str) -> str | None:
    try:
        return signing.loads(token, salt=SALT, max_age=300)["uid"]
    except signing.BadSignature:
        return None

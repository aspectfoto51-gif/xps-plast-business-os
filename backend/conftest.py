import pytest
from rest_framework.test import APIClient

from apps.identity.models import Organization, Role, User
from apps.identity.permissions_registry import DEFAULT_ROLES


@pytest.fixture
def org(db):
    org = Organization.objects.create(name="Тест")
    for code, spec in DEFAULT_ROLES.items():
        Role.objects.create(organization=org, code=code, name=spec["name"], permissions=spec["permissions"])
    return org


@pytest.fixture
def make_user(org):
    def _make(username, role="owner", organization=None):
        o = organization or org
        u = User.objects.create_user(username=username, password="x" * 12, organization=o)
        u.roles.set(Role.objects.filter(organization=o, code=role))
        return u

    return _make


@pytest.fixture
def client_for():
    def _client(user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    return _client

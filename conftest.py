import pytest

from accounts.tests.factories import UserFactory


@pytest.fixture(autouse=True)
def fast_password_hasher(settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def manager(db):
    return UserFactory(manager=True)


@pytest.fixture
def warehouse_user(db):
    return UserFactory()


@pytest.fixture
def crew_leader(db):
    return UserFactory(crew_leader=True)

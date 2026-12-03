"""Test-only factories. The demo data for `seed` is built separately in core."""

import factory

from accounts.models import User

TEST_PASSWORD = "test-pass-123"


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    username = factory.Sequence(lambda n: f"user{n}")
    first_name = factory.Faker("first_name")
    last_name = factory.Faker("last_name")
    role = User.Role.WAREHOUSE
    password = factory.PostGenerationMethodCall("set_password", TEST_PASSWORD)

    @factory.post_generation
    def _save(obj, create, extracted, **kwargs):
        if create:
            obj.save()

    class Params:
        manager = factory.Trait(role=User.Role.MANAGER)
        crew_leader = factory.Trait(role=User.Role.CREW_LEADER)

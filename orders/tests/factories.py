"""Test-only factories. The demo data for `seed` is built separately in core."""

import factory

from accounts.tests.factories import UserFactory
from orders.models import Job


class JobFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Job

    name = factory.Sequence(lambda n: f"Job {n}")
    customer = factory.Faker("name")
    created_by = factory.SubFactory(UserFactory)

    class Params:
        closed = factory.Trait(status=Job.Status.CLOSED)

"""Build the RoofStock demo world.

uv run python manage.py seed            # empty database only
uv run python manage.py seed --reset    # replace existing data (superusers are kept)
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core import seed


class Command(BaseCommand):
    help = "Create demo accounts and a realistic roofing catalog."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete existing data (superusers are kept) and seed from scratch.",
        )

    def handle(self, *args, reset, **options):
        if clashes := seed.superuser_name_clashes():
            raise CommandError(
                f"Superuser(s) {', '.join(clashes)} use a demo account name; "
                "rename them first. Nothing was changed."
            )
        if not reset and seed.has_existing_data():
            raise CommandError(
                "The database already has data; nothing was changed. "
                "Re-run with --reset to replace it with fresh demo data."
            )

        # One transaction: a failed build never leaves a half-reset database.
        with transaction.atomic():
            if reset:
                seed.reset()
            seed.build()

        self.stdout.write(self.style.SUCCESS("Seeded the demo data."))
        self.stdout.write(
            f"Log in as {' or '.join(repr(u) for u in seed.DEMO_USERNAMES)} "
            f"with password: {seed.DEMO_PASSWORD}"
        )

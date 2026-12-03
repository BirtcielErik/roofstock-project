"""Build the site CSS with Tailwind's standalone CLI (via pytailwindcss) — no Node needed.

uv run python manage.py tailwind build   # one-off minified build
uv run python manage.py tailwind watch   # rebuild on template changes
"""

from django.conf import settings
from django.core.management.base import BaseCommand
from pytailwindcss import run

TAILWIND_VERSION = "v4.3.5"
INPUT = settings.BASE_DIR / "tailwind" / "input.css"
OUTPUT = settings.BASE_DIR / "core" / "static" / "css" / "app.css"


class Command(BaseCommand):
    help = "Build core/static/css/app.css with Tailwind + daisyUI."

    def add_arguments(self, parser):
        parser.add_argument("mode", choices=["build", "watch"], nargs="?", default="build")

    def handle(self, *args, mode, **options):
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        cli_args = ["-i", str(INPUT), "-o", str(OUTPUT)]
        cli_args.append("--watch" if mode == "watch" else "--minify")

        result = run(
            cli_args,
            cwd=settings.BASE_DIR,
            live_output=True,
            auto_install=True,
            version=TAILWIND_VERSION,
        )
        if result.returncode != 0:
            raise SystemExit(result.returncode)
        self.stdout.write(self.style.SUCCESS(f"Built {OUTPUT.relative_to(settings.BASE_DIR)}"))

# RoofStock

Internal, login-only roofing material inventory app (Django). See `prd/roofstock.md` for requirements.

## Setup

Requires [uv](https://docs.astral.sh/uv/). No Node is needed.

```sh
uv sync                                      # install Python dependencies
uv run python manage.py tailwind build       # build core/static/css/app.css (downloads the Tailwind CLI once)
uv run python manage.py migrate
uv run python manage.py createsuperuser      # then set Role = Manager in /admin/ if needed
uv run python manage.py runserver
```

## Development

```sh
uv run python manage.py tailwind watch       # rebuild CSS while editing templates
uv run ruff check . && uv run ruff format --check .
uv run pytest
```

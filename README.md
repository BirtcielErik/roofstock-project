# RoofStock

Internal, login-only roofing material inventory app (Django). See `prd/roofstock.md` for requirements.

## Setup

Requires [uv](https://docs.astral.sh/uv/). No Node is needed.

```sh
uv sync                                      # install Python dependencies
uv run python manage.py tailwind build       # build core/static/css/app.css (downloads the Tailwind CLI once)
uv run python manage.py migrate
uv run python manage.py seed                 # demo data; prints the login for `manager` and `user`
uv run python manage.py runserver
```

`seed` refuses to touch a database that already has data. Use `seed --reset` to wipe it and
start over; superusers are always kept. For your own login, `createsuperuser` and set
Role = Manager in `/admin/`.

## Development

```sh
uv run python manage.py tailwind watch       # rebuild CSS while editing templates
uv run ruff check . && uv run ruff format --check .
uv run pytest
```

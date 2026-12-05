# RoofStock

Internal, login-only roofing material inventory app (Django). See `prd/roofstock.md` for requirements.

## Setup

Requires [uv](https://docs.astral.sh/uv/). No Node is needed.

```sh
uv sync                                      # install Python dependencies
uv run python manage.py tailwind build       # build core/static/css/app.css (downloads the Tailwind CLI once)
uv run python manage.py migrate              # apply database migrations
uv run python manage.py seed --reset         # demo data; --reset flag restores the database to original conditions; prints the login for `manager` and `user`
uv run python manage.py runserver            # run the dev server
uv run pytest                                # run the test suite
uv run ruff check .                          # lint
uv run ruff format .                         # format
```

`seed` refuses to touch a database that already has data. Use `seed --reset` to wipe it and
start over; superusers are always kept. For your own login, `createsuperuser` and set
Role = Manager in `/admin/`.

Open http://127.0.0.1:8000/ and log in.

## Demo logins

Created by `seed`. Both use the password `roofstock-demo`.

| Username  | Role      | Access                                                                                     |
| --------- | --------- | ------------------------------------------------------------------------------------------ |
| `manager` | Manager   | Everything: prices, products, supplier receipts, analytics, close/reopen jobs, `/admin/`   |
| `user`    | Warehouse | Inventory, jobs, and material orders; prices hidden; receipts, products, analytics are 403 |

## Project structure

| App         | Purpose                                                                             |
| ----------- | ----------------------------------------------------------------------------------- |
| `accounts`  | Custom user model with a `role` (Manager, Warehouse, Crew leader); permissions       |
| `inventory` | Products, colors (variants), stock levels, supplier receipts                        |
| `orders`    | Jobs and material orders (sends to and returns from jobs)                           |
| `analytics` | Manager dashboard: usage, weekly trends, job costs, reorder list                    |
| `api`       | REST API (`/api/v1/`)                                                               |
| `core`      | Shared templates, static files (HTMX, Chart.js, JS), `seed` and `tailwind` commands |

`config/` holds settings and root URLs. Requirements are in `prd/roofstock.md`, the phased
plan in `plans/roofstock.md`, and UI prototypes in `prototypes/`.

## REST API

Interactive docs: log in to the site, then open `/api/docs/` (schema at `/api/schema/`).
The API accepts the site session or a token; anonymous requests get 401.

```sh
curl -X POST http://127.0.0.1:8000/api/v1/auth/token/ -d "username=manager&password=roofstock-demo"
curl "http://127.0.0.1:8000/api/v1/variants/?low=true" -H "Authorization: Token <key>"
```

| Endpoint    | Notes                                                                                   |
| ----------- | --------------------------------------------------------------------------------------- |
| `me/`       | The logged-in user and role                                                             |
| `variants/` | Read-only stock per color; `?low=true`, `?include_archived=true`, `?search=`            |
| `jobs/`     | List/create/update; `?status=`; `POST jobs/<id>/close/` and `reopen/` are manager-only  |
| `orders/`   | List/create/update material orders; `?job=<id>`                                         |
| `receipts/` | Manager-only; list/create/update supplier receipts                                      |

There is no DELETE: orders and receipts are edited, never deleted. Writes return any
stock `warnings`, and price fields are left out for non-managers.
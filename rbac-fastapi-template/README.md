# Full Stack FastAPI Template

[![Test Docker Compose](../../actions/workflows/test-docker-compose.yml/badge.svg)](../../actions/workflows/test-docker-compose.yml)
[![Test Backend](../../actions/workflows/test-backend.yml/badge.svg)](../../actions/workflows/test-backend.yml)

## Technology Stack and Features

- ⚡ [**FastAPI**](https://fastapi.tiangolo.com) for the Python backend API.
  - 🧰 [SQLModel](https://sqlmodel.tiangolo.com) for the Python SQL database interactions (ORM).
  - 🔍 [Pydantic](https://docs.pydantic.dev), used by FastAPI, for the data validation and settings management.
  - 💾 [PostgreSQL](https://www.postgresql.org) as the SQL database.
- 🚀 [React](https://react.dev) for the frontend.
  - 🧩 Built into the backend application and served by FastAPI on the same domain as the API.
  - 💃 Using TypeScript, hooks, [Vite](https://vitejs.dev), and other parts of a modern frontend stack.
  - 🎨 [Tailwind CSS](https://tailwindcss.com) and [shadcn/ui](https://ui.shadcn.com) for the frontend components.
  - 🤖 An automatically generated frontend client.
  - 🧪 [Playwright](https://playwright.dev) for end-to-end testing.
  - 🦇 Dark mode support.
- ☁️ [FastAPI Cloud](https://fastapicloud.com) for deployment.
- 🐋 [Docker Compose](https://www.docker.com) for local services and self-hosted deployment.
  - 📞 [Traefik](https://traefik.io) as a reverse proxy with automatic HTTPS.
- 🔒 Secure password hashing by default.
- 🔑 JWT (JSON Web Token) authentication.
- 📫 Email-based password recovery.
- ✉️ [React Email](https://react.email) for email templates.
- 📬 [Mailpit](https://mailpit.axllent.org) for local email testing during development.
- ✅ Tests with [Pytest](https://pytest.org).
- 🏭 CI (continuous integration) and CD (continuous deployment) based on GitHub Actions.

### Dashboard Login

![Dashboard login screenshot](img/login.png)

### Dashboard - Admin

![Admin dashboard screenshot](img/dashboard.png)

### Dashboard - Items

![Items dashboard screenshot](img/dashboard-items.png)

### Dashboard - Dark Mode

![Dark mode dashboard screenshot](img/dashboard-dark.png)

### React Email Templates

![Email templates screenshot](img/react-email.png)

### Mailpit - Local Email Testing

![Mailpit screenshot](img/mailpit.png)

### Interactive API Documentation

![API docs](img/docs.png)

## How to Use It

Click the **Use this template** button at the top of this page to create a new repository.

## Backend Development

Backend docs: [backend/README.md](./backend/README.md).

## Frontend Development

Frontend docs: [frontend/README.md](./frontend/README.md).

## Roles

Every user has one role: **admin** (manage users and their roles), **manager** (read-only users list and metrics) or **member** (own profile and own items). The whole role → permission map is in [`backend/app/core/permissions.py`](./backend/app/core/permissions.py).

Try all three roles (development only):

```bash
docker compose watch                                   # start the stack
docker compose exec backend python -m app.seed_demo    # idempotent demo users
```

Without Docker: `cd backend && uv run python -m app.seed_demo`.

Re-running leaves existing demo users untouched; add `--reset` to restore their demo password, name, role and active flag.

| Demo login | Role |
|---|---|
| `admin@example.com` | admin |
| `manager@example.com` | manager |
| `member@example.com` | member |

All three use the `FIRST_SUPERUSER_PASSWORD` from `.env` (or `DEMO_PASSWORD` if set when seeding).

### Changes for existing API clients

- `is_superuser` is no longer accepted when creating or updating users (the request is rejected with **422** rather than silently ignored); send `role` instead. It is still returned in responses, kept in sync with `role == "admin"` by the app and a DB trigger, so older app versions running during a deploy (or after a rollback) keep working.
- Authentication failures are uniformly **401** (invalid token, deleted user, inactive user). **403** now only means "authenticated but not allowed", and the frontend only logs out on 401.

Tests:

```bash
docker compose up -d --wait db mailpit
cd backend && uv run bash scripts/prestart.sh && uv run bash scripts/tests-start.sh   # backend
cd frontend && bun run test                                                           # e2e (needs the stack + seed)
```

## Deployment

FastAPI Cloud deployment: [deployment.md](./deployment.md).

Self-hosted deployment with Docker Compose: [deployment-docker-compose.md](./deployment-docker-compose.md).

## Development

General development docs: [development.md](./development.md).

This includes the local FastAPI and Vite workflow, Docker Compose services, `.env` configuration, and more.

## Release Notes

Check the file [release-notes.md](./release-notes.md).

## License

The Full Stack FastAPI Template is licensed under the terms of the MIT license.

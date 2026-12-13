# Weather-Aware Truck Routing

React + Django app that compares truck routes by weather risk, load weight and travel time.

- `backend/`: Django API (Python 3.13, managed with [uv](https://docs.astral.sh/uv/))
- `frontend/`: React + TypeScript + Vite + Tailwind CSS + Leaflet

## Run with Docker

```bash
docker compose up --build
```

- Frontend: http://localhost:3000
- Backend health check: http://localhost:8000/api/health

## Run without Docker

Backend:

```bash
cd backend
DJANGO_DEBUG=1 uv run python manage.py runserver
```

Frontend (in a second terminal):

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

## Tests and checks

Backend:

```bash
cd backend
DJANGO_DEBUG=1 uv run python manage.py test
uv run ruff check . && uv run ruff format --check .
```

Frontend (lint, then typecheck and production build):

```bash
cd frontend
npm run lint
npm run build
```

Stop the Docker setup with `docker compose down`.

## Architecture notes

- **No database.** Every trip plan is computed on request; nothing about users or trips is stored.
- **In-memory cache** for upstream responses (routes, forecasts, place search). Gunicorn runs one worker
  with 8 threads so every request shares that cache; the work is I/O-bound (waiting on Valhalla and
  Open-Meteo), which threads handle well. Scaling to several containers would mean switching
  `CACHES` to Redis, a settings-only change.

## Risk rules

Implemented in `backend/planner/domain/risk.py` as data (threshold and load-rule tables), not scattered
conditionals. Decisions where the brief is ambiguous:

- **Band edges:** bands are continuous and each lower bound is inclusive, so 25 mph is Moderate and
  0.25 in/hr of rain is High. The brief writes the top rain and snow bands as "> 1.00" and "> 3.0", so
  exactly 1.00 in/hr of rain and 3.0 in/hr of snow stay Severe.
- **Load rules** only ever raise the wind level; the worst of wind, rain and snow is the checkpoint's risk.

## Configuration

See `.env.example`. The backend reads its settings from environment variables. `VITE_API_URL` is baked into the
frontend when it is built, so it is passed to the frontend Docker build as a build argument.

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
```

Frontend (lint, then typecheck and production build):

```bash
cd frontend
npm run lint
npm run build
```

Stop the Docker setup with `docker compose down`.

## Configuration

See `.env.example`. The backend reads its settings from environment variables. `VITE_API_URL` is baked into the
frontend when it is built, so it is passed to the frontend Docker build as a build argument.

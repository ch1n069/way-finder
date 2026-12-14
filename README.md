# Weather-Aware Truck Routing

React + Django app that compares truck routes by weather risk, load weight and travel time.

# Preview 
<img width="1708" height="1083" alt="image" src="https://github.com/user-attachments/assets/e7341ee3-0da0-4eb8-9b51-4c4f1ae45e33" />

- `backend/`: Django API (Python 3.13, managed with [uv](https://docs.astral.sh/uv/))
- `frontend/`: React + TypeScript + Vite + Tailwind CSS + Leaflet

**Live demo:** https://way-finder-1.onrender.com (API: https://136-108-228-92.sslip.io/api/health)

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
make run/devserver   # or: DJANGO_DEBUG=1 uv run python manage.py runserver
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

Same tooling and `make` targets as the IntellaWaste gts-backend: pytest (pytest-django, pytest-cov),
black, isort, flake8 (with bugbear) and mypy. Config lives in `pyproject.toml` (black, isort, coverage),
`setup.cfg` (flake8, mypy) and `pytest.ini`.

```bash
cd backend
make unittests   # pytest with a coverage report; fails below 95% (99% today)
make lint        # black --check, isort --check, flake8, mypy
make format      # isort + black
make test        # lint, then unittests
```

Tests live in `backend/tests/`: `unit/` for the pure domain logic, `integration/` for requests through Django.

Frontend (lint, Vitest, then typecheck and production build):

```bash
cd frontend
npm run lint
npm test
npm run build
```

Stop the Docker setup with `docker compose down`.

### CI

`.github/workflows/checks.yml` runs on every pull request into `main` and every push to `main`, with three
jobs in parallel:

| Job | Runs |
|---|---|
| backend | `uv sync --locked` (fails if `uv.lock` is out of date), `make lint`, `make unittests` |
| frontend | `npm ci`, `npm run lint`, `npm test`, `npm run build` on Node 22, as in the Dockerfile |
| docker | `docker compose build` and `up --wait`, then checks that gunicorn answers `/api/health` and nginx serves the app |

The tests never call Valhalla, Open-Meteo or Photon (they are faked), so CI does not depend on those
services being up.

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

## Routes (Valhalla)

Implemented in `backend/planner/clients/valhalla.py`, using the public server at
`valhalla1.openstreetmap.de` by default (`VALHALLA_URL` to change it).

- Truck costing with the load converted to metric tons; Valhalla is asked for its route plus 2 alternates.
- **Fewer than 3 routes** (it happens, e.g. Seattle → Salt Lake City returns 2): the trip is requested
  again through a detour point on each side of its midpoint, 15% of the trip length away. A detour route
  is kept only if it shares less than 80% of its road with the routes we have and is at most 1.5× the
  shortest route's length. If that still leaves fewer than 3, the app shows what it has.
- **Driving time to every shape point** comes from Valhalla's maneuvers: each maneuver's time is spread
  over its shape points by distance. This is what checkpoint ETAs are interpolated from.
- **Limits of the public server:** trips over about 930 miles in a straight line are refused, and there is
  no uptime guarantee. Unroutable trips (too long, no road near a point, no road connection) are reported
  as "no route" with a reason; any other failure is reported as the routing service being unavailable.
- Routes are cached in memory for an hour per origin, destination and load; failures are not cached.

## Weather (Open-Meteo)

Implemented in `backend/planner/clients/open_meteo.py`, using the free public API by default
(`OPEN_METEO_URL` to change it).

- Hourly **wind speed (mph), rain and snowfall (inches in the hour)**: the units the risk table uses, so no
  conversion is needed.
- **Rain is Open-Meteo's `rain` + `showers`.** Open-Meteo reports rain from weather fronts and rain from
  thunderstorms separately; the risk table means both, and thunderstorms are the heaviest rain a truck
  meets. `precipitation` is not used because it also includes melted snow, which would count snow twice.
- Every point (checkpoints and heatmap squares) gets one series starting at the **departure hour** and
  covering at least 49 hours, so the same data serves checkpoint ETAs and the 0–48 h slider.
- Points are sent in batches of 100 per request. Coordinates are rounded to 0.01° (about 1 km), and each
  point's series is cached for 30 minutes on its own, so a repeat or overlapping trip only fetches the points
  it has not seen. Failures are not cached. Denver → Dallas at a 25 mi interval is 277 points: 3 requests,
  about 1.5 s; the repeat is served from cache.
- Hours Open-Meteo has no value for come back as "no data" rather than being guessed.
- **Limits of the free API:** non-commercial use only, and fewer than 10,000 calls a day, 5,000 an hour and
  600 a minute. Open-Meteo does not document how a request with several locations is counted, which is
  another reason the cache matters. The forecast reaches about 16 days ahead.
- **Attribution:** the data is licensed CC BY 4.0; the map credits Open-Meteo.

## Place search (Photon)

Implemented in `backend/planner/clients/photon.py`, using the public Photon server by default (`PHOTON_URL`
to change it). It turns what the user types into coordinates for the origin and destination.

- **Photon, not Nominatim:** both search OpenStreetMap, the map Valhalla routes on, but Nominatim's usage
  policy forbids search-as-you-type. Photon is built for it and needs no key.
- **Worldwide search.** Valhalla and Open-Meteo both work worldwide, so no country is filtered out. Each
  result is labelled "name, street, city, county, state, country" so places that share a name can be told
  apart ("Paris, Lamar, Texas, United States" vs "Paris, Île-de-France, France"). The county matters: Ohio
  alone has several Jackson Townships. Names come back in English.
- Up to **5 places**, best match first. Photon often lists one place twice (a city and its boundary); those
  are dropped by label. Queries under 2 characters return nothing without a request.
- Each search is **cached for a day**, ignoring case and extra spaces. A search with no match is cached too;
  failures are not.
- **Limits:** the public server is for fair use, with no published quota; heavy traffic should use its own
  Photon server. The data is © OpenStreetMap contributors (ODbL), credited on the map.

## Checkpoints

Implemented in `backend/planner/domain/checkpoints.py` (geometry helpers in `geo.py`).

- A checkpoint every 10 / 25 / 50 miles from the origin, **plus the destination** even when the last gap
  is shorter. An interval checkpoint within 0.1 mi of the destination is dropped as a duplicate.
- **ETA** = departure + the driving time to that point, interpolated between route shape points.
- Each checkpoint's weather stands for the road **centred** on it: half the gap to the previous
  checkpoint and half to the next. The origin covers the first half-gap and the destination the last, so
  covered miles add up to the route length and become the Severe / High miles the ranking compares.
- Distances use Valhalla's Earth radius (6,378,160 m), so they match the route lengths it reports; the
  mean radius comes out 0.11% short.

## Weather heatmap corridor

Implemented in `backend/planner/domain/corridor.py`.

- The map is split into fixed **0.5° squares** (about 35 × 28 mi in the US). A square is part of the trip
  corridor when its centre is within **45 mi** of any route; squares shared by several routes appear once.
- Each square's centre is where its forecast is sampled, and its edges are what the map draws. The three
  Denver → Dallas routes give 171 squares, which is two batched weather requests.
- Fixed squares (rather than ones placed per route) mean the same places are asked for on every request,
  so cached forecasts are reused.
- The forecast slider's **hour 0 is the departure time**, so the heatmap shows conditions during the trip
  and lines up with the checkpoint ETAs.

## Route recommendation

Implemented in `backend/planner/domain/ranking.py`. Routes are compared on these criteria in order; a later
one only matters when every earlier one ties:

1. Fewest **No Travel** miles (not in the brief's list; added first so a route the rules say not to drive
   can never beat one that only has Severe miles)
2. Fewest Severe miles
3. Fewest High miles
4. Lowest average risk (levels scored 0 to 4, weighted by miles)
5. Shortest travel time

- Miles are compared to 0.1 mi and average risk to 0.001, because distances come from interpolating along
  route shapes. Travel time is compared exactly.
- Fully tied routes keep the routing service's order.
- The recommendation states the deciding criterion with numbers, e.g. "Fewer Severe miles than Route C
  (0 vs 350 mi)." If every route has No Travel miles, it also warns that no route avoids them.

## Trip planning

`backend/planner/services.py` joins the steps above for one trip:

1. Up to 3 routes from Valhalla, named **A, B, C** in the order Valhalla prefers them.
2. Checkpoints every 10, 25 or 50 mi on each route, each with its ETA.
3. The corridor cells around all routes.
4. **One weather fetch** for every checkpoint and cell: 50 hourly forecasts from the departure hour.
5. Each checkpoint takes the weather at its ETA (see below) and is classified with the load rules. Its
   risk applies to the miles it covers.
6. Each route is summarised (miles per level, average risk) and the routes are ranked.
7. Each cell gets 49 hourly risk levels, so the heatmap slider never needs another request.

- **Matching forecast hours to a moment.** Open-Meteo stamps each hour with a time: wind is the value at
  that time, but rain and snowfall are the total for the hour *before* it ("15:00 rain" fell 14:00–15:00).
  So the weather at an ETA takes wind from the nearest hour and rain and snow from the hour the ETA falls
  in: a truck passing at 14:20 gets the 14:00 wind and the 14:00–15:00 rain. Slider hour h likewise shows
  the wind at h and the rain falling during the hour after it, which is why 50 hours are fetched for a
  49-hour slider.
- **No weather data** (Open-Meteo has a gap, or an ETA falls past the fetched hours) is never treated as Low. Those
  miles are reported as "no data", left out of the risk summary, and the trip gets a warning. A route with
  no data at all is an upstream error.
- Route lines are sent for drawing with a point every 0.1 mi (about 4,000 points for an 800 mi route
  instead of about 10,000); checkpoints are placed on the full-detail line.
- Denver → Dallas: about 3.4 s for a new trip (Valhalla, then Open-Meteo), about 0.1 s when repeated.

## API

Plain Django views returning JSON (`backend/planner/views.py`); request checking and the response shape
live in `backend/planner/api.py`. Responses are gzipped when the browser accepts it.

### `POST /api/trips/plan`

```json
{
  "origin": { "lat": 39.74, "lon": -104.99 },
  "destination": { "lat": 32.78, "lon": -96.8 },
  "departure": "2026-12-15T08:00:00-07:00",
  "load_lb": 40000,
  "interval_miles": 25
}
```

| Field | Rule |
|---|---|
| `origin`, `destination` | `lat` −90 to 90, `lon` −180 to 180; at least 1 mi apart |
| `departure` | ISO 8601 **with a time zone offset** (or `Z`), from 1 hour ago to 7 days ahead |
| `load_lb` | 0 to 200,000 |
| `interval_miles` | 10, 25 or 50 |

The response (abbreviated). Risk levels are numbers 0–4, named by `risk_levels`; `miles_by_level` is
indexed the same way.

```json
{
  "risk_levels": ["Low", "Moderate", "High", "Severe", "No Travel"],
  "routes": [{
    "id": "A", "length_miles": 882.2, "duration_s": 46872,
    "miles_by_level": [800.2, 57.0, 25.0, 0, 0], "average_risk": 0.12, "no_data_miles": 0,
    "path": [[39.74, -104.99], "..."],
    "checkpoints": [{
      "mile": 25.0, "lat": 39.43, "lon": -104.87, "eta": "2026-12-15T15:31:00+00:00", "covers_miles": 25.0,
      "weather": { "wind_mph": 12.3, "rain_in_hr": 0.0, "snow_in_hr": 0.0 }, "risk": 0
    }]
  }],
  "ranking": ["B", "A", "C"],
  "recommendation": { "route_id": "B", "reason": "Fewer High miles than Route A (0 vs 25 mi).", "warning": null },
  "heatmap": {
    "start": "2026-12-15T15:00:00+00:00", "hours": 49,
    "cells": [{ "south": 32.0, "west": -97.5, "north": 32.5, "east": -97.0, "risk": [0, 0, 1, "... 49 values"] }]
  },
  "warnings": []
}
```

`weather` and `risk` are `null` where there is no forecast. A cell's `risk[h]` is slider hour `h`
(`start` + h hours).

### `GET /api/geocode?q=paris`

`{"places": [{"label": "Paris, Lamar, Texas, United States", "lat": 33.66, "lon": -95.56}, ...]}`: up to 5,
best first; `q` is at most 200 characters, and under 2 returns no places.

### Errors

| Status | When | Body |
|---|---|---|
| 400 | A field is missing or invalid | `{"errors": {"load_lb": "Must be between 0 and 200,000 lb."}}`, one entry per bad field |
| 405 | Wrong method (GET on plan, POST on geocode) | |
| 422 | No road route: water in the way, no road nearby, or the trip is over ~930 mi | `{"error": "No road route connects the origin and destination."}` |
| 502 | Valhalla, Open-Meteo or Photon failed (details go to the server log) | `{"error": "The weather service is unavailable right now. Please try again shortly."}` |

No CSRF token is needed: the API uses no cookies or logins, so Django's CSRF middleware is not enabled.
Each request gets its own HTTP session to the upstream services, because `requests.Session` is not
thread-safe and gunicorn runs 8 threads.

## Configuration

See `.env.example`. The backend reads its settings from environment variables. `VITE_API_URL` is baked into the
frontend when it is built, so it is passed to the frontend Docker build as a build argument.

## Deploying

| Part | Where | How it updates |
|---|---|---|
| Frontend | Render static site (`render.yaml`), served from Render's CDN | Every merge to `main` rebuilds it |
| Backend | One Google Cloud `e2-micro` VM (free tier), `deploy/compose.yml`: gunicorn behind Caddy | By hand, see below |

The backend needs a server with its own IP address. On Render's free plan, Photon refused connections and
Open-Meteo answered 429 (daily limit), because every Render app shares the same few outgoing IPs. On the VM, only
our own requests count.

Caddy serves HTTPS on `<ip-with-dashes>.sslip.io` (sslip.io resolves that name to the IP, so no domain is
needed) and gets and renews the Let's Encrypt certificate itself.

**New server** (Ubuntu 24.04, ports 80 and 443 open):

```bash
# 2 GB of swap: building the image on 1 GB of RAM needs it
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
curl -fsSL https://get.docker.com | sudo sh

# The repo is private: add ~/.ssh/way_finder.pub as a read-only deploy key on GitHub first
ssh-keygen -t ed25519 -N "" -f ~/.ssh/way_finder && cat ~/.ssh/way_finder.pub
GIT_SSH_COMMAND="ssh -i ~/.ssh/way_finder" git clone git@github.com:ch1n069/way-finder.git
cd way-finder && git config core.sshCommand "ssh -i ~/.ssh/way_finder"

# Settings (see deploy/.env.example); the secret key is generated on the server and never leaves it
HOST="$(curl -s https://api.ipify.org | tr . -).sslip.io"
cat > deploy/.env <<EOF
SITE_ADDRESS=$HOST
DJANGO_ALLOWED_HOSTS=$HOST,localhost
CORS_ALLOWED_ORIGINS=https://way-finder-1.onrender.com
DJANGO_SECRET_KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')
EOF
chmod 600 deploy/.env

sudo docker compose -f deploy/compose.yml up -d --build
curl -s https://$HOST/api/health   # {"status": "ok"}
```

Then set the static site's `VITE_API_URL` to `https://$HOST` and rebuild it with the build cache cleared.

**Update the backend** after a merge to `main`:

```bash
cd way-finder && git pull && sudo docker compose -f deploy/compose.yml up -d --build
```

Free-tier notes: the VM keeps its IP as long as it is not stopped (a stop and start gives it a new IP, and so a
new address); Google bills nothing for one `e2-micro` with a standard disk up to 30 GB in `us-east1`,
`us-central1` or `us-west1`.

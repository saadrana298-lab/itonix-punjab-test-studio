# Deployment

## Option 1 — Docker (recommended)

```bash
docker compose up --build -d
# app on http://127.0.0.1:5000, saved tests in the studio-data volume
```

Set a real `SECRET_KEY` in `docker-compose.yml` (or your secret
manager) before exposing the app.

## Option 2 — WSGI server on a host

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt gunicorn
pip install .
export FLASK_ENV=production
export SECRET_KEY=<long random string>
export PTS_DATA_DIR=/var/lib/punjab-test-studio
gunicorn --bind 0.0.0.0:5000 --workers 2 wsgi:app
```

`wsgi.py` at the project root exposes `app` for Gunicorn, uWSGI or
Waitress (`waitress-serve --port=5000 wsgi:app` on Windows).

Put a reverse proxy (Nginx, Caddy, a cloud load balancer) in front
for TLS and static-file caching; the app itself serves its own
static files for small deployments.

## Option 3 — Local / school machine

```bash
pip install -r requirements.txt
python run.py
```

## Environment

| Variable | Default | Purpose |
| --- | --- | --- |
| `FLASK_ENV` | `production` | development / production / testing |
| `SECRET_KEY` | dev placeholder | session signing — always set in production |
| `HOST`, `PORT` | `127.0.0.1`, `5000` | bind address for `run.py` / `pts-web` |
| `PTS_DATA_DIR` | working directory | folder for the saved-tests library |
| `PTS_SAVED_TESTS_FILE` | — | explicit saved-tests file (wins over `PTS_DATA_DIR`) |

## Data and backups

The only mutable state is `punjab_saved_tests.json` (in
`PTS_DATA_DIR`). Back up that one file. The question banks ship
inside the package and are upgraded by deploying a new release.
Generated papers held for download links live in process memory and
do not survive a restart — saved tests do.

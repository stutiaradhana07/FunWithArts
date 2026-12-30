# Current Backend Deployment Configuration

This document records the deployment configuration present in the repository.
It does not confirm that a Railway deployment is live or healthy.

## Configured files

| File | Current role |
|---|---|
| `backend/Procfile` | Starts Gunicorn with `backend.wsgi` |
| `backend/runtime.txt` | Selects Python 3.11.9 |
| `backend/railway.json` | Selects Nixpacks, runs `python manage.py migrate --noinput` before deploy, restarts on failure |
| `backend/nixpacks.toml` | Runs `collectstatic` during the build |
| `backend/requirements.txt` | Declares Django, DRF, PostgreSQL, Cloudinary, Gunicorn, WhiteNoise, and other dependencies |

The Django settings use a configured database URL when available, otherwise
SQLite. Production settings use Cloudinary for media and WhiteNoise for static
files. Local debug settings use filesystem media storage.

## Environment configuration

Set environment values in the deployment platform; do not commit secrets. The
backend configuration uses:

- `DJANGO_SECRET_KEY` and `DJANGO_DEBUG`
- `ALLOWED_HOSTS` (or `DJANGO_ALLOWED_HOSTS`)
- `DJANGO_CORS_ALLOWED_ORIGINS` (or `CORS_ALLOWED_ORIGINS`)
- `DATABASE_URL` (also supports `DATABASE_PRIVATE_URL` and `POSTGRES_URL`)
- `CLOUDINARY_URL`
- `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET`
- Email settings such as `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`,
  `EMAIL_HOST_PASSWORD`, and `DEFAULT_FROM_EMAIL`
- `FRONTEND_URL`, `GOOGLE_CLIENT_ID`, and optional WhatsApp/Twilio settings

Use [backend/.env.example](../backend/.env.example) as the variable-name
reference. For production, set `DJANGO_DEBUG=false`, supply a strong secret
key, and configure allowed hosts, frontend CORS origins, database, storage,
payment, and email services for the actual environment.

## Deployment and smoke-check commands

The configured deploy lifecycle applies migrations before deploy and collects
static files during the build. After deployment, verify the service with:

```text
GET /api/health/  ->  {"status": "ok"}
GET /              ->  API hub HTML
GET /admin/        ->  Django Admin login
```

Run Django checks in the deployment environment when appropriate:

```bash
python manage.py check
python manage.py showmigrations
```

The deploy configuration does not seed shipping zones, products, or workshops.
For a new database, run the required seed commands as a controlled one-off
operation. Shipping-zone data is needed for pincode validation and order
creation:

```bash
python manage.py seed_shipping_zones
python manage.py seed_store_data
```

`python manage.py seed_workshops` is an additional sample-data command. Do not
run seed operations against production without confirming their effects and
data-retention requirements.

## Scheduled maintenance

The repository includes management commands for expired guest carts, expired
workshop payment holds, and email retry processing. Railway's checked-in
configuration does not schedule these commands; configure a scheduler or run
them manually if periodic processing is required.

For local setup, see [backend/BACKEND_SETUP.md](../backend/BACKEND_SETUP.md).

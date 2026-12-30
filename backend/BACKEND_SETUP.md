# Backend Setup and Verification

The Django project is in this directory. Run the commands below from
`backend/`.

## Local setup

1. Create and activate a virtual environment, then install dependencies:

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. Copy `.env.example` to `.env` and set values needed for your environment.
   For local development, set `DJANGO_DEBUG=true`. When debug is false, provide
   a valid `DJANGO_SECRET_KEY`.

3. Apply the checked-in migrations and populate local reference data:

   ```powershell
   python manage.py migrate
   python manage.py seed_store_data
   python manage.py seed_shipping_zones
   ```

   `seed_shipping_zones` is needed for pincode checks and order creation. To
   populate the studio page's five sample workshops, run
   `python manage.py seed_workshops` as well.

4. Create an admin account if you need to use Django Admin:

   ```powershell
   python manage.py createsuperuser
   ```

5. Run checks and tests, then start the server:

   ```powershell
   python manage.py check
   python manage.py test
   python manage.py runserver
   ```

The default local database is `db.sqlite3`. When `DATABASE_URL`,
`DATABASE_PRIVATE_URL`, or `POSTGRES_URL` is configured, the first available
URL is used instead. Test runs use a separate SQLite database.

## Useful local endpoints

- API health: <http://127.0.0.1:8000/api/health/>
- API contract: see [API_CONTRACT.md](./API_CONTRACT.md)
- Django Admin: <http://127.0.0.1:8000/admin/>
- Products: <http://127.0.0.1:8000/api/products/>
- Delivery check: <http://127.0.0.1:8000/api/delivery-check/?pincode=110001>

The custom CORS middleware reads `DJANGO_CORS_ALLOWED_ORIGINS` (or
`CORS_ALLOWED_ORIGINS`); local Vite origins are included by default. In debug
mode, requests with `Origin: null` are also accepted for locally opened HTML
files.

## Media and static files

With `DJANGO_DEBUG=true`, uploaded media is stored locally under `media/`.
Production settings use Cloudinary for uploaded media and WhiteNoise for
collected static files. The Railway build configuration runs `collectstatic`;
the Railway pre-deploy command runs database migrations.

## Background maintenance commands

- `python manage.py cleanup_guest_carts --dry-run` previews expired guest-cart
  cleanup.
- `python manage.py release_expired_bookings` releases seats held by expired
  pending workshop payments.
- `python manage.py process_email_retries` processes queued email retries.

These commands are not automatically scheduled by the local development
server. Configure an appropriate scheduler in the deployment environment if
they need to run periodically.

## Transactional email

Configure backend/.env or deployment variables using .env.example. Use an authorized
sender and the SMTP host for your account. Use STARTTLS on 587 or SSL on 465,
enabling only one. Restart Django after changes. Run from backend:

    python manage.py check_smtp
    python manage.py sendtestemail controlled-inbox@example.org

The first command checks login only. Replace the example recipient before sending
and check the inbox and spam folder. Schedule a single worker to run
`python manage.py process_email_retries` every five minutes with the same
environment and database as the web service. Monitor failures in Email Notifications.

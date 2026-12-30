# Backend Architecture and Current State

This is a repository-based overview of the Django backend, refreshed against
the current source. It describes implemented structure and behavior; it is not
a security audit or confirmation of the state of a running deployment.

## Application structure

| App | Responsibility |
|---|---|
| `products` | Product catalog, categories, search, reviews, customer questions, and product admin UI |
| `accounts` | Registration, username/email login, Google ID-token login, token logout, password reset |
| `users` | User profiles and wishlists |
| `cart` | Guest/session and user carts, quantity changes, cart merging, abandoned-cart cleanup |
| `orders` | Checkout, order history/lookup, shipping zones and pincode rules, exchanges |
| `payments` | Razorpay order payments, verification, payment records, refunds, webhooks |
| `workshops` | Workshop catalog, bookings, home-tuition booking, Razorpay payments |
| `blogs` | Published blog feed/detail and newsletter subscriptions |
| `notifications` | Order/booking/exchange email and WhatsApp notifications; email tracking and retries |
| `backend` | Django settings, CORS middleware, root routes, WSGI/ASGI entry points |

The route catalog and request details are in
[backend/API_CONTRACT.md](backend/API_CONTRACT.md). Payment-specific behavior
is in [backend/PAYMENT_INTEGRATION.md](backend/PAYMENT_INTEGRATION.md).

## Main data relationships and flows

- Products belong to categories and may have multiple images, a video, set
  pricing, reviews, and customer questions.
- A cart belongs to either a signed-in user or an anonymous `session_id`.
  Signing in can merge a guest cart into the user's cart.
- Orders may be guest or user-linked. Order creation validates inventory and
  shipping serviceability, calculates totals on the server, and decrements
  stock within a database transaction. COD orders start confirmed; online
  orders start pending.
- A payment record is associated one-to-one with an order. Razorpay callbacks
  or webhooks can confirm a payment and update the order.
- Workshop booking uses a separate payment flow. Workshop capacity is reserved
  while payment is pending; failed or expired bookings release the seats.
- Exchange requests belong to orders, can refer to an order item and optional
  replacement product, and require an authenticated submission with an
  unboxing-video upload.
- Order, workshop-booking, and exchange status changes trigger notifications
  through Django signals.

## Admin UI

The management interface is Django Admin at `/admin/`; the backend does not
currently provide a separate custom admin SPA. It has a branded theme in
`backend/notifications/templates/admin/base_site.html`.

The most customized management screen is Product Admin:

- Product image thumbnails, hover previews, inventory statistics, stock filters,
  inline edits, and bulk availability/new-status actions.
- Product edit form image/video previews and a focal-point/zoom crop editor.
- Product-admin CSS/JavaScript are under
  `backend/products/static/admin/`.

Orders, exchanges, workshop bookings, payments/refunds, shipping zones/rules,
blogs, profiles, wishlists, and notification delivery records are also
registered in Django Admin.

## Configuration and runtime

- Dependencies are declared in `backend/requirements.txt`.
- Local development defaults to SQLite. Database URLs can select PostgreSQL;
  test runs use a separate SQLite database.
- Debug mode uses local media storage. Production settings configure Cloudinary
  media storage and WhiteNoise static-file serving.
- `backend/railway.json` runs migrations before deploy; `backend/nixpacks.toml`
  collects static files during the build; `backend/Procfile` starts Gunicorn.
- Email retry, expired guest-cart cleanup, expired workshop-booking release,
  catalog seed, workshop seed, and shipping-zone seed commands are in the
  relevant apps' `management/commands/` directories.

See [backend/BACKEND_SETUP.md](backend/BACKEND_SETUP.md) for local setup and
maintenance commands. Repository configuration does not by itself confirm
that a remote deployment is healthy or current.

## Documentation notes

- The API contract now includes the live app routes, including cart, user data,
  workshops, exchanges, reviews, questions, and the newsletter alias.
- The order checkout currently applies a ₹99 shipping fee; order totals are
  computed by the server.
- Payment creation and verification are available to anonymous callers with
  guest-order checks on creation. Payment verification is signature-based.
- Workshop bookings use `/api/workshops/initiate-payment/` and separate
  verification/webhook routes.
- The setup instructions use checked-in migrations; normal setup should run
  `migrate`, not create new migrations.

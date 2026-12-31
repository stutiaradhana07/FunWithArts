# Backend API Contract

This document describes the routes currently registered by `backend/urls.py`
and the app URL configurations. Source code is authoritative if this document
and an implementation differ.

## Conventions

- API prefix: `/api/` (there is no version segment).
- Requests and responses use JSON unless an endpoint accepts a file upload.
- Protected routes use `Authorization: Token <token>`.
- Anonymous requests are allowed by default unless an endpoint explicitly
  requires authentication.
- Standard DRF validation errors use a JSON object keyed by field; custom errors
  commonly use `{"error": "..."}`.
- Product and workshop images include an `image_url` field. It is an absolute
  URL when a request context is available.

## Health

`GET /api/health/`

```json
{"status": "ok"}
```

## Products and search

| Method | Route | Behavior |
|---|---|---|
| GET | `/api/products/` | Available products, newest first |
| GET | `/api/products/{id}/` | Product detail by numeric database ID |
| GET | `/api/products/categories/` | Names of categories with available products |
| GET | `/api/search/?q={term}` | Search endpoint; `search` is accepted as an alias for `q` |
| GET | `/api/products/{id}/reviews/` | List reviews or submit an authenticated review |
| GET | `/api/products/{id}/reviews/summary/` | Average, count, and rating breakdown |
| GET | `/api/products/{id}/questions/` | List product questions |
| POST | `/api/products/{id}/questions/` | Submit a question; authentication is optional |
| PATCH / DELETE | `/api/products/{id}/questions/{question_id}/answer/` | Staff-only answer or delete a question |

`/api/products/` supports `category`, `search`, `is_new`, and `min_price`
query parameters. The dedicated search route requires a query of at least two
characters and accepts optional `category`, `is_new`, `min_price`, and `limit`
(default 50, maximum 100). It returns:

```json
{"query": "bowl", "count": 1, "results": []}
```

Product objects include `id`, `name`, `slug`, `description`, `price`, `stock`,
`image`, `image_url`, optional `image2`/`image2_url`, `image3`/`image3_url`,
`video_url`, image-position/zoom settings, set-option fields, `category`
(category name), `is_available`, `is_new`, the compatibility alias `isNew`,
`created_at`, `avg_rating`, and `review_count`.

Review lists are paginated (5 per page; `page_size` may be set up to 20). A
signed-in user may submit one review per available product. Review payload
fields are `rating` (1–5), optional `title`, and optional `comment`. The summary
response has `avg_rating`, `review_count`, and `breakdown` keyed by ratings 1–5.
Questions accept `asker_name` and `question`.

## Cart

| Method | Route | Behavior |
|---|---|---|
| GET | `/api/cart/?session_id={id}` | Read current cart |
| POST | `/api/cart/add/` | Add a product |
| PATCH | `/api/cart/items/{item_id}/` | Set quantity; zero removes the item |
| DELETE | `/api/cart/items/{item_id}/delete/?session_id={id}` | Remove an item |
| POST | `/api/cart/clear/` | Empty the cart |
| POST | `/api/cart/merge/` | Merge a guest cart into the signed-in user's cart; authentication required |

For anonymous users, provide the same frontend-generated `session_id` on cart
requests (query parameter for GET/DELETE; request body for POST/PATCH). Signed-in
users' carts are resolved from their token and do not need a session ID.
Add-item payload:

```json
{"product_id": 1, "quantity": 2, "purchase_option": "individual", "session_id": "guest-session-id"}
```

`purchase_option` is `individual` or `set`. The cart response contains `items`,
`item_count`, and `total`; each item includes its ID, product ID/name, purchase
option, current price, stock, quantity, and `added_at`.

## Orders, delivery, and exchanges

| Method | Route | Behavior |
|---|---|---|
| POST | `/api/orders/` | Create an order (sign-in required, anonymous POST returns 401) |
| GET | `/api/orders/` | Signed-in user's paginated order history (10 per page) |
| GET | `/api/orders/{id}/` | Signed-in owner or staff views order detail |
| GET | `/api/orders/lookup/?contact_email={email}&order_id={id}` | Guest order lookup |
| GET | `/api/delivery-check/?pincode={6 digits}` | Check serviceability and delivery estimate |
| GET / POST | `/api/exchanges/` | List or submit the signed-in user's exchange requests |
| GET | `/api/exchanges/{id}/` | View exchange request (owner or staff) |
| POST | `/api/exchanges/{id}/create-payment-order/` | Create Razorpay order for an exchange price difference |
| POST | `/api/exchanges/{id}/verify-payment/` | Verify exchange payment |

Order creation requires contact email/phone, shipping name and address,
6-digit pincode, `payment_method` (`card`, `upi`, or `cod`), and a non-empty
`items` array. Each item has `product_id`, `quantity` (minimum 1), and optional
`purchase_option` (`individual` or `set`). The server validates product
availability, inventory, set eligibility, and pincode serviceability; prices
and totals are calculated by the server. Current shipping fee is ₹99. COD
orders are initially `confirmed`; card/UPI orders are initially `pending`.

Order responses include the shipping/contact details, `subtotal`,
`shipping_fee`, `total_amount`, `status`, `created_at`, and `items`. Order
history supports `status`, `ordering` (`created_at` or `total_amount`, with an
optional leading `-`), and `page`.

Delivery-check returns `pincode`, `is_serviceable`, `zone`, `zone_slug`,
`min_delivery_days`, `max_delivery_days`, `estimated_delivery`, and `message`.
Pincodes must be six digits and cannot start with zero. Shipping zones and
rules are populated by `python manage.py seed_shipping_zones`.

Exchange submission requires multipart form data and authentication. Required
fields are `order_id`, `exchange_type` (`same` or `other`), `reason` (20–2000
characters), `unboxing_video`, and the three true acknowledgements:
`confirm_authentic`, `confirm_review`, `confirm_policy`. `order_item_id` is
needed to select a specific item; `alt_product_id` is required for `other`.
The order must belong to the user and be within the 48-hour request window. The
video must be MP4, MOV, or WEBM and at most 500 MB. Exchange list responses are
paginated (10 per page).

## Accounts and user data

| Method | Route | Behavior |
|---|---|---|
| POST | `/api/auth/register/` | Register and return a token |
| POST | `/api/auth/login/` | Sign in with username or email and return a token |
| POST | `/api/auth/google/` | Verify Google ID token and return a token |
| POST | `/api/auth/logout/` | Invalidate current token; authentication required |
| GET / PATCH | `/api/auth/me/` | Read or update username; authentication required |
| POST | `/api/auth/password_reset/` | Request a reset link |
| POST | `/api/auth/password_reset_confirm/` | Reset password with `uidb64`, `token`, and `new_password` |
| GET / PUT / PATCH | `/api/users/profile/` | Read/update saved profile; authentication required |
| GET / POST | `/api/users/wishlist/` | List/add wishlist items; authentication required |
| DELETE | `/api/users/wishlist/{product_id}/` | Remove wishlist item; authentication required |

Registration requires `username`, unique `email`, and a password of at least
eight characters. Login accepts `{"username": "<username-or-email>",
"password": "..."}`. Login and registration return `message`, `token`, and a
user object. Profile fields are `phone`, `address_line_1`, `address_line_2`,
`city`, `state`, and `pincode`. Wishlist POST accepts `product_id`.

## Workshops

| Method | Route | Behavior |
|---|---|---|
| GET | `/api/workshops/` | List active workshops dated today or later |
| GET | `/api/workshops/{id}/` | Workshop detail |
| GET | `/api/workshops/bookings/` | Signed-in user's bookings |
| POST | `/api/workshops/initiate-payment/` | Reserve seats/create a workshop or home-tuition booking and Razorpay order; authentication required |
| POST | `/api/workshops/payment/verify/` | Verify workshop/home-tuition payment; authentication required |
| POST | `/api/workshops/payment/webhook/` | Razorpay webhook |

Workshop bookings use `booking_type: "workshop"`, `workshop_id`, and optional
`seats` (1–10). Home tuition uses `booking_type: "home_tuition"`, `sessions`,
`customer_name`, `customer_phone`, and `customer_email`. The server calculates
the amount. Payment initiation returns `booking_id`, Razorpay order details,
`key_id`, and prefill data. The verify request has
`razorpay_order_id`, `razorpay_payment_id`, and `razorpay_signature`.

## Blog and newsletter

| Method | Route | Behavior |
|---|---|---|
| GET | `/api/blogs/` | List published posts |
| GET | `/api/blogs/{slug}/` | Published post detail |
| POST | `/api/blogs/subscribe/` | Subscribe to newsletter |
| POST | `/api/newsletter/subscribe/` | Alias for newsletter subscribe |

Post lists omit full `content`; detail includes it. Newsletter POST accepts
`{"email": "name@example.com"}` and returns `message`, `email`, and
`already_subscribed`.

## Payments

Order payment creation, verification, payment detail, refunds, and Razorpay
webhooks are described in [PAYMENT_INTEGRATION.md](./PAYMENT_INTEGRATION.md).

## Enquiries and checkout

POST /api/contact/ accepts first_name, last_name, email, message and a per-submission UUID key. Reuse that key with the same fields on retries. HTTP 202 means queued. A changed message with the same key returns 409. Five attempts per IP per hour per cache scope. The fixed recipient is notifications@funwithartstudio.com.

Guests can browse and maintain carts. POST /api/orders/ requires authentication for all payment methods. Supply checkout_key for retry protection. Existing guest tracking remains available. See payments/OPERATIONS.md.

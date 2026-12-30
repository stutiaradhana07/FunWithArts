# Payment Gateway Integration - Razorpay

## Overview

This document describes the current Razorpay endpoints and behavior implemented
in the `payments` app. Workshop and home-tuition bookings use separate routes
documented below.

## Setup Instructions

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

The following packages are required:
- `razorpay>=1.3.0` - Razorpay Python SDK
- `django>=5.1,<7` - Django framework
- `djangorestframework>=3.15,<4` - Django REST Framework

### 2. Environment Variables

Add the following to your `.env` file:

```env
# Razorpay Payment Gateway Configuration
RAZORPAY_KEY_ID=your_razorpay_key_id
RAZORPAY_KEY_SECRET=your_razorpay_key_secret
RAZORPAY_WEBHOOK_SECRET=your_razorpay_webhook_secret
```

To get these credentials:
1. Sign up at [Razorpay Dashboard](https://dashboard.razorpay.com/)
2. Go to Settings → API Keys
3. Generate a new key pair for test mode
4. For webhooks, go to Settings → Webhooks and add your webhook URL

### 3. Database Migration

Apply the checked-in payment migrations:

```bash
python manage.py migrate
```

## API Endpoints

### 1. Create Payment Order

**Endpoint:** `POST /api/payments/create-order/`
**Authentication:** Not required. For an order linked to a user, the caller
must be authenticated as that user. For a guest order, include the matching
`contact_email` in the request body.
**Request Body:**
```json
{
    "order_id": 123,
    "contact_email": "customer@example.com"
}
```

`contact_email` is required only for guest orders. The endpoint returns `403`
when the caller does not own the order or cannot verify the guest email. The
current payment serializer also rejects orders that already have a payment
record; do not assume a new payment can be initiated after any previous attempt.

**Response:**
```json
{
    "razorpay_order_id": "order_1234567890",
    "amount": 201000,
    "currency": "INR",
    "receipt": "order_123",
    "key_id": "rzp_test_1234567890",
    "name": "Fun with Art",
    "description": "Payment for Order #123",
    "prefill": {
        "email": "customer@example.com",
        "contact": "9999999999"
    }
}
```

### 2. Verify Payment

**Endpoint:** `POST /api/payments/verify/`
**Authentication:** Not required. The endpoint looks up the payment record by
`razorpay_order_id` and verifies the Razorpay signature.
**Request Body:**
```json
{
    "razorpay_order_id": "order_1234567890",
    "razorpay_payment_id": "pay_1234567890",
    "razorpay_signature": "1234567890abcdef"
}
```

**Response:**
```json
{
    "message": "Payment verified successfully",
    "payment_id": 1,
    "order_id": 123,
    "status": "captured"
}
```

### 3. Get Payment Details

**Endpoint:** `GET /api/payments/{payment_id}/`
**Authentication:** Required

**Response:**
```json
{
    "id": 1,
    "order": 123,
    "razorpay_order_id": "order_1234567890",
    "razorpay_payment_id": "pay_1234567890",
    "amount": "20100.00",
    "currency": "INR",
    "status": "captured",
    "payment_method": "card",
    "created_at": "2026-05-12T10:30:00Z",
    "captured_at": "2026-05-12T10:31:00Z"
}
```

### 4. Create Refund

**Endpoint:** `POST /api/payments/refund/`
**Authentication:** Required
**Request Body:**
```json
{
    "payment_id": 1,
    "amount": "20100.00",
    "reason": "Customer requested refund"
}
```

**Response:**
```json
{
    "message": "Refund processed successfully",
    "refund_id": 1,
    "razorpay_refund_id": "refund_1234567890",
    "amount": 20100.00
}
```

### 5. Webhook Handler

**Endpoint:** `POST /api/payments/webhook/`
**Authentication:** None (signature-based)

Handles Razorpay webhook events:
- `payment.captured` - Payment successful
- `payment.failed` - Payment failed
- `refund.processed` - Refund processed

Payment detail and refund endpoints require a token. Payment detail checks
ownership for user-linked orders. The current refund view requires a signed-in
user but does not restrict refunds to staff; confirm intended permissions
before exposing refunds in a customer-facing UI.

## Payment Flow

### 1. Order Creation
1. Customer creates order via `POST /api/orders/`
2. Order status is set to:
   - `PENDING` for card/UPI payments
   - `CONFIRMED` for COD orders

### 2. Payment Initiation (for online payments)
1. Frontend calls `POST /api/payments/create-order/` with `order_id`; guest
   orders must also include the order's `contact_email`.
2. Backend creates Razorpay order and returns order details
3. Frontend initializes Razorpay checkout with returned details

### 3. Payment Completion
1. Customer completes payment on Razorpay checkout
2. Razorpay calls frontend success handler with payment details
3. Frontend calls `POST /api/payments/verify/` to verify payment
4. Backend verifies signature and updates order status to `CONFIRMED`

### 4. Webhook Processing (Backup)
1. Razorpay sends webhook to `POST /api/payments/webhook/`
2. Backend verifies webhook signature
3. `payment.captured` marks the payment captured and confirms the order;
   `payment.failed` marks the payment failed and cancels the order.

## Payment Methods Supported

- **Card** - Credit/Debit cards
- **UPI** - Unified Payments Interface
- **Net Banking** - Internet banking
- **Wallet** - Mobile wallets (PhonePe, Paytm, etc.)
- **COD** - Cash on Delivery

## Order Status Flow

```
Order Created
    ↓
[PENDING] - For online payments
    ↓
Payment Verified → [CONFIRMED]
    ↓
[SHIPPED]
    ↓
[DELIVERED]

For COD:
Order Created → [CONFIRMED] → [SHIPPED] → [DELIVERED]
```

## Payment Status Flow

```
Payment record created → [CREATED]
    ├─ payment.captured → [CAPTURED]
    └─ payment.failed   → [FAILED]

Refund record created → [PENDING] → [PROCESSED] or [FAILED]
```

Refund processing updates the refund record; the current webhook handler does
not change the parent payment's status to `REFUNDED`.

## Frontend Integration

### Razorpay Checkout Script

Include Razorpay checkout script in your frontend:

```html
<script src="https://checkout.razorpay.com/v1/checkout.js"></script>
```

### Payment Initialization

```javascript
// 1. Create payment order
const response = await fetch('/api/payments/create-order/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
        order_id: 123,
        contact_email: 'customer@example.com' // Required for guest orders
    })
});

const { razorpay_order_id, key_id, amount, currency, name, description, prefill } = await response.json();

// 2. Initialize Razorpay checkout
const options = {
    key: key_id,
    amount: amount,
    currency: currency,
    name: name,
    description: description,
    order_id: razorpay_order_id,
    prefill: prefill,
    handler: async function (response) {
        // 3. Verify payment
        const verifyResponse = await fetch('/api/payments/verify/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                razorpay_order_id: response.razorpay_order_id,
                razorpay_payment_id: response.razorpay_payment_id,
                razorpay_signature: response.razorpay_signature
            })
        });
        
        const result = await verifyResponse.json();
        if (result.status === 'captured') {
            // Payment successful - redirect to success page
            window.location.href = '/order-success';
        }
    },
    modal: {
        ondismiss: function() {
            // Payment cancelled by user
            console.log('Payment cancelled');
        }
    }
};

const rzp = new Razorpay(options);
rzp.open();
```

## Security Considerations

1. **Signature Verification**: All payment verifications use Razorpay's signature verification
2. **Webhook Security**: Webhooks are verified using HMAC-SHA256 signatures
3. **Authorization**: Payment creation checks ownership for user-linked orders
   and checks the contact email for guest orders. Payment verification is
   signature-based and does not require token authentication. Review endpoint
   permissions before adding customer-facing payment/refund actions.
4. **CSRF Protection**: Webhook endpoint is exempt from CSRF but uses signature
   verification.

The current verification view does not compare the fetched Razorpay amount
against the local order amount. Do not treat amount reconciliation as an
implemented check.

## Testing

### Test Mode

Use Razorpay test credentials for development:
- Test cards are available in Razorpay documentation
- No actual money is deducted
- Full payment flow can be tested

### Test Cards

Common test cards for Razorpay:
- **Visa**: 4111 1111 1111 1111
- **Mastercard**: 5555 5555 5555 4444
- **Any expiry date**: Any future date
- **CVV**: Any 3 digits
- **OTP**: 123456

## Error Handling

### Common Error Responses

```json
{
    "error": "Payment record not found"
}
```

```json
{
    "error": "Invalid payment signature"
}
```

```json
{
    "error": "You can only create payment for your own orders"
}
```

## Admin Interface

Payment and refund records are available in Django admin:
- **Payments**: View all payment transactions
- **Refunds**: Manage refund requests
- **Order Status**: Update order fulfillment status

## Production Deployment

1. **Live Credentials**: Configure the intended live keys through the
   deployment environment; never commit credentials
2. **Webhook URL**: Update webhook URL to production endpoint
3. **SSL Certificate**: Ensure HTTPS is enabled for webhooks
4. **Environment Variables**: Securely store production credentials
5. **Monitoring**: Set up payment failure monitoring

## Troubleshooting

### Common Issues

1. **Signature Mismatch**: Check webhook secret configuration
2. **Payment Not Found**: Verify razorpay_order_id is correct
3. **Order Status Not Updated**: Check webhook processing
4. **CORS Issues**: Ensure frontend URL is in CORS_ALLOWED_ORIGINS

### Debug Mode

Enable debug logging for payment issues:

```python
import logging
logger = logging.getLogger(__name__)
```

## Workshop and Home Tuition Payments

Workshop and home-tuition payments use the `workshops` app rather than the
order-payment endpoints:

- `POST /api/workshops/initiate-payment/` — requires authentication; accepts
  `booking_type`, and either `workshop_id` plus `seats` or `sessions` and
  customer contact details for home tuition.
- `POST /api/workshops/payment/verify/` — requires authentication and accepts
  the Razorpay order, payment, and signature fields.
- `POST /api/workshops/payment/webhook/` — signature-verified webhook.
- `GET /api/workshops/bookings/` — authenticated user's bookings.

Workshop seat capacity is reserved when payment is initiated and restored when
a failed-payment webhook is handled or an expired pending booking is released.
`PENDING_BOOKING_EXPIRY_MINUTES` is 30; the `release_expired_bookings`
management command must be scheduled separately for periodic cleanup. See
[API_CONTRACT.md](./API_CONTRACT.md) for request and response details.

## Support

- **Razorpay Documentation**: https://razorpay.com/docs/
- **Django REST Framework**: https://www.django-rest-framework.org/
- **Issues**: Create GitHub issue for technical problems

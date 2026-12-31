# Payment operations

Local implementation only. Apply the payments 0002 migration before starting this version. Review historical payment statuses, cancelled orders, refunds, holds and missing identifiers before enabling live traffic. Existing rows previously marked processed are not proof of settlement. No gateway feature flag was changed.

## API changes

- POST /api/orders/ accepts a fresh random checkout_key per purchase or an Idempotency-Key header. Reuse the same key and payload after a timeout. Changed payloads with the same key get 409. The storefront retains the key per tab until confirmation. Legacy clients without a key do not get duplicate protection.
- All new orders require authentication. Legacy guest payment endpoints still require a valid signed token. Sign-in is mandatory for the storefront and order creation API. Historical guest tracking remains available.
- POST /api/payments/refund/ requires an authenticated staff account with payments.add_refund, a unique Idempotency-Key per refund, payment_id and a positive amount in rupees. Retry with the identical key. An HTTP 202 means the request was recorded. Check its status. Never resubmit an uncertain request with a different key.
- Use the Settlement issues list in Django admin for late captures, unexpected identifiers and mismatches. Resolve only after recording independent evidence and any corrective action. A late capture never automatically reopens a cancelled order or reserves a seat. Staff must check whether a refund or new allocation is appropriate.

## Reviewed offline reconciliation

Run from the backend directory. No gateway connection is made by the command. Preview rolls back database changes. Applying can trigger normal confirmation notifications. Only use trusted, independently checked input. Never accept a customer-supplied file.

    python manage.py reconcile_payments
    python manage.py reconcile_payments --file reviewed.json
    python manage.py reconcile_payments --file reviewed.json --apply

Use an array of records. Amounts here are integer paise. These are unrelated synthetic examples.

```json
[
  {"kind":"capture","order_id":"order_a","id":"pay_a","amount":10000,"currency":"INR","captured":true,"status":"captured","method":"upi"},
  {"kind":"refund","id":"rf_a","payment_id":"pay_a","amount":2000,"currency":"INR","status":"processed"},
  {"kind":"order","local_id":12,"order_id":"order_b","verified_unpaid":true},
  {"kind":"booking","local_id":13,"order_id":"order_c","verified_unpaid":true}
]
```

Capture records cover merchandise, bookings and exchanges. For a timed-out refund use the returned provider notes.local_refund only if it identifies the local request. Review exceptions after applying. Matched records can commit alongside review items. Invalid file structure or missing release targets abort the batch.

Only attest verified_unpaid after checking every payment attempt, pending authorization and capture. Use null for a merchandise order without a provider order. A release requires a hold older than 30 minutes and a matching reference. The legacy workshop cleanup skips bookings with provider IDs. Never schedule an unattended apply from a stale file. No automatic provider polling, payout matching or automatic late refunds are included.

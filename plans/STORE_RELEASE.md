# Storefront release checks

## Before deployment

1. Record the exact frontend and backend revisions, on-call owner and last known good build. Check the working tree for unrelated edits. Never commit local databases, environment files or provider logs.
2. Back up the database and media in restricted storage. Restore into an isolated staging environment with outbound email, WhatsApp and provider calls disabled. Compare order counts, saved addresses, stock counts, booking counts and sample media reads. Record restore duration, backup age and the owners' accepted recovery targets. Never run the restore against the source database.
3. Check for negative product stock, reconcile anomalies and review historical cancellations before migration. Do not reopen old cancelled orders. The restoration table covers new transitions only. Review the migration plan for accounts 0001, orders 0008 and products 0016. Test on PostgreSQL before rollout. Run Django checks, migrate, and check for unexpected migrations.
4. Use the deployed HTTPS storefront origin for FRONTEND_URL, validate allowed origins, configure SUPPORT_EMAIL and a verified SMTP sender, and verify Google sign-in callback origins. Set VITE_API_URL to the intended environment's API including /api. Build the storefront using npm run build. Verify shared.js, api-config.js and legacy pages in the output.
5. Deploy the API first. Keep old builds available. On regression, stop the affected job and revert application builds together. Preserve additive tables and new customer data. Avoid reversing migrations on live customer data without a tested recovery procedure.

## Store operations

Run from backend with the same database and settings as the web process. See store-maintenance.crontab.example. For hosted schedulers use one service per command and prevent overlapping runs. The example is inactive until installed.

| Cadence | Command | Response |
|---|---|---|
| Every five minutes | python manage.py process_email_retries | On failure review the job exit code and the admin queue. Check provider acceptance before resending. |
| Every ten minutes | python manage.py check_store_health | Alert on nonzero exit or missing runs. Check delayed retries, failed mail, stale pending mail, overdue carts, workshop holds and invalid stock. |
| Daily | python manage.py cleanup_guest_carts --dry-run | Confirm the retention policy and review counts before enabling deletion. The default legacy retention is 30 days. Existing expiry dates are honored directly. |

Keep workshop release disabled for unreviewed bookings. Reconcile provider state, stale reservations and seat availability before enabling scheduled release. Escalate ambiguous cases to the studio. Do not retry, cancel or release a paid booking automatically.

## Acceptance evidence

- Run Django tests with temporary media, SQLite and outbound requests disabled. Run node scripts/test-storefront.cjs from funwithart-main. Rehearse concurrent final-unit purchases, repeated cancellation and guest merges separately on disposable PostgreSQL fixtures.
- Test two synthetic accounts in one browser, across tabs, back navigation and a second device. Verify create, edit, default and deletion. Re-enter legacy addresses manually because the old shared browser entries have no reliable owner.
- Test a 23-order history, failed second page and retry. Check the displayed set price and the stored order lines. Change the quote before submitting and verify no order is created.
- Use a controlled staging inbox to verify workshop, order, tracking and reset messages. Confirm sender, HTML and plain-text links, support replies and fallback when there is no local mail app. Do not record addresses or reset tokens.
- Check keyboard focus, screen readers, small mobile widths, mobile navigation, metadata and analytics on rendered pages. Inspect analytics for duplicate events and sensitive URL parameters. Verify backup restore and rollback. Record only aggregate measurements, redacted evidence and named sign-off.

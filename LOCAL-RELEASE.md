# Store release checklist · phases 7–14

Local working copy based on cf4ad98. No deployment has been made. See backend/API_CONTRACT.md and backend/payments/OPERATIONS.md for client changes and the earlier payment migration.

## Repeat verification

- Use a disposable PostgreSQL 18 database, synthetic data, test credentials, temporary media and an in-memory mailbox. The store regression workflow in .github/workflows/regression.yml provisions its own database. backend/ci_tests.py refuses other database URLs and blocks Python socket connections. The normal Django suite can use SQLite but skips the PostgreSQL locking and capacity cases.
- From funwithart-main run npm ci, node --check shared.js, node scripts/test-storefront.cjs and npm run build. Confirm dist contains shared.js, contact.html, checkout.html, robots.txt and sitemap.xml. Verify Vercel routes against the isolated backend before release.
- Rehearse on staging with two test accounts. Switch accounts while addresses load, use Back, revoke a token, and confirm private fields clear. Test anonymous browsing and cart use. Confirm POST /api/orders/ returns 401 for an anonymous request without reserving stock. Check a signed-in COD order once and retry with the same key.
- Confirm contact submission returns 202. Run process_email_retries with a controlled mailbox and verify exactly one message per submission. Check that a failure reschedules and that exhausted attempts are visible. The form queues a message, so delivery depends on worker cadence. Reply using the customer address in the body. Restrict access to delivery logs and set a retention policy for enquiry text.
- Run check_store_health. Investigate invalid_capacity, orphan_retries, failed_mail_24h, late_retries, stuck_mail and negative_stock. Treat overdue_carts and overdue_workshops as manual work. Do not delete carts, release provider holds or change schedules from this checklist. Confirm the owner receives a failure and recovery notice.
- Verify /catalog-sitemap.xml returns XML on the storefront and lists available products and published articles only. Confirm static sitemap and robots responses separately. Check canonical URLs, private-page noindex, analytics receipt without customer details, keyboard navigation, real devices and assistive technology.

## Deployment and rollback rehearsal

1. Record the exact release commit, current Railway and Vercel deployments, incident owner, last independently restored database backup and separate media recovery location. Review the migration plan against a staging copy.
2. Apply payments 0002 and notifications 0002 before serving code that uses those fields. Deploy the backend first, then the matching storefront. Verify sign-in, contact delivery, API routing, monitoring and catalog XML. Keep the existing payment release hold.
3. On regression, pause affected writes and queue consumers, preserve pending mail and review new records before reverting. Roll back the frontend and compatible backend together. Earlier code allows guest order creation, so block checkout during any rollback to that version. Keep additive columns and tables until a reviewed recovery plan accounts for every new record. Never blindly reverse the migrations or overwrite current orders with a snapshot.
4. Confirm service health, stock, private data isolation and queued work before reopening. Have a second maintainer record the staging rehearsal and sign-off. Production recovery, credential rotation and provider tests remain separate.

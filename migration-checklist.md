# Lemon Squeezy migration: 8 checks before you close the old store

*Read-only checklist for teams moving from Lemon Squeezy to Paddle, Polar, Creem or Stripe. Links back to the site: https://mor-access-check.pages.dev/sample-report*

Lemon Squeezy stops processing payments, including subscription renewals, on March 31, 2027. New store sign-ups closed on November 16, 2026. The risk is not only the migration itself — it is running two billing systems in parallel and losing track of which one grants access.

## The 8 checks

1. **Every active subscription has a destination.** Export all Lemon Squeezy subscriptions with status `active`, `on_trial`, `past_due` and `paused`. Mark which provider each one moves to, and when its next renewal is.
2. **No subscription renews in two places.** During the overlap, confirm each subscriber has exactly one active billing record across the old and new provider. A duplicate renewal is the most expensive mistake.
3. **Cancelled subscriptions do not come back.** A Lemon Squeezy subscription cancelled before the cutover should not be imported as active. Keep access until `ends_at`, then stop.
4. **Renewal dates are preserved.** Compare `renews_at` or period end in Lemon Squeezy with the new provider's current period end. A shifted date can cause early or late access loss.
5. **Access is continuous during the switch.** For each migrated customer, confirm the app grants access on the new provider before the old one stops. There should be no gap and no double grant.
6. **Custom data and user mapping survived.** Check that your app user ID, plan and price mapping carried over. Subscription events may not carry every field from the original order.
7. **Legacy license keys and download access are covered.** Lemon Squeezy notes that digital fulfillment is not included in Stripe Managed Payments. If you sell files, links or license keys, confirm existing buyers can still access them after March 31.
8. **PayPal and non-card subscribers have a plan.** PayPal subscriptions cannot be migrated the same way. List them separately and plan a re-subscribe message before their renewal date.

## What this checklist does not cover

- It is not legal, tax or accounting advice.
- It does not replace a test purchase and renewal test in the new environment.
- It does not guarantee that subscribers will not churn during the move.

## Run the read-only comparison locally

[`scripts/reconcile_migration.py`](scripts/reconcile_migration.py) maps the 8 checks onto three CSV exports:

```bash
python3 scripts/reconcile_migration.py \
  --source samples/sample_lemonsqueezy_subscriptions.csv \
  --destination samples/sample_destination_subscriptions.csv \
  --access samples/sample_migration_app_access.csv
```

It flags:

| Finding | Meaning |
|---|---|
| `missing_in_destination` | Still running in Lemon Squeezy, no destination subscription |
| `duplicate_active` | More than one active destination subscription for the same customer |
| `cancelled_imported_active` | Cancelled/expired in Lemon Squeezy but active again in the destination |
| `renewal_date_shifted` | Destination period end differs from `renews_at` by more than `--tolerance-days` |
| `access_gap` | Destination active, app access missing or `false` |
| `paypal_without_destination` | PayPal subscriber still running with no destination |
| `destination_not_in_source` | Destination subscription not found in the Lemon Squeezy export |

All sample data is fictional. The script is standard-library Python, read-only, and makes no network calls.

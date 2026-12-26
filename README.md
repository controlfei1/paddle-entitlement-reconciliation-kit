# Paddle / Polar / Creem entitlement reconciliation kit

A small, **read-only, local** toolkit for indie SaaS teams that sell subscriptions through a Merchant of Record (Paddle Billing, Polar, Creem, Lemon Squeezy migrations) and keep finding that billing and app access disagree.

- No API keys.
- No network calls.
- Standard-library Python 3 only.
- Your CSV exports never leave your machine.

> **Free browser tool (no install, no upload):** https://mor-access-check.pages.dev/tool  
> **Free 10-point checklist:** https://mor-access-check.pages.dev/checklist  
> **Fictional sample report:** https://mor-access-check.pages.dev/sample-report

## What problem this catches

When a webhook returns HTTP 200, it only means your endpoint replied. It does **not** mean the entitlement row changed. This kit compares three things you already have:

1. Your MoR subscription export (status, customer, price/product, update time).
2. Your app's access export (user, subscription/customer, access, plan, update time).
3. A short observation window so just-changed subscriptions are marked **pending**, not false alarms.

It surfaces four finding types:

| Type | Meaning |
|---|---|
| `active_no_access` | Active/trialing/past_due in billing, no matching app row |
| `active_access_disabled` | Active in billing, app row says `access=false` |
| `inactive_access_enabled` | Canceled/paused in billing, app still says `access=true` |
| `plan_mismatch` | Billing export maps the plan to one name, app shows another |
| `local_missing_in_paddle` | App grants access for a subscription the billing export does not return |

## Quick start

Requires Python 3.9+ (no third-party packages).

```bash
python3 scripts/reconcile.py \
  --subscriptions samples/sample_paddle_subscriptions.csv \
  --access samples/sample_app_access.csv \
  --now 2026-12-20T10:00:00Z
```

Expected output: 2 critical findings, 2 warnings, 1 pending, **$58.00** affected recurring value. The rendered result matches [`sample-report.md`](sample-report.md).

Other options:

```bash
# JSON output for piping into a ticket or CI
python3 scripts/reconcile.py \
  --subscriptions samples/sample_paddle_subscriptions.csv \
  --access samples/sample_app_access.csv \
  --now 2026-12-20T10:00:00Z --format json

# Change the observation window (default: 10 minutes)
--window-minutes 15

# Write to a file instead of stdout
--output report.md
```

Run the tests:

```bash
python3 -m unittest discover -s tests -p "test_*.py"
# Optional: check the browser tool against the same fictional sample (requires Node.js)
node tests/test_tool.mjs
```

## Lemon Squeezy migration reconciliation

Lemon Squeezy stops processing payments (including renewals) on **March 31, 2027**. While you run the old and new billing systems in parallel, a subscriber can be missed, imported twice, or keep access after it lapses.

`scripts/reconcile_migration.py` compares three CSV exports:

- `--source`: Lemon Squeezy subscriptions export
- `--destination`: new provider subscriptions export (Paddle / Polar / Creem / Stripe)
- `--access`: your app access export

```bash
python3 scripts/reconcile_migration.py \
  --source samples/sample_lemonsqueezy_subscriptions.csv \
  --destination samples/sample_destination_subscriptions.csv \
  --access samples/sample_migration_app_access.csv
```

Sample output: **3 critical findings, 4 warnings** across 7 Lemon Squeezy subscriptions, 7 destination rows and 9 app rows.

Finding types:

| Type | Meaning |
|---|---|
| `missing_in_destination` | Still running in Lemon Squeezy, no destination subscription |
| `duplicate_active` | More than one active destination subscription for the same customer |
| `cancelled_imported_active` | Cancelled/expired in Lemon Squeezy but active again in the destination |
| `renewal_date_shifted` | Destination period end differs from `renews_at` by more than `--tolerance-days` (default 3) |
| `access_gap` | Destination active, app access missing or `false` |
| `paypal_without_destination` | PayPal subscriber still running with no destination |
| `destination_not_in_source` | Destination subscription not found in the Lemon Squeezy export |

The 8-point migration checklist is in [`migration-checklist.md`](migration-checklist.md), and the web version is at https://mor-access-check.pages.dev/lemonsqueezy-migration-checklist.

### Migration CSV format

**Source (`--source`)** — Lemon Squeezy subscriptions export:

| Column | Notes |
|---|---|
| `subscription_id` | Lemon Squeezy subscription ID |
| `customer_email` | Used for matching when `migrated_from` is not set |
| `status` | `active`, `on_trial`, `past_due`, `paused`, `cancelled`, `expired`, ... |
| `plan` | Optional plan name |
| `renews_at` | ISO-8601; compared with destination `current_period_end` |
| `ends_at` | ISO-8601; for cancelled subscriptions |
| `payment_method` | `paypal` triggers `paypal_without_destination` when unmigrated |

**Destination (`--destination`)**:

| Column | Notes |
|---|---|
| `subscription_id` | New provider subscription ID |
| `customer_email` | Matching key |
| `status` | `active`, `trialing`, `past_due`, ... |
| `plan` | Optional |
| `current_period_end` | ISO-8601 |
| `migrated_from` | Optional Lemon Squeezy subscription ID this row was imported from |

**App access (`--access`)**: `user_id`, `subscription_id`, `access` (`true`/`false`), `plan`, `updated_at`.

## Input CSV format

Both inputs are flat CSV files with a header row.

### Subscriptions export (`--subscriptions`)

| Column | Required | Notes |
|---|---|---|
| `subscription_id` | yes | Paddle `sub_...`, Polar/Creem subscription ID |
| `customer_id` | recommended | Fallback match key |
| `status` | yes | `active`, `trialing`, `past_due`, `paused`, `canceled`, ... |
| `plan` | optional | Expected plan name derived from `product_id` / price mapping |
| `price_id` | optional | Shown in findings |
| `product_id` | optional | Shown in findings |
| `scheduled_change_action` | optional | `cancel`, `pause`, ... |
| `scheduled_change_effective_at` | optional | ISO-8601 |
| `updated_at` | yes | ISO-8601; drives the observation window |
| `recurring_amount` | optional | Used only for affected recurring value |
| `currency` | optional | Defaults to `USD` |

### App access export (`--access`)

| Column | Required | Notes |
|---|---|---|
| `user_id` | recommended | Your app's user ID |
| `subscription_id` | recommended | Preferred match key |
| `customer_id` | fallback | Used if `subscription_id` is empty |
| `access` | yes | `true` / `false` |
| `plan` | recommended | Compared when both sides have a plan |
| `updated_at` | optional | Informational |

Matching order: `subscription_id` first, then `customer_id`.

## How the observation window works

Any subscription whose `updated_at` is within `--window-minutes` of `--now` (default 10 minutes) is listed under **Pending** and skipped from critical/warning classification. This prevents normal webhook propagation lag from being reported as a mismatch.

## Field card

See [`field-card.md`](field-card.md) for the Paddle Billing, Polar and Creem fields used for read-only reconciliation, plus the limits every report should state.

## 10-point checklist

See [`checklist.md`](checklist.md), or read the interactive version at https://mor-access-check.pages.dev/checklist. The 10 checks apply to Paddle Billing; the same structure works for Polar (`customer state`, `granted_benefits`) and Creem (`subscriptions/search`).

## Repository layout

```
.
├── README.md
├── LICENSE
├── checklist.md
├── migration-checklist.md
├── field-card.md
├── sample-report.md
├── samples/
│   ├── sample_paddle_subscriptions.csv          # fictional
│   ├── sample_app_access.csv                    # fictional
│   ├── sample_lemonsqueezy_subscriptions.csv    # fictional
│   ├── sample_destination_subscriptions.csv     # fictional
│   └── sample_migration_app_access.csv          # fictional
├── scripts/
│   ├── reconcile.py
│   └── reconcile_migration.py
└── tests/
    ├── test_reconcile.py
    ├── test_reconcile_migration.py
    └── test_tool.mjs                            # optional Node check for the browser tool
```

## Limits and disclaimer

- **Read-only.** This kit does not modify Paddle/Polar/Creem or your app database.
- **Not a fix.** Findings are leads for a human to confirm, not instructions to bulk-edit data.
- **Affected recurring value** is the recurring value attached to affected subscriptions, **not** lost revenue.
- Fictional sample data only. Do not commit real customer exports to this repository.
- This is not legal, tax, security or accounting advice.

## From the same project

- Free browser tool (runs locally in the page, no upload): https://mor-access-check.pages.dev/tool
- Free checklist: https://mor-access-check.pages.dev/checklist
- Fictional sample report: https://mor-access-check.pages.dev/sample-report
- Paddle active subscription, no access: https://mor-access-check.pages.dev/paddle-active-subscription-no-access
- Paddle webhook 200 but not unlocked: https://mor-access-check.pages.dev/paddle-webhook-200-not-unlocked
- Polar benefit not granted: https://mor-access-check.pages.dev/polar-benefit-not-granted
- Polar webhook 403 / signature verification: https://mor-access-check.pages.dev/polar-webhook-signature-403
- Paddle webhook signature verification failed: https://mor-access-check.pages.dev/paddle-webhook-signature-verification-failed
- Paddle webhook has no user ID (custom_data): https://mor-access-check.pages.dev/paddle-custom-data-missing-user-id
- Creem subscription active, no access: https://mor-access-check.pages.dev/creem-subscription-active-no-access
- Creem webhook signature verification failed: https://mor-access-check.pages.dev/creem-webhook-signature-verification-failed
- All guides index: https://mor-access-check.pages.dev/guides
- Paddle paused / past_due access policy: https://mor-access-check.pages.dev/paddle-paused-past-due-access
- Read-only audits and pricing ($49 / $149): https://mor-access-check.pages.dev/services
- Lemon Squeezy migration: 8 checks: https://mor-access-check.pages.dev/lemonsqueezy-migration-checklist
- Lemon Squeezy migration reconciliation ($149 one-time): https://mor-access-check.pages.dev/lemonsqueezy-migration-checklist (see `migration-checklist.md` in this repo for the 8 checks)

## License

MIT — see [`LICENSE`](LICENSE).

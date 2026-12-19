# Paddle / Polar / Creem entitlement reconciliation kit

A small, **read-only, local** toolkit for indie SaaS teams that sell subscriptions through a Merchant of Record (Paddle Billing, Polar, Creem, Lemon Squeezy migrations) and keep finding that billing and app access disagree.

- No API keys.
- No network calls.
- Standard-library Python 3 only.
- Your CSV exports never leave your machine.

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
```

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
├── field-card.md
├── sample-report.md
├── samples/
│   ├── sample_paddle_subscriptions.csv   # fictional
│   └── sample_app_access.csv             # fictional
├── scripts/
│   └── reconcile.py
└── tests/
    └── test_reconcile.py
```

## Limits and disclaimer

- **Read-only.** This kit does not modify Paddle/Polar/Creem or your app database.
- **Not a fix.** Findings are leads for a human to confirm, not instructions to bulk-edit data.
- **Affected recurring value** is the recurring value attached to affected subscriptions, **not** lost revenue.
- Fictional sample data only. Do not commit real customer exports to this repository.
- This is not legal, tax, security or accounting advice.

## From the same project

- Free checklist: https://mor-access-check.pages.dev/checklist
- Fictional sample report: https://mor-access-check.pages.dev/sample-report
- Paddle active subscription, no access: https://mor-access-check.pages.dev/paddle-active-subscription-no-access
- Paddle webhook 200 but not unlocked: https://mor-access-check.pages.dev/paddle-webhook-200-not-unlocked
- Polar benefit not granted: https://mor-access-check.pages.dev/polar-benefit-not-granted

## License

MIT — see [`LICENSE`](LICENSE).

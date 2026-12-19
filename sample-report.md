# Sample reconciliation report (fictional data)

> All data in this sample is fictional. No real keys, emails, customers or subscription IDs are included.

Provider: Paddle Billing (sandbox export)
App export: `sample_app_access.csv`
Report date: 2026-12-20
Mode: read-only comparison, local run

## Summary

| Item | Count |
|---|---|
| Paddle subscriptions checked | 12 |
| App access rows checked | 12 |
| Critical findings | 2 |
| Warnings | 2 |
| Pending (recent change) | 1 |

Affected recurring value: **$58.00 / month** across 2 critical findings. This is the recurring value attached to affected subscriptions, not lost revenue.

## Critical

### C1 — Active in Paddle, no access in app

- Subscription: `sub_01HABC0001` (fictional)
- Paddle status: `active`
- App access: no matching row
- Cause to check: no local row for this subscription; webhook may have failed or been processed before the user mapping existed.

Suggested checks:

1. Look up the customer in Paddle and compare the email with the app account.
2. Check webhook delivery logs for `subscription.created` and `subscription.updated`.
3. Grant access manually only after confirming the user identity.

### C2 — Canceled in Paddle, access still enabled

- Subscription: `sub_01HDEF0002` (fictional)
- Paddle status: `canceled`
- App access: `true`
- `scheduled_change.effective_at`: 2026-12-01 (already passed)

Suggested checks:

1. Confirm whether the cancellation took effect.
2. Remove access and record who changed it.
3. Check whether the app ignored `subscription.updated` or a late event overwrote the state.

## Warning

### W1 — Plan mismatch

- Paddle export maps this subscription to plan `pro`, app shows plan `starter`.
- Check the price ID mapping after the last pricing change.

### W2 — Local subscription missing in Paddle

- App has an active row with a subscription ID that Paddle does not return.
- Could be a deleted test record or a data entry error. Confirm before changing anything.

## Pending

### P1 — Recent change, not yet a finding

- Subscription updated 3 minutes before the export. It is inside the 10-minute observation window and is not reported as a mismatch.

## Next step

1. Fix C1 and C2 manually in your app.
2. Rerun the same comparison 24 hours later.
3. If the same issue returns, a periodic check may be worth it.

---

This sample was generated from fictional CSV files in [`samples/`](samples/) using [`scripts/reconcile.py`](scripts/reconcile.py).

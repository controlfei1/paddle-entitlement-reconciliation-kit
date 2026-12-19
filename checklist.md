# Paddle subscriptions vs app access: 10 checks before you add monitoring

*A read-only checklist for indie SaaS teams that sell subscriptions with Paddle Billing. No code changes, no writes, and nothing uploaded to a third-party dashboard.*

## 1. Can subscription events be traced back to a user?

Check whether checkout passes a user ID in `custom_data`, and whether the webhook handler persists the mapping between that user and the Paddle `customer_id` and `subscription.id`. If checkout allows anonymous payment, a payment can succeed with no user attached to it.

## 2. Does every `subscription.created` end with access granted for that user?

Compare the email or user ID on the Paddle customer with the account that gained access. HTTP 200 only proves your endpoint replied; it does not prove entitlement changed.

## 3. Do renewal, cancellation, pause and resume all map to the same access rule?

Paddle documents these statuses: `active`, `trialing`, `past_due`, `paused`, `canceled`. Decide what each means for access, then confirm the app applies that rule consistently.

`past_due` normally keeps access and prompts the customer to update payment details. `paused` and `canceled` usually stop access; if `scheduled_change.effective_at` is in the future, access should continue until that time.

## 4. Is the event ID stored so a retry cannot double-process?

At-least-once delivery means the same event can arrive more than once. Store `event_id` and skip events you have already processed.

## 5. Does an older event ever overwrite a newer state?

Compare `occurred_at`, not arrival time. If a handler trusts arrival order, a late retry can reopen a subscription that was cancelled.

## 6. Does a refund or chargeback revoke access?

Find the customer in Paddle, inspect a refund or chargeback path, and confirm the app removes access rather than only recording the refund.

## 7. Is a subscription missing from your app?

List active and trialing subscriptions in Paddle and check which ones have no matching local record. This catches webhooks that never arrived and checkouts that never created an account link.

## 8. Is access still granted for a subscription that is canceled, paused or expired?

This is the quiet leak: the customer stopped paying but the app still shows a paid plan. Check `status`, `scheduled_change.effective_at` and local `access` side by side.

## 9. Do product and price IDs match your plan rules?

Compare `items[].price.id` and `items[].price.product_id` in Paddle with the price or plan recorded in your app. A stale price ID can leave a paying customer on the wrong feature set.

## 10. Are recent changes excluded until propagation finishes?

Create a time window (for example, 10 minutes) and mark any subscription updated inside it as "pending". A just-canceled subscription is not necessarily a leak yet.

---

## What to do with the results

- Fix critical mismatches first. Do not bulk-edit Paddle or your database based only on a spreadsheet.
- Rerun the same check after the fix and compare.
- This checklist is not legal, financial or security advice. It does not guarantee recovery of any amount.

Interactive version: https://mor-access-check.pages.dev/checklist

# Field card: what a read-only reconciliation needs

You only need three things from any Merchant of Record: **which subscription it is, what state it is in, and what access your app granted**.

Always compare against the provider's documentation before relying on a field name. Field names below were checked in December 2026.

## Paddle Billing

Source: `GET /subscriptions` (read-only subscription permission)

| Purpose | Field | Notes |
|---|---|---|
| Subscription key | `id` | Primary key for matching |
| Customer | `customer_id` | Links to the app user |
| Status | `status`: `active`, `trialing`, `past_due`, `paused`, `canceled` | `past_due` normally keeps access; surface it in the report |
| Plan / price | `items[].price.id`, `items[].price.product_id` | Compare with the plan recorded in your app |
| Scheduled change | `scheduled_change.action`, `scheduled_change.effective_at` | A future cancel or pause should not revoke access early |
| Custom data | `custom_data` | Often stores the app user ID; subscription events may not carry every field from the original transaction |
| Updated time | `updated_at` | Use for the observation window around recent changes |
| Webhook dedupe | event `event_id` | Duplicate deliveries must not be processed twice |
| Webhook ordering | event `occurred_at` | Do not use arrival time to decide order |

Docs: https://developer.paddle.com/api-reference/subscriptions/list-subscriptions/

## Polar

Source: `GET /v1/customers/{id}/state` or `GET /v1/subscriptions/?external_customer_id=...`

- Customer state contains `active_subscriptions[]`, `granted_benefits[]`, `active_meters[]`.
- External user ID field: `external_id`.
- Subscription statuses include `active`, `trialing`, `past_due`, `canceled`, `paused`.
- Useful export fields: `id`, `status`, `customer_id`, `external_id`, `product_id`, `current_period_end`.

Docs: https://polar.sh/docs/integrate/customer-state

## Creem

Source: `GET /v1/subscriptions/search` (filter by status, customer_id)

- Subscription statuses include `active`, `trialing`, `past_due`, `scheduled_cancel`, `paused`, `unpaid`.
- Useful export fields: subscription `id`, `status`, `customer_id`, price/product identifier.
- Customers can carry an `external_id` linking back to the app user.
- `creem listen` only receives webhooks locally; it does not tell you whether access matches billing.

Docs: https://docs.creem.io/api-reference/endpoint/search-subscriptions

## App access export (ask your app for this CSV)

Minimum columns: `user_id`, `provider_subscription_id` (or `customer_id`), `access` (true/false), `plan`, `updated_at`.

## Limits to state in every report

- Read-only: never modify provider or app data.
- Records changed inside the observation window are marked **pending**, not mismatches.
- Do not estimate lost revenue; report the recurring value attached to affected subscriptions.
- Do not infer real access; trust the app export the user provides.

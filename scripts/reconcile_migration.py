#!/usr/bin/env python3
"""Read-only reconciliation for a Lemon Squeezy -> new MoR migration.

Compares three exports you already have:

    --source       Lemon Squeezy subscriptions export
    --destination  New provider subscriptions export (Paddle / Polar / Creem / Stripe)
    --access       Your app's access export

Standard library only. No network calls, no writes to your input files.

Quick start (fictional sample data):

    python3 scripts/reconcile_migration.py \
        --source samples/sample_lemonsqueezy_subscriptions.csv \
        --destination samples/sample_destination_subscriptions.csv \
        --access samples/sample_migration_app_access.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

# ---------------------------------------------------------------------------
# Status groups
# ---------------------------------------------------------------------------

# Lemon Squeezy statuses that should still have a live home in the new store.
SOURCE_RUNNING = {"active", "on_trial", "past_due", "paused"}

# Lemon Squeezy statuses that must not come back as active in the new store.
SOURCE_ENDED = {"cancelled", "expired", "unpaid"}

# New provider statuses that mean the customer is being billed there.
DEST_ACTIVE = {"active", "trialing", "past_due"}


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------

def parse_ts(value: str | None) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_bool(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def read_csv(path: str) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        rows: list[dict[str, str]] = []
        for raw in reader:
            rows.append({
                (key or "").strip(): (val or "").strip()
                for key, val in raw.items()
            })
        return rows


def norm_email(value: str | None) -> str:
    return (value or "").strip().lower()


# ---------------------------------------------------------------------------
# Core reconciliation
# ---------------------------------------------------------------------------

def reconcile_migration(
    source_rows: list[dict[str, str]],
    dest_rows: list[dict[str, str]],
    access_rows: list[dict[str, str]],
    tolerance_days: float = 3.0,
) -> dict[str, Any]:
    critical: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    dest_by_migrated: dict[str, list[dict[str, str]]] = defaultdict(list)
    dest_by_email: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in dest_rows:
        migrated = row.get("migrated_from", "")
        if migrated:
            dest_by_migrated[migrated].append(row)
        email = norm_email(row.get("customer_email"))
        if email:
            dest_by_email[email].append(row)

    app_by_sub: dict[str, dict[str, str]] = {}
    for row in access_rows:
        sid = row.get("subscription_id", "")
        if sid:
            app_by_sub[sid] = row

    matched_dest_ids: set[int] = set()

    def matched_for(source: dict[str, str]) -> list[dict[str, str]]:
        sid = source.get("subscription_id", "")
        email = norm_email(source.get("customer_email"))
        result: list[dict[str, str]] = []
        seen: set[int] = set()
        for row in dest_by_migrated.get(sid, []):
            if id(row) not in seen:
                seen.add(id(row))
                result.append(row)
        for row in dest_by_email.get(email, []):
            migrated = row.get("migrated_from", "")
            # An email match with a *different* migrated_from belongs to another
            # source subscription, not this one.
            if migrated and migrated != sid:
                continue
            if id(row) not in seen:
                seen.add(id(row))
                result.append(row)
        return result

    for source in source_rows:
        sid = source.get("subscription_id", "")
        email = norm_email(source.get("customer_email"))
        status = (source.get("status") or "").strip().lower()
        payment_method = (source.get("payment_method") or "").strip().lower()
        matches = matched_for(source)
        for row in matches:
            matched_dest_ids.add(id(row))

        active_matches = [
            row for row in matches
            if (row.get("status") or "").strip().lower() in DEST_ACTIVE
        ]

        if status in SOURCE_RUNNING:
            if not matches:
                if payment_method == "paypal":
                    warnings.append({
                        "type": "paypal_without_destination",
                        "source_subscription_id": sid,
                        "customer_email": email,
                        "source_status": status,
                        "payment_method": payment_method,
                        "detail": (
                            "PayPal subscription is still running in Lemon Squeezy and has "
                            "no destination subscription. PayPal cannot be migrated the same "
                            "way; plan a re-subscribe message before its renewal date."
                        ),
                        "checks": [
                            f"Note the Lemon Squeezy renewal date ({source.get('renews_at') or 'unknown'}).",
                            "List the PayPal subscriber separately and prepare a re-subscribe email.",
                            "Do not silently drop the subscription.",
                        ],
                    })
                else:
                    critical.append({
                        "type": "missing_in_destination",
                        "source_subscription_id": sid,
                        "customer_email": email,
                        "source_status": status,
                        "plan": source.get("plan", ""),
                        "renews_at": source.get("renews_at", ""),
                        "detail": (
                            "Subscription is still running in Lemon Squeezy but has no "
                            "matching row in the destination provider export."
                        ),
                        "checks": [
                            "Confirm whether this subscriber was intentionally left behind.",
                            "Import or recreate the subscription in the destination provider before the next renewal.",
                            "Re-check that the app grants access under the new subscription ID.",
                        ],
                    })
            elif len(active_matches) > 1:
                critical.append({
                    "type": "duplicate_active",
                    "source_subscription_id": sid,
                    "customer_email": email,
                    "source_status": status,
                    "destination_subscription_ids": [r.get("subscription_id", "") for r in active_matches],
                    "detail": (
                        f"{len(active_matches)} active destination subscriptions match this "
                        "customer while the Lemon Squeezy subscription is still running. "
                        "Duplicate renewal risk is the most expensive migration mistake."
                    ),
                    "checks": [
                        "Decide which destination subscription is the real one.",
                        "Cancel the duplicate in the destination provider and confirm no second charge.",
                        "Check whether the app is granting access from the wrong subscription ID.",
                    ],
                })

        if status in SOURCE_ENDED and active_matches:
            critical.append({
                "type": "cancelled_imported_active",
                "source_subscription_id": sid,
                "customer_email": email,
                "source_status": status,
                "ends_at": source.get("ends_at", ""),
                "destination_subscription_ids": [r.get("subscription_id", "") for r in active_matches],
                "detail": (
                    f"Subscription is '{status}' in Lemon Squeezy but active again in the "
                    "destination provider. A cancelled subscription should not come back."
                ),
                "checks": [
                    "Confirm the Lemon Squeezy end date is in the past.",
                    "Cancel the destination subscription and remove access at the correct time.",
                    "Check the import script for a status mapping error.",
                ],
            })

        # Renewal date preserved?
        renews_at = parse_ts(source.get("renews_at"))
        if renews_at is not None and matches:
            # Prefer the destination row linked via migrated_from, else the first.
            primary = next(
                (r for r in matches if r.get("migrated_from") == sid),
                matches[0],
            )
            period_end = parse_ts(primary.get("current_period_end"))
            if period_end is not None:
                shift_days = round((period_end - renews_at).total_seconds() / 86400, 1)
                if abs(shift_days) > tolerance_days:
                    warnings.append({
                        "type": "renewal_date_shifted",
                        "source_subscription_id": sid,
                        "customer_email": email,
                        "destination_subscription_id": primary.get("subscription_id", ""),
                        "source_renews_at": source.get("renews_at", ""),
                        "destination_current_period_end": primary.get("current_period_end", ""),
                        "shift_days": shift_days,
                        "detail": (
                            f"Destination period end is {shift_days:+g} days away from the "
                            f"Lemon Squeezy renewal date (tolerance: {tolerance_days:g} days). "
                            "A shifted date can cause early or late access loss."
                        ),
                        "checks": [
                            "Confirm the intended billing anchor date with the customer record.",
                            "Align the destination period end with the Lemon Squeezy renewal date.",
                            "Check whether timezone handling changed the date by one day.",
                        ],
                    })

    # Destination rows with no source subscription (new customers or data errors).
    for row in dest_rows:
        if id(row) in matched_dest_ids:
            continue
        warnings.append({
            "type": "destination_not_in_source",
            "destination_subscription_id": row.get("subscription_id", ""),
            "customer_email": norm_email(row.get("customer_email")),
            "destination_status": row.get("status", ""),
            "detail": (
                "Destination subscription has no matching Lemon Squeezy subscription "
                "(by migrated_from or customer email). Could be a new customer or a data error."
            ),
            "checks": [
                "Is this a customer who signed up directly on the new provider?",
                "If not, confirm how this row was created before changing anything.",
            ],
        })

    # Access continuity: destination active but app access missing/false.
    for row in dest_rows:
        status = (row.get("status") or "").strip().lower()
        if status not in DEST_ACTIVE:
            continue
        dsid = row.get("subscription_id", "")
        app_row = app_by_sub.get(dsid)
        if app_row is None:
            warnings.append({
                "type": "access_gap",
                "destination_subscription_id": dsid,
                "customer_email": norm_email(row.get("customer_email")),
                "detail": (
                    "Destination subscription is active but the app has no access row "
                    "for this subscription ID."
                ),
                "checks": [
                    "Check whether the app maps users by email or external ID instead of subscription ID.",
                    "Grant access under the new subscription ID and confirm the customer sees the paid plan.",
                ],
            })
        elif not parse_bool(app_row.get("access")):
            warnings.append({
                "type": "access_gap",
                "destination_subscription_id": dsid,
                "customer_email": norm_email(row.get("customer_email")),
                "app_access": False,
                "detail": (
                    "Destination subscription is active but the app access row says "
                    "access=false."
                ),
                "checks": [
                    "Check whether the webhook mapping from the new provider created the access row.",
                    "Confirm with the customer's migration window that access was continuous.",
                ],
            })

    for idx, item in enumerate(critical, start=1):
        item["id"] = f"C{idx}"
    for idx, item in enumerate(warnings, start=1):
        item["id"] = f"W{idx}"

    return {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "renewal_tolerance_days": tolerance_days,
        "summary": {
            "source_subscriptions_checked": len(source_rows),
            "destination_subscriptions_checked": len(dest_rows),
            "app_rows_checked": len(access_rows),
            "critical": len(critical),
            "warnings": len(warnings),
        },
        "critical": critical,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def render_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines: list[str] = []
    lines.append("# Migration reconciliation report")
    lines.append("")
    lines.append(f"- Generated at: {report['generated_at']}")
    lines.append(f"- Renewal date tolerance: {report['renewal_tolerance_days']:g} days")
    lines.append("- Mode: read-only local comparison")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append("| Item | Count |")
    lines.append("|---|---|")
    lines.append(f"| Lemon Squeezy subscriptions checked | {summary['source_subscriptions_checked']} |")
    lines.append(f"| Destination subscriptions checked | {summary['destination_subscriptions_checked']} |")
    lines.append(f"| App access rows checked | {summary['app_rows_checked']} |")
    lines.append(f"| Critical findings | {summary['critical']} |")
    lines.append(f"| Warnings | {summary['warnings']} |")
    lines.append("")
    lines.extend(_render_section("Critical", report["critical"]))
    lines.extend(_render_section("Warning", report["warnings"]))
    lines.append("## Limits")
    lines.append("")
    lines.append("- Read-only: this script never modifies Lemon Squeezy, the destination provider, or app data.")
    lines.append("- Not a migration service: you still switch checkout, webhooks and fulfillment.")
    lines.append("- Affected values are not a churn or revenue forecast.")
    lines.append("")
    return "\n".join(lines)


def _render_section(title: str, items: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = [f"## {title}", ""]
    if not items:
        lines.append("None.")
        lines.append("")
        return lines
    for item in items:
        kind = item.get("type", "")
        label = " ".join(part.capitalize() for part in kind.split("_"))
        lines.append(f"### {item['id']} — {label}")
        lines.append("")
        for key, value in item.items():
            if key in ("id", "type", "detail", "checks"):
                continue
            if value in (None, ""):
                continue
            if isinstance(value, bool):
                value = str(value).lower()
            lines.append(f"- {key}: `{value}`")
        lines.append(f"- detail: {item['detail']}")
        checks = item.get("checks") or []
        if checks:
            lines.append("")
            lines.append("Suggested checks:")
            lines.append("")
            for idx, check in enumerate(checks, start=1):
                lines.append(f"{idx}. {check}")
        lines.append("")
    return lines


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Read-only comparison for a Lemon Squeezy to new MoR migration: "
            "missing subscriptions, duplicate renewals, cancelled resurrections, "
            "shifted renewal dates, and access gaps. Runs locally; stdlib only."
        )
    )
    parser.add_argument("--source", required=True, help="Lemon Squeezy subscriptions export CSV")
    parser.add_argument("--destination", required=True, help="New provider subscriptions export CSV")
    parser.add_argument("--access", required=True, help="App access export CSV")
    parser.add_argument(
        "--tolerance-days",
        type=float,
        default=3.0,
        help="Allowed renewal date difference in days (default: 3)",
    )
    parser.add_argument(
        "--format",
        choices=["markdown", "json"],
        default="markdown",
        help="Output format (default: markdown)",
    )
    parser.add_argument("--output", default="", help="Write output to this file instead of stdout")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        source_rows = read_csv(args.source)
        dest_rows = read_csv(args.destination)
        access_rows = read_csv(args.access)
    except OSError as exc:
        print(f"error: could not read input: {exc}", file=sys.stderr)
        return 1

    report = reconcile_migration(
        source_rows,
        dest_rows,
        access_rows,
        tolerance_days=args.tolerance_days,
    )

    if args.format == "json":
        output = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    else:
        output = render_markdown(report)

    if args.output:
        with open(args.output, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(output)
    else:
        sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

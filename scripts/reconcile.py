#!/usr/bin/env python3
"""Read-only reconciliation between a Merchant-of-Record (MoR) subscription
export and your app's access export.

Standard library only. No network calls, no writes to your input files.

Quick start (fictional sample data):

    python3 scripts/reconcile.py \
        --subscriptions samples/sample_paddle_subscriptions.csv \
        --access samples/sample_app_access.csv \
        --now 2026-12-20T10:00:00Z

Run `python3 scripts/reconcile.py --help` for all options.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

# Statuses that normally keep paid access while the subscription is running.
ACTIVE_STATUSES = {"active", "trialing", "past_due"}

# Statuses that normally should not grant paid access.
INACTIVE_STATUSES = {"paused", "canceled", "canceled_expired", "unpaid", "expired"}


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------

def parse_ts(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp. Naive timestamps are treated as UTC."""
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


def parse_amount(value: str | None) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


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


def format_money(amount: float, currency: str) -> str:
    currency = (currency or "USD").upper()
    if currency == "USD":
        return f"${amount:.2f}"
    return f"{amount:.2f} {currency}"


# ---------------------------------------------------------------------------
# Core reconciliation
# ---------------------------------------------------------------------------

def reconcile(
    sub_rows: list[dict[str, str]],
    app_rows: list[dict[str, str]],
    now: datetime,
    window_minutes: int = 10,
) -> dict[str, Any]:
    """Compare subscription rows to app access rows and return a report dict."""
    window = timedelta(minutes=window_minutes)

    subs: dict[str, dict[str, str]] = {}
    for row in sub_rows:
        sid = row.get("subscription_id", "")
        if sid:
            subs[sid] = row

    app_by_sub: dict[str, dict[str, str]] = {}
    app_by_customer: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in app_rows:
        sid = row.get("subscription_id", "")
        if sid:
            app_by_sub[sid] = row
        cus = row.get("customer_id", "")
        if cus:
            app_by_customer[cus].append(row)

    matched_app_ids: set[int] = set()

    critical: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []

    critical_amounts: dict[str, float] = defaultdict(float)
    critical_currencies: dict[str, str] = {}

    for sid, sub in subs.items():
        status = (sub.get("status") or "").lower()
        customer_id = sub.get("customer_id", "")
        updated_at = parse_ts(sub.get("updated_at"))
        plan = sub.get("plan", "")
        price_id = sub.get("price_id", "")
        product_id = sub.get("product_id", "")

        app_row = app_by_sub.get(sid)
        if app_row is None and customer_id:
            candidates = app_by_customer.get(customer_id, [])
            app_row = candidates[0] if candidates else None

        if app_row is not None:
            matched_app_ids.add(id(app_row))

        # Anything changed inside the observation window is a pending item, not
        # a mismatch yet. This avoids flagging normal webhook propagation lag.
        if updated_at is not None and abs(now - updated_at) <= window:
            pending.append({
                "type": "recent_change",
                "subscription_id": sid,
                "customer_id": customer_id,
                "status": status,
                "updated_at": updated_at.isoformat().replace("+00:00", "Z"),
                "minutes_since_update": round((now - updated_at).total_seconds() / 60, 1),
                "detail": (
                    f"Updated {abs((now - updated_at).total_seconds() / 60):.1f} minutes "
                    f"before the export; inside the {window_minutes}-minute observation "
                    "window, so it is not counted as a mismatch."
                ),
            })
            continue

        expected_access = status in ACTIVE_STATUSES
        app_access = parse_bool(app_row.get("access")) if app_row is not None else None
        app_plan = (app_row.get("plan") or "") if app_row is not None else ""

        if expected_access and app_row is None:
            critical.append({
                "type": "active_no_access",
                "subscription_id": sid,
                "customer_id": customer_id,
                "status": status,
                "plan": plan,
                "price_id": price_id,
                "product_id": product_id,
                "detail": (
                    "Subscription is active in the billing export, but there is no "
                    "matching row in the app access export."
                ),
                "checks": [
                    "Look up the customer in the MoR dashboard and compare the email with the app account.",
                    "Check webhook delivery logs for subscription.created and subscription.updated.",
                    "Grant access manually only after confirming the user's identity.",
                ],
            })
            _add_critical_amount(sub, critical_amounts, critical_currencies)
        elif expected_access and app_row is not None and app_access is False:
            critical.append({
                "type": "active_access_disabled",
                "subscription_id": sid,
                "customer_id": customer_id,
                "status": status,
                "plan": plan,
                "price_id": price_id,
                "product_id": product_id,
                "app_access": False,
                "detail": (
                    "Subscription is active in the billing export, but the app access "
                    "row says access=false."
                ),
                "checks": [
                    "Check whether the app user mapping (email or external user ID) was stored correctly.",
                    "Check whether the last webhook for this subscription was processed or silently ignored.",
                    "Confirm with the customer before changing access.",
                ],
            })
            _add_critical_amount(sub, critical_amounts, critical_currencies)
        elif expected_access and app_row is not None and app_access is True:
            if plan and app_plan and plan.lower() != app_plan.lower():
                warnings.append({
                    "type": "plan_mismatch",
                    "subscription_id": sid,
                    "customer_id": customer_id,
                    "status": status,
                    "expected_plan": plan,
                    "app_plan": app_plan,
                    "price_id": price_id,
                    "product_id": product_id,
                    "detail": (
                        f"Billing export maps this subscription to plan '{plan}', but the "
                        f"app shows plan '{app_plan}'."
                    ),
                    "checks": [
                        "Check the product/price ID to plan mapping after the last pricing change.",
                        "Verify the customer can reach the features they paid for.",
                    ],
                })
        elif not expected_access and app_row is not None and app_access is True:
            critical.append({
                "type": "inactive_access_enabled",
                "subscription_id": sid,
                "customer_id": customer_id,
                "status": status,
                "plan": plan,
                "price_id": price_id,
                "product_id": product_id,
                "app_access": True,
                "detail": (
                    f"Subscription status is '{status}' in the billing export, but the app "
                    "access row still says access=true."
                ),
                "checks": [
                    "Confirm whether the cancellation or pause already took effect.",
                    "Remove access and record who changed it.",
                    "Check whether the app ignored subscription.updated or a late event overwrote the state.",
                ],
            })
            _add_critical_amount(sub, critical_amounts, critical_currencies)

    for row in app_rows:
        if id(row) in matched_app_ids:
            continue
        if parse_bool(row.get("access")):
            warnings.append({
                "type": "local_missing_in_paddle",
                "subscription_id": row.get("subscription_id", ""),
                "customer_id": row.get("customer_id", ""),
                "app_access": True,
                "app_plan": row.get("plan", ""),
                "detail": (
                    "The app grants access for a subscription or customer ID that was not "
                    "returned in the billing export."
                ),
                "checks": [
                    "Could be a deleted test record or a data entry error.",
                    "Check whether this is a legacy subscription from another provider.",
                    "Confirm before changing anything.",
                ],
            })

    def number_findings(items: list[dict[str, Any]], prefix: str) -> None:
        for idx, item in enumerate(items, start=1):
            item["id"] = f"{prefix}{idx}"

    number_findings(critical, "C")
    number_findings(warnings, "W")
    number_findings(pending, "P")

    recurring_value = None
    if critical_amounts:
        recurring_value = [
            {
                "currency": critical_currencies[c],
                "amount": round(amount, 2),
                "text": format_money(amount, c),
            }
            for c, amount in sorted(critical_amounts.items())
        ]

    report = {
        "generated_at": now.isoformat().replace("+00:00", "Z"),
        "observation_window_minutes": window_minutes,
        "summary": {
            "subscriptions_checked": len(sub_rows),
            "app_rows_checked": len(app_rows),
            "critical": len(critical),
            "warnings": len(warnings),
            "pending": len(pending),
        },
        "affected_recurring_value": recurring_value,
        "critical": critical,
        "warnings": warnings,
        "pending": pending,
    }
    return report


def _add_critical_amount(
    sub: dict[str, str],
    amounts: dict[str, float],
    currencies: dict[str, str],
) -> None:
    amount = parse_amount(sub.get("recurring_amount"))
    if amount is None:
        return
    currency = (sub.get("currency") or "USD").upper()
    amounts[currency] += amount
    currencies[currency] = currency


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def render_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines: list[str] = []
    lines.append("# Reconciliation report")
    lines.append("")
    lines.append(f"- Generated at: {report['generated_at']}")
    lines.append(f"- Observation window: {report['observation_window_minutes']} minutes")
    lines.append("- Mode: read-only local comparison")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append("| Item | Count |")
    lines.append("|---|---|")
    lines.append(f"| Subscriptions checked | {summary['subscriptions_checked']} |")
    lines.append(f"| App access rows checked | {summary['app_rows_checked']} |")
    lines.append(f"| Critical findings | {summary['critical']} |")
    lines.append(f"| Warnings | {summary['warnings']} |")
    lines.append(f"| Pending (recent change) | {summary['pending']} |")
    lines.append("")

    values = report.get("affected_recurring_value")
    if values:
        joined = ", ".join(v["text"] for v in values)
        lines.append(
            f"Affected recurring value: **{joined}** across "
            f"{summary['critical']} critical finding(s). This is the recurring value "
            "attached to affected subscriptions, not lost revenue."
        )
        lines.append("")

    lines.extend(_render_section("Critical", report["critical"]))
    lines.extend(_render_section("Warning", report["warnings"]))
    lines.extend(_render_section("Pending", report["pending"]))

    lines.append("## Limits")
    lines.append("")
    lines.append("- Read-only: this script never modifies billing or app data.")
    lines.append("- Recent changes inside the observation window are reported as pending.")
    lines.append("- Affected recurring value is not a lost-revenue estimate.")
    lines.append("- `access` is taken from your exported app data as-is.")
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
        for key in (
            "subscription_id",
            "customer_id",
            "status",
            "plan",
            "expected_plan",
            "app_plan",
            "app_access",
            "updated_at",
            "minutes_since_update",
        ):
            if key in item and item[key] not in (None, ""):
                value = item[key]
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
            "Read-only comparison between a Merchant-of-Record subscription CSV "
            "and an app access CSV. Runs locally; stdlib only."
        )
    )
    parser.add_argument("--subscriptions", required=True, help="Path to the subscription export CSV")
    parser.add_argument("--access", required=True, help="Path to the app access export CSV")
    parser.add_argument(
        "--window-minutes",
        type=int,
        default=10,
        help="Observation window for recent changes (default: 10)",
    )
    parser.add_argument(
        "--now",
        default="",
        help="Reference time for the observation window, ISO-8601 (default: current UTC)",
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
        sub_rows = read_csv(args.subscriptions)
        app_rows = read_csv(args.access)
    except OSError as exc:
        print(f"error: could not read input: {exc}", file=sys.stderr)
        return 1

    if args.now:
        try:
            now = parse_ts(args.now)
        except ValueError as exc:
            print(f"error: invalid --now timestamp: {exc}", file=sys.stderr)
            return 1
        if now is None:
            print("error: --now is empty", file=sys.stderr)
            return 1
    else:
        now = datetime.now(timezone.utc)

    report = reconcile(sub_rows, app_rows, now, window_minutes=args.window_minutes)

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

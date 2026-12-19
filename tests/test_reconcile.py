import importlib.util
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("reconcile", ROOT / "scripts" / "reconcile.py")
reconcile_mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reconcile_mod)


class SampleDataTest(unittest.TestCase):
    def setUp(self):
        self.subs = reconcile_mod.read_csv(
            str(ROOT / "samples" / "sample_paddle_subscriptions.csv")
        )
        self.apps = reconcile_mod.read_csv(
            str(ROOT / "samples" / "sample_app_access.csv")
        )
        self.now = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)

    def test_sample_summary(self):
        report = reconcile_mod.reconcile(self.subs, self.apps, self.now)
        self.assertEqual(report["summary"]["subscriptions_checked"], 12)
        self.assertEqual(report["summary"]["app_rows_checked"], 12)
        self.assertEqual(report["summary"]["critical"], 2)
        self.assertEqual(report["summary"]["warnings"], 2)
        self.assertEqual(report["summary"]["pending"], 1)

    def test_sample_finding_types(self):
        report = reconcile_mod.reconcile(self.subs, self.apps, self.now)
        self.assertEqual(
            {item["type"] for item in report["critical"]},
            {"active_no_access", "inactive_access_enabled"},
        )
        self.assertEqual(
            {item["type"] for item in report["warnings"]},
            {"plan_mismatch", "local_missing_in_paddle"},
        )
        self.assertEqual(report["affected_recurring_value"][0]["text"], "$58.00")

    def test_customer_id_fallback_match(self):
        subs = [{
            "subscription_id": "s1",
            "customer_id": "c1",
            "status": "active",
            "plan": "pro",
            "updated_at": "2026-12-01T00:00:00Z",
        }]
        apps = [{
            "user_id": "u1",
            "subscription_id": "",
            "customer_id": "c1",
            "access": "true",
            "plan": "pro",
            "updated_at": "2026-12-01T00:00:00Z",
        }]
        report = reconcile_mod.reconcile(subs, apps, self.now)
        self.assertEqual(report["summary"]["critical"], 0)
        self.assertEqual(report["summary"]["warnings"], 0)

    def test_markdown_render(self):
        report = reconcile_mod.reconcile(self.subs, self.apps, self.now)
        markdown = reconcile_mod.render_markdown(report)
        self.assertIn("## Critical", markdown)
        self.assertIn("C1", markdown)
        self.assertIn("$58.00", markdown)


if __name__ == "__main__":
    unittest.main()

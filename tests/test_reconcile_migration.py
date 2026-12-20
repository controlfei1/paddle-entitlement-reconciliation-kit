import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "reconcile_migration", ROOT / "scripts" / "reconcile_migration.py"
)
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class MigrationSampleTest(unittest.TestCase):
    def setUp(self):
        self.source = mod.read_csv(
            str(ROOT / "samples" / "sample_lemonsqueezy_subscriptions.csv")
        )
        self.dest = mod.read_csv(
            str(ROOT / "samples" / "sample_destination_subscriptions.csv")
        )
        self.access = mod.read_csv(
            str(ROOT / "samples" / "sample_migration_app_access.csv")
        )

    def test_sample_summary(self):
        report = mod.reconcile_migration(self.source, self.dest, self.access)
        s = report["summary"]
        self.assertEqual(s["source_subscriptions_checked"], 7)
        self.assertEqual(s["destination_subscriptions_checked"], 7)
        self.assertEqual(s["app_rows_checked"], 9)
        self.assertEqual(s["critical"], 3)
        self.assertEqual(s["warnings"], 4)

    def test_critical_types(self):
        report = mod.reconcile_migration(self.source, self.dest, self.access)
        self.assertEqual(
            sorted(item["type"] for item in report["critical"]),
            ["cancelled_imported_active", "duplicate_active", "missing_in_destination"],
        )

    def test_warning_types(self):
        report = mod.reconcile_migration(self.source, self.dest, self.access)
        self.assertEqual(
            sorted(item["type"] for item in report["warnings"]),
            [
                "access_gap",
                "destination_not_in_source",
                "paypal_without_destination",
                "renewal_date_shifted",
            ],
        )

    def test_renewal_shift_days(self):
        report = mod.reconcile_migration(self.source, self.dest, self.access)
        shifted = next(w for w in report["warnings"] if w["type"] == "renewal_date_shifted")
        self.assertEqual(shifted["source_subscription_id"], "LS-1002")
        self.assertEqual(shifted["shift_days"], 14.0)

    def test_markdown_render(self):
        report = mod.reconcile_migration(self.source, self.dest, self.access)
        md = mod.render_markdown(report)
        self.assertIn("# Migration reconciliation report", md)
        self.assertIn("## Critical", md)
        self.assertIn("C1", md)


if __name__ == "__main__":
    unittest.main()

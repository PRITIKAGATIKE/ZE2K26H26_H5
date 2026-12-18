
import unittest
from datetime import timedelta

import generate_visit_list as g


class TestVisitListEdgeCases(unittest.TestCase):

    def test_date_parsing(self):
        self.assertEqual(
            g.parse_date("2026-10-26").isoformat(),
            "2026-10-26"
        )
        self.assertIsNone(g.parse_date(""))
        self.assertIsNone(g.parse_date("invalid-date"))

    def test_vaccine_aliases(self):
        self.assertEqual(g.normalize_vaccine_name("penta1"), "Penta-1")
        self.assertEqual(g.normalize_vaccine_name("MR1"), "MR-1")
        self.assertEqual(g.normalize_vaccine_name("hepb0"), "HepB-0")

    def test_duplicate_vaccine_uses_earliest_date(self):
        result = g.read_vaccines(
            "Penta-1:2026-07-01;Penta-1:2026-06-01"
        )
        self.assertEqual(
            result["Penta-1"].isoformat(),
            "2026-06-01"
        )

    def test_td_dose_parsing(self):
        result = g.read_td_doses(
            "Td-1:2026-06-05;Td-2:2026-07-31"
        )
        self.assertIn("TD-1", result)
        self.assertIn("TD-2", result)
        self.assertNotIn("TD-BST", result)

    def test_bp_parsing(self):
        self.assertEqual(g.parse_bp_reading("175 / 105"), (175, 105))
        self.assertIsNone(g.parse_bp_reading("0/0"))
        self.assertIsNone(g.parse_bp_reading(""))
        self.assertIsNone(g.parse_bp_reading("unknown"))

    def test_due_today(self):
        items = []
        g.add_item(items, "TEST-1", "ANC-1", g.TODAY)
        self.assertEqual(items[0]["status"], "due_today")
        self.assertEqual(items[0]["priority"], 2)

    def test_six_day_horizon(self):
        items = []
        due = g.TODAY + timedelta(days=6)
        g.add_item(items, "TEST-2", "BP-followup", due)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["status"], "due_this_week")
        self.assertEqual(items[0]["priority"], 3)

    def test_seven_day_horizon_excluded(self):
        items = []
        due = g.TODAY + timedelta(days=7)
        g.add_item(items, "TEST-3", "BP-followup", due)
        self.assertEqual(len(items), 0)

    def test_grace_period_boundary(self):
        items = []

        # Exactly 28 days late: still due_today.
        g.add_item(
            items, "TEST-4", "Td-2",
            g.TODAY - timedelta(days=28)
        )
        self.assertEqual(items[0]["status"], "due_today")

        # 29 days late: overdue.
        g.add_item(
            items, "TEST-5", "Td-2",
            g.TODAY - timedelta(days=29)
        )
        self.assertEqual(items[1]["status"], "overdue")

    def test_high_risk_priority(self):
        items = []
        g.add_item(
            items, "TEST-6", "BP-followup",
            g.TODAY, high_risk=True
        )
        self.assertEqual(items[0]["priority"], 1)

    def test_high_risk_future_item_stays_priority_three(self):
        items = []
        g.add_item(
            items, "TEST-7", "BP-followup",
            g.TODAY + timedelta(days=2),
            high_risk=True
        )
        self.assertEqual(items[0]["priority"], 3)

    def test_force_overdue(self):
        items = []
        g.add_item(
            items, "TEST-8", "BP-followup",
            g.TODAY, force_overdue=True
        )
        self.assertEqual(items[0]["status"], "overdue")


if __name__ == "__main__":
    unittest.main(verbosity=2)

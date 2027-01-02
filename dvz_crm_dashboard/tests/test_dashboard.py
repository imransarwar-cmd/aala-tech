from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged("post_install", "-at_install")
class TestCrmDashboard(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.seller = new_test_user(
            cls.env, login="dvz_dashboard_test_seller",
            groups="base.group_user,sales_team.group_sale_salesman",
        )
        cls.portal = new_test_user(
            cls.env, login="dvz_dashboard_test_portal",
            groups="base.group_portal",
        )
        cls.lead = cls.env["crm.lead"].create({
            "name": "DVZ dashboard integration fixture",
            "type": "opportunity", "user_id": cls.seller.id,
            "company_id": cls.env.company.id,
            "date_deadline": fields.Date.context_today(
                cls.env["crm.lead"].with_context(tz="Asia/Riyadh")
            ),
        })

    def test_query_and_count_match_native_scope(self):
        model = self.env["crm.lead"].with_user(self.seller)
        snapshot = model.dvz_dashboard_snapshot({"query": "DVZ dashboard integration fixture"})
        self.assertIn(self.lead.id, [r["id"] for r in snapshot["rows"]])
        self.assertEqual(snapshot["total"], model.with_context(active_test=False).search_count(snapshot["domain"]))
        self.assertEqual(sum(t["count"] for t in snapshot["workload"]), snapshot["open_count"])
        self.assertTrue(all(sum(t["parts"]) == t["count"] for t in snapshot["workload"]))
        self.assertEqual(sum(t["count"] for t in snapshot["charts"]["sales"]), snapshot["open_count"])
        all_active = model.dvz_dashboard_snapshot({"filter": "all"})
        self.assertEqual(sum(t["count"] for t in all_active["charts"]["stage"]), all_active["total"])

    def test_only_permitted_rows_even_with_unrecognized_options(self):
        model = self.env["crm.lead"].with_user(self.seller)
        snapshot = model.dvz_dashboard_snapshot({
            "filter": "not_a_filter", "domain": [(1, "=", 1)],
            "offset": -100, "team": "not an integer",
        })
        found = model.with_context(active_test=False).search(snapshot["domain"])
        self.assertTrue(set(x["id"] for x in snapshot["rows"]).issubset(set(found.ids)))
        self.assertEqual(snapshot["filter"], "all")

    def test_portal_denied(self):
        with self.assertRaises(AccessError):
            self.env["crm.lead"].with_user(self.portal).dvz_dashboard_snapshot()

    def test_read_only(self):
        before = self.lead.write_date
        self.env["crm.lead"].with_user(self.seller).dvz_dashboard_snapshot()
        self.lead.invalidate_recordset()
        self.assertEqual(self.lead.write_date, before)

    def test_crm_default_landing_action(self):
        root = self.env.ref("crm.crm_menu_root")
        dashboard = self.env.ref("dvz_crm_dashboard.action_dashboard")
        self.assertEqual(root.action, dashboard)
        self.assertEqual(self.env.ref("dvz_crm_dashboard.menu_dashboard").sequence, 0)

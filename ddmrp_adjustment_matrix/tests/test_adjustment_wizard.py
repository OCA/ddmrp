# Copyright 2026 ForgeFlow S.L. (https://www.forgeflow.com)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import Command
from odoo.exceptions import ValidationError

from odoo.addons.ddmrp_adjustment.tests.test_common import TestDDMRPAdjustmentCommon


class TestAdjustmentWizard(TestDDMRPAdjustmentCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.buffer_maintainer = cls._create_user(
            "buffer_maintainer",
            [cls.env.ref("stock.group_stock_user"), cls.group_buffer_manager],
        )

    def _create_adjustment_wizard(self, number_of_periods, day=1):
        date_start = date(self.now.year, self.now.month, day)
        date_end = (
            date_start + relativedelta(months=number_of_periods) - relativedelta(days=1)
        )
        wiz = self.env["ddmrp.adjustment.sheet"].create(
            {
                "date_start": date_start,
                "date_end": date_end,
                "date_range_type_id": self.month_date_range_type.id,
            }
        )
        wiz.buffer_ids = [Command.link(self.buffer.id)]
        wiz.action_refresh()
        return wiz

    def test_adjustment_generation(self):
        wiz = self._create_adjustment_wizard(3)
        self.assertEqual(len(wiz.line_ids), 0)
        wiz.apply_daf = True
        wiz.apply_ltaf = True
        wiz.action_refresh()
        self.assertEqual(len(wiz.line_ids), 6)

        next_month = self.now + relativedelta(months=1)
        following_month = self.now + relativedelta(months=2)
        values = {
            "DAF": {
                getattr(self, f"month_{self.now.year}_{self.now.month}"): 1.5,
                getattr(self, f"month_{next_month.year}_{next_month.month}"): 2,
                getattr(
                    self, f"month_{following_month.year}_{following_month.month}"
                ): 1.8,
            },
            "LTAF": {
                getattr(self, f"month_{self.now.year}_{self.now.month}"): 2,
                getattr(self, f"month_{next_month.year}_{next_month.month}"): 2.5,
                getattr(
                    self, f"month_{following_month.year}_{following_month.month}"
                ): 2,
            },
        }
        for line in wiz.line_ids:
            line.value = values.get(line.factor).get(line.date_range_id)

        demand_adjustment_ids = wiz.button_validate().get("domain")[0][2]
        self.assertEqual(len(demand_adjustment_ids), 6)
        adjustments = self.env["ddmrp.adjustment"].browse(demand_adjustment_ids)
        for adj in adjustments:
            self.assertEqual(adj.buffer_id, self.buffer)
            if adj.adjustment_type == "DAF":
                self.assertEqual(adj.value, values.get("DAF").get(adj.date_range_id))
            if adj.adjustment_type == "LTAF":
                self.assertEqual(adj.value, values.get("LTAF").get(adj.date_range_id))

    def test_all_factors(self):
        wiz = self._create_adjustment_wizard(1)
        wiz.write(
            {
                "apply_daf": True,
                "apply_ltaf": True,
                "apply_rzaf": True,
                "apply_yzaf": True,
                "apply_gzaf": True,
            }
        )
        action = wiz.action_refresh()
        self.assertEqual(action["res_id"], wiz.id)
        self.assertEqual(
            set(wiz.line_ids.mapped("factor")), {"DAF", "LTAF", "RZAF", "YZAF", "GZAF"}
        )
        self.assertEqual(
            wiz.line_ids.date_range_id,
            getattr(self, f"month_{self.now.year}_{self.now.month}"),
        )

    def test_period_containing_start_date(self):
        wiz = self._create_adjustment_wizard(2, day=15)
        wiz.apply_daf = True
        wiz.action_refresh()
        next_month = self.now + relativedelta(months=1)
        following_month = self.now + relativedelta(months=2)
        self.assertEqual(
            wiz.line_ids.date_range_id,
            getattr(self, f"month_{self.now.year}_{self.now.month}")
            | getattr(self, f"month_{next_month.year}_{next_month.month}")
            | getattr(self, f"month_{following_month.year}_{following_month.month}"),
        )

    def test_refresh_without_buffers(self):
        wiz = self._create_adjustment_wizard(1)
        wiz.apply_daf = True
        wiz.action_refresh()
        self.assertTrue(wiz.line_ids)
        wiz.buffer_ids = [Command.clear()]
        self.assertFalse(wiz.action_refresh())
        self.assertFalse(wiz.line_ids)

    def test_start_date_after_end_date(self):
        with self.assertRaisesRegex(ValidationError, "start date cannot be later"):
            self.env["ddmrp.adjustment.sheet"].create(
                {
                    "date_start": date(self.now.year + 1, 2, 1),
                    "date_end": date(self.now.year + 1, 1, 1),
                    "date_range_type_id": self.month_date_range_type.id,
                }
            )

    def test_validate_without_buffers(self):
        wiz = self._create_adjustment_wizard(1)
        wiz.apply_daf = True
        wiz.action_refresh()
        wiz.buffer_ids = [Command.clear()]
        with self.assertRaisesRegex(ValidationError, "at least one buffer"):
            wiz.button_validate()

    def test_validate_without_factors(self):
        wiz = self._create_adjustment_wizard(1)
        with self.assertRaisesRegex(ValidationError, "at least one factor"):
            wiz.button_validate()

    def test_buffer_maintainer_creates_adjustments(self):
        self.env.invalidate_all()
        Sheet = self.env["ddmrp.adjustment.sheet"].with_user(self.buffer_maintainer)
        wiz = Sheet.create(
            {
                "date_start": date(self.now.year, self.now.month, 1),
                "date_end": date(self.now.year, self.now.month, 1)
                + relativedelta(months=1, days=-1),
                "date_range_type_id": self.month_date_range_type.id,
                "buffer_ids": [Command.link(self.buffer.id)],
                "apply_daf": True,
            }
        )
        wiz.action_refresh()
        wiz.line_ids.value = 1.5
        adjustment_ids = wiz.button_validate()["domain"][0][2]
        adjustments = self.env["ddmrp.adjustment"].browse(adjustment_ids)
        self.assertEqual(len(adjustments), 1)
        self.assertEqual(adjustments.create_uid, self.buffer_maintainer)
        self.assertEqual(adjustments.value, 1.5)

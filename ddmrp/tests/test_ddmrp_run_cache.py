# Copyright 2026 ForgeFlow S.L. (http://www.forgeflow.com)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).

from datetime import timedelta
from unittest.mock import patch

from odoo import fields

from odoo.addons.ddmrp.models.stock_buffer import DdmrpRunCache

from .common import TestDdmrpCommon

BUFFER_FIELDS = [
    "product_location_qty_available_not_res",
    "dlt",
    "incoming_dlt_qty",
    "incoming_outside_dlt_qty",
    "qualified_demand",
    "net_flow_position",
    "net_flow_position_percent",
    "planning_priority_level",
    "execution_priority_level",
]


class TestDdmrpRunCache(TestDdmrpCommon):
    def _buffer_values(self, buffers):
        buffers.invalidate_recordset()
        return {
            buffer.name: {name: buffer[name] for name in BUFFER_FIELDS}
            for buffer in buffers
        }

    def _uses_compute_quantities_dict(self, buffer, **context):
        Product = type(self.productModel)
        with patch.object(
            Product,
            "_compute_quantities_dict",
            autospec=True,
            side_effect=Product._compute_quantities_dict,
        ) as compute_quantities_dict:
            buffer.with_context(
                ddmrp_run_cache=DdmrpRunCache(), **context
            ).cron_actions()
        return compute_quantities_dict.called

    def test_01_run_cache_same_values(self):
        """cron_ddmrp, with its run cache, gives each buffer the values its own
        refresh gives without the cache."""
        now = fields.Datetime.now()
        self.create_pickinginA(now + timedelta(days=5), 20)
        self.create_pickinginA(now + timedelta(days=100), 30)
        self.create_pickingoutA(now + timedelta(days=1), 15)
        buffers = self.bufferModel.search([])
        for buffer in buffers:
            buffer.cron_actions()
        expected = self._buffer_values(buffers)
        self.assertEqual(expected[self.buffer_a.name]["incoming_dlt_qty"], 20.0)
        self.assertEqual(expected[self.buffer_a.name]["incoming_outside_dlt_qty"], 30.0)
        self.bomModel.invalidate_model(["dlt"])
        cache = DdmrpRunCache()
        self.bufferModel.with_context(ddmrp_run_cache=cache).cron_ddmrp()
        self.assertEqual(self._buffer_values(buffers), expected)
        self.assertTrue(cache.bom)
        self.assertTrue(cache.bom_dlt)
        self.assertTrue(cache.bom_path)

    def test_02_run_cache_quantity_from_quants(self):
        """In a run, the quantity on hand comes from the quants, unless the
        context asks for more than a location."""
        self.assertFalse(self._uses_compute_quantities_dict(self.buffer_a))
        owner = self.env.ref("base.main_partner")
        self.assertTrue(
            self._uses_compute_quantities_dict(self.buffer_a, owner_id=owner.id)
        )

    def test_03_run_cache_kit(self):
        """The quantity on hand of a kit comes from its components."""
        self.bomModel.create(
            {
                "product_tmpl_id": self.product_purchased.product_tmpl_id.id,
                "type": "phantom",
                "bom_line_ids": [
                    fields.Command.create(
                        {"product_id": self.product_purchased_2.id, "product_qty": 1}
                    )
                ],
            }
        )
        self.assertTrue(self._uses_compute_quantities_dict(self.buffer_purchase))

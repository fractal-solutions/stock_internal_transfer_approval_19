from odoo.tests import common
from odoo.exceptions import UserError


class TestTransferApproval(common.TransactionCase):
    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.Product = self.env["product.product"]
        self.Location = self.env["stock.location"]
        self.Warehouse = self.env["stock.warehouse"]
        self.Picking = self.env["stock.picking"]
        self.Request = self.env["stock.transfer.request"]
        self.Users = self.env["res.users"]

        self.group_io = self.env.ref(
            "stock_internal_transfer_approval.group_warehouse_inventory_officer"
        )
        self.group_manager = self.env.ref(
            "stock_internal_transfer_approval.group_stock_transfer_request_manager"
        )

        # Create two warehouses in the same company
        self.wh1 = self.Warehouse.create(
            {
                "name": "WH A",
                "code": "WHA",
                "company_id": self.company.id,
            }
        )
        self.wh2 = self.Warehouse.create(
            {
                "name": "WH B",
                "code": "WHB",
                "company_id": self.company.id,
            }
        )

        # Create a transit location mapped to destination warehouse
        self.transit = self.Location.create(
            {
                "name": "Inter-warehouse/To WH B",
                "usage": "transit",
                "interwarehouse_dest_warehouse_id": self.wh2.id,
                "company_id": self.company.id,
            }
        )

        # Create users
        self.io_src = self._create_user(
            "io_src",
            [self.group_io.id],
            home_wh=self.wh1,
        )
        self.io_dest = self._create_user(
            "io_dest",
            [self.group_io.id],
            home_wh=self.wh2,
        )
        self.manager = self._create_user(
            "mgr",
            [self.group_manager.id],
            home_wh=self.wh1,
        )

        # Assign inventory managers to warehouses
        self.wh1.inventory_manager_id = self.manager
        self.wh2.inventory_manager_id = self.manager

        # Create a storable product
        self.product = self.Product.create(
            {
                "name": "Test Product",
                "type": "product",
            }
        )

        # Put stock in source warehouse
        self._set_stock(self.product, self.wh1.lot_stock_id, 10.0)

    def _create_user(self, login, groups, home_wh):
        return self.Users.with_context(no_reset_password=True).create(
            {
                "name": login,
                "login": login,
                "email": f"{login}@example.com",
                "groups_id": [(6, 0, groups)],
                "home_warehouse_id": home_wh.id,
            }
        )

    def _set_stock(self, product, location, qty):
        self.env["stock.quant"]._update_available_quantity(
            product, location, qty
        )

    def _create_request(self):
        req = self.Request.create(
            {
                "requested_by_id": self.io_dest.id,
                "source_warehouse_id": self.wh1.id,
                "dest_warehouse_id": self.wh2.id,
                "company_id": self.company.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.product.id,
                            "product_uom_id": self.product.uom_id.id,
                            "product_qty": 1.0,
                        },
                    )
                ],
            }
        )
        return req

    def test_outgoing_requires_source_manager_approval(self):
        req = self._create_request()
        req.action_submit()

        # Source IO validates availability
        req.with_user(self.io_src).action_validate_availability()

        # Manager approves request and creates outgoing picking
        req.with_user(self.manager).action_approve()
        picking_out = req.picking_out_id
        self.assertTrue(picking_out)
        self.assertEqual(picking_out.picking_type_code, "outgoing")
        self.assertEqual(picking_out.approval_state, "approved")

    def test_incoming_requires_destination_manager_approval(self):
        req = self._create_request()
        req.action_submit()
        req.with_user(self.io_src).action_validate_availability()
        req.with_user(self.manager).action_approve()

        # Simulate incoming picking created by push rule
        incoming_type = self.env["stock.picking.type"].search(
            [
                ("warehouse_id", "=", self.wh2.id),
                ("code", "=", "incoming"),
            ],
            limit=1,
        )
        picking_in = self.Picking.create(
            {
                "picking_type_id": incoming_type.id,
                "location_id": self.transit.id,
                "location_dest_id": self.wh2.lot_stock_id.id,
                "company_id": self.company.id,
                "origin": req.name,
            }
        )
        picking_in._link_request_from_origin()
        picking_in._apply_request_defaults()
        picking_in._ensure_pending_if_required()

        self.assertTrue(picking_in.approval_required)
        self.assertEqual(picking_in.approval_state, "pending")

        # Validation should be blocked without approval
        with self.assertRaises(UserError):
            picking_in.button_validate()

        # Approve as destination manager
        picking_in.with_user(self.manager).action_approve_transfer()
        self.assertEqual(picking_in.approval_state, "approved")

    def test_manual_interwarehouse_transfer_allowed(self):
        # Manual internal picking across warehouses should use normal flow
        pick_type = self.env["stock.picking.type"].search(
            [
                ("warehouse_id", "=", self.wh1.id),
                ("code", "=", "internal"),
            ],
            limit=1,
        )
        picking = self.Picking.create(
            {
                "picking_type_id": pick_type.id,
                "location_id": self.wh1.lot_stock_id.id,
                "location_dest_id": self.transit.id,
                "company_id": self.company.id,
            }
        )
        # No custom blocking should be applied to manual pickings.
        picking._check_manual_interwarehouse()

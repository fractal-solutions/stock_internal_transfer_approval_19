from odoo import fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    home_warehouse_id = fields.Many2one(
        "stock.warehouse",
        string="Home Warehouse",
        help="Primary warehouse for this user.",
    )
    allowed_request_warehouse_ids = fields.Many2many(
        "stock.warehouse",
        string="Allowed Source Warehouses",
        help="Warehouses this user can request stock from.",
    )


from odoo import fields, models


class StockWarehouse(models.Model):
    _inherit = "stock.warehouse"

    inventory_manager_id = fields.Many2one(
        "res.users",
        string="Inventory Manager",
        help=(
            "Approver for inter-warehouse stock transfer validations involving "
            "this warehouse."
        ),
    )

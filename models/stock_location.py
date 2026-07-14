from odoo import fields, models


class StockLocation(models.Model):
    _inherit = "stock.location"

    interwarehouse_dest_warehouse_id = fields.Many2one(
        "stock.warehouse",
        string="Inter-warehouse Destination Warehouse",
        help=(
            "For transit locations used in inter-warehouse transfers (e.g. "
            "'Inter-warehouse/To X'), set which warehouse is the destination. "
            "This lets the approval workflow identify the receiving warehouse."
        ),
    )


from odoo import fields, models


class StockTransferRequest(models.Model):
    _inherit = "stock.transfer.request"

    pos_replenishment_config_id = fields.Many2one(
        "stock.pos.replenishment.config",
        string="POS Replenishment Config",
        copy=False,
        readonly=True,
        index=True,
    )
    replenishment_window_start = fields.Datetime(
        copy=False,
        readonly=True,
    )
    replenishment_window_end = fields.Datetime(
        copy=False,
        readonly=True,
    )


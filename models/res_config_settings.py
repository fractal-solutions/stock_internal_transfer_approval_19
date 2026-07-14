from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    pos_replenishment_enabled = fields.Boolean(
        string="Enable POS Replenishment Requests",
        config_parameter=(
            "stock_internal_transfer_approval.pos_replenishment_enabled"
        ),
        help=(
            "Globally enable the POS replenishment scheduler that creates "
            "inter-warehouse transfer requests."
        ),
    )


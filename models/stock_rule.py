from odoo import models


class StockRule(models.Model):
    _inherit = "stock.rule"

    def _run_push(self, *args, **kwargs):
        # Odoo versions differ; first arg is usually a stock.move recordset.
        moves = args[0] if args else None
        res = super(
            StockRule,
            self.with_context(allow_interwarehouse_request=True),
        )._run_push(*args, **kwargs)
        created_moves = self.env["stock.move"]
        if res and getattr(res, "_name", None) == "stock.move":
            created_moves |= res
        if moves and moves._name == "stock.move":
            created_moves |= moves.mapped("move_dest_ids")
        dest_pickings = created_moves.mapped("picking_id")
        for picking in dest_pickings:
            if picking.transfer_request_id:
                continue
            req = picking.move_ids.move_orig_ids.mapped(
                "picking_id.transfer_request_id"
            )[:1]
            if req:
                picking.sudo().write({"transfer_request_id": req.id})
                picking._apply_request_defaults()
        return res


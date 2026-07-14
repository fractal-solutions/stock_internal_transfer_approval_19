from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.float_utils import float_round


class StockTransferRequestReplenishmentWizard(models.TransientModel):
    _name = "stock.transfer.request.replenishment.wizard"
    _description = "Populate Transfer Request From Sales"

    request_id = fields.Many2one(
        "stock.transfer.request",
        required=True,
        readonly=True,
    )
    source_type = fields.Selection(
        [
            ("sale", "Sales Orders"),
            ("pos", "POS Orders"),
        ],
        required=True,
        default="sale",
    )
    period_preset = fields.Selection(
        [
            ("1", "Last 1 Day"),
            ("2", "Last 2 Days"),
            ("7", "Last 1 Week"),
            ("14", "Last 2 Weeks"),
            ("30", "Last 1 Month"),
            ("custom", "Custom Period"),
        ],
        required=True,
        default="1",
    )
    date_start = fields.Datetime(required=True)
    date_end = fields.Datetime(required=True)
    partner_id = fields.Many2one(
        "res.partner",
        string="Customer",
        help="Only include Sales Orders for this customer and its contacts.",
    )
    salesperson_id = fields.Many2one(
        "res.users",
        string="Salesperson",
    )
    pos_config_ids = fields.Many2many(
        "pos.config",
        "stock_transfer_replenishment_wizard_pos_config_rel",
        "wizard_id",
        "pos_config_id",
        string="POS Shops",
    )
    update_mode = fields.Selection(
        [
            ("replace", "Replace Existing Lines"),
            ("merge", "Merge With Existing Lines"),
        ],
        required=True,
        default="replace",
    )
    min_line_qty = fields.Float(
        string="Minimum Line Quantity",
        default=0.0,
    )

    @api.model
    def default_get(self, fields_list):
        vals = super().default_get(fields_list)
        request = self.env["stock.transfer.request"].browse(
            self.env.context.get("active_id")
        )
        if request:
            vals["request_id"] = request.id
        end_dt = fields.Datetime.now()
        vals.setdefault("date_end", end_dt)
        vals.setdefault("date_start", end_dt - timedelta(days=1))
        return vals

    @api.onchange("period_preset")
    def _onchange_period_preset(self):
        for wizard in self:
            if wizard.period_preset == "custom":
                continue
            end_dt = fields.Datetime.now()
            wizard.date_end = end_dt
            wizard.date_start = end_dt - timedelta(days=int(wizard.period_preset))

    def action_populate(self):
        self.ensure_one()
        request = self.request_id
        if request.state not in ("draft", "submitted", "availability_validated"):
            raise UserError(
                _(
                    "You can only populate replenishment lines before approval, "
                    "because approval creates the stock pickings."
                )
            )
        if self.date_start >= self.date_end:
            raise UserError(_("Start date must be before end date."))

        demand_map = (
            self._collect_sale_quantities()
            if self.source_type == "sale"
            else self._collect_pos_quantities()
        )
        if not demand_map:
            raise UserError(_("No sold storable products were found for this period."))

        self._apply_demand_map(demand_map)
        request.write(
            {
                "replenishment_source": self.source_type,
                "replenishment_window_start": self.date_start,
                "replenishment_window_end": self.date_end,
            }
        )
        request.message_post(
            body=_("Replenishment lines populated from %(source)s sales between %(start)s and %(end)s.")
            % {
                "source": dict(self._fields["source_type"].selection).get(self.source_type),
                "start": self.date_start,
                "end": self.date_end,
            }
        )
        return {"type": "ir.actions.act_window_close"}

    def _collect_sale_quantities(self):
        self.ensure_one()
        domain = [
            ("order_id.company_id", "=", self.request_id.company_id.id),
            ("order_id.state", "in", ("sale", "done")),
            ("order_id.date_order", ">=", self.date_start),
            ("order_id.date_order", "<=", self.date_end),
            ("product_id.type", "=", "product"),
        ]
        if self.partner_id:
            domain.append(("order_id.partner_id", "child_of", self.partner_id.id))
        if self.salesperson_id:
            domain.append(("order_id.user_id", "=", self.salesperson_id.id))

        demand_map = {}
        sale_lines = self.env["sale.order.line"].sudo().search(domain)
        for line in sale_lines:
            if getattr(line, "display_type", False):
                continue
            product = line.product_id
            qty = line.product_uom._compute_quantity(
                line.product_uom_qty,
                product.uom_id,
            )
            if qty <= 0:
                continue
            demand_map[product.id] = demand_map.get(product.id, 0.0) + qty
        return self._round_demand_map(demand_map)

    def _collect_pos_quantities(self):
        self.ensure_one()
        if not self.pos_config_ids:
            raise UserError(_("Select at least one POS shop."))

        domain = [
            ("order_id.company_id", "=", self.request_id.company_id.id),
            ("order_id.config_id", "in", self.pos_config_ids.ids),
            ("order_id.state", "in", ("paid", "done", "invoiced")),
            ("order_id.date_order", ">=", self.date_start),
            ("order_id.date_order", "<=", self.date_end),
            ("product_id.type", "=", "product"),
        ]
        grouped = self.env["pos.order.line"].sudo().read_group(
            domain,
            fields=["qty:sum", "product_id"],
            groupby=["product_id"],
        )
        demand_map = {}
        for row in grouped:
            product_data = row.get("product_id")
            if not product_data:
                continue
            qty = row.get("qty", 0.0) or 0.0
            if qty <= 0:
                continue
            demand_map[product_data[0]] = qty
        return self._round_demand_map(demand_map)

    def _round_demand_map(self, demand_map):
        Product = self.env["product.product"].sudo()
        rounded = {}
        for product_id, qty in demand_map.items():
            product = Product.browse(product_id)
            rounded_qty = float_round(
                qty,
                precision_rounding=product.uom_id.rounding,
                rounding_method="UP",
            )
            if rounded_qty <= max(self.min_line_qty, 0.0):
                continue
            rounded[product_id] = rounded_qty
        return rounded

    def _apply_demand_map(self, demand_map):
        self.ensure_one()
        request = self.request_id
        if self.update_mode == "replace":
            request.line_ids.unlink()

        existing_by_product = {
            line.product_id.id: line
            for line in request.line_ids
            if not line.is_excluded
        }
        Product = self.env["product.product"].sudo()
        for product_id, qty in demand_map.items():
            product = Product.browse(product_id)
            if product_id in existing_by_product:
                line = existing_by_product[product_id]
                line.write(
                    {
                        "product_qty": (
                            line.product_qty + qty
                            if self.update_mode == "merge"
                            else qty
                        ),
                        "product_uom_id": product.uom_id.id,
                        "is_excluded": False,
                    }
                )
                continue
            self.env["stock.transfer.request.line"].create(
                {
                    "request_id": request.id,
                    "product_id": product.id,
                    "product_uom_id": product.uom_id.id,
                    "product_qty": qty,
                    "change_indicator": (
                        "new" if request.state != "draft" else "unchanged"
                    ),
                }
            )

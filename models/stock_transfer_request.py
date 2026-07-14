from odoo import _, api, fields, models
from odoo.exceptions import UserError


class StockTransferRequest(models.Model):
    _name = "stock.transfer.request"
    _description = "Stock Transfer Request"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "create_date desc, id desc"

    name = fields.Char(
        default="/",
        copy=False,
        readonly=True,
    )
    active = fields.Boolean(
        default=True,
    )
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("submitted", "Submitted"),
            ("availability_validated", "Availability Validated"),
            ("approved", "Approved"),
            ("received", "Received"),
            ("acknowledged", "Acknowledged"),
            ("cancelled", "Cancelled"),
        ],
        default="draft",
        tracking=True,
    )
    requested_by_id = fields.Many2one(
        "res.users",
        default=lambda self: self.env.user,
        readonly=True,
    )
    source_warehouse_id = fields.Many2one(
        "stock.warehouse",
        tracking=True,
    )
    dest_warehouse_id = fields.Many2one(
        "stock.warehouse",
        required=True,
        tracking=True,
        default=lambda self: self._default_dest_warehouse(),
    )
    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
    )
    line_ids = fields.One2many(
        "stock.transfer.request.line",
        "request_id",
        string="Lines",
        copy=True,
    )
    picking_out_id = fields.Many2one(
        "stock.picking",
        copy=False,
        readonly=True,
    )
    picking_in_id = fields.Many2one(
        "stock.picking",
        copy=False,
        readonly=True,
    )
    allowed_source_warehouse_ids = fields.Many2many(
        "stock.warehouse",
        compute="_compute_allowed_warehouses",
    )
    allowed_dest_warehouse_ids = fields.Many2many(
        "stock.warehouse",
        compute="_compute_allowed_warehouses",
    )
    is_stock_manager = fields.Boolean(
        compute="_compute_is_stock_manager",
    )
    availability_validated_by_id = fields.Many2one(
        "res.users",
        readonly=True,
        tracking=True,
    )
    availability_validated_date = fields.Datetime(
        readonly=True,
        tracking=True,
    )
    approved_by_id = fields.Many2one(
        "res.users",
        readonly=True,
        tracking=True,
    )
    approved_date = fields.Datetime(
        readonly=True,
        tracking=True,
    )
    acknowledged_by_id = fields.Many2one(
        "res.users",
        readonly=True,
        tracking=True,
    )
    acknowledged_date = fields.Datetime(
        readonly=True,
        tracking=True,
    )
    next_action = fields.Char(
        compute="_compute_next_action",
    )
    can_validate_availability = fields.Boolean(
        compute="_compute_can_validate_availability",
    )
    replenishment_source = fields.Selection(
        [
            ("sale", "Sales Orders"),
            ("pos", "POS Orders"),
        ],
        copy=False,
        readonly=True,
    )

    @api.depends("state", "source_warehouse_id", "requested_by_id")
    def _compute_can_validate_availability(self):
        user = self.env.user
        is_io = user.has_group(
            "stock_internal_transfer_approval.group_warehouse_inventory_officer"
        )
        for req in self:
            same_warehouse = (
                req.source_warehouse_id
                and user.home_warehouse_id
                and req.source_warehouse_id.id == user.home_warehouse_id.id
            )
            not_requester = req.requested_by_id.id != user.id
            req.can_validate_availability = bool(
                is_io
                and req.state == "submitted"
                and same_warehouse
                and not_requester
            )

    @api.depends("state", "source_warehouse_id", "dest_warehouse_id")
    def _compute_next_action(self):
        for req in self:
            if req.state == "draft":
                req.next_action = _("Submit request")
            elif req.state == "submitted":
                req.next_action = _("Source warehouse IO validate availability")
            elif req.state == "availability_validated":
                req.next_action = _("Inventory Manager approve")
            elif req.state == "approved":
                req.next_action = _("Destination validate receipt")
            elif req.state == "received":
                req.next_action = _("Requester acknowledge receipt")
            elif req.state == "acknowledged":
                req.next_action = _("Completed")
            elif req.state == "cancelled":
                req.next_action = _("Cancelled")
            else:
                req.next_action = ""

    def _get_source_io_users(self):
        self.ensure_one()
        if not self.source_warehouse_id:
            return self.env["res.users"]
        return self.env["res.users"].search(
            [
                (
                    "groups_id",
                    "in",
                    self.env.ref(
                        "stock_internal_transfer_approval.group_warehouse_inventory_officer"
                    ).id,
                ),
                ("home_warehouse_id", "=", self.source_warehouse_id.id),
            ]
        )

    def _get_manager_users(self):
        return self.env["res.users"].search(
            [
                (
                    "groups_id",
                    "in",
                    self.env.ref(
                        "stock_internal_transfer_approval.group_stock_transfer_request_manager"
                    ).id,
                )
            ]
        )

    def _clear_request_activities(self):
        model_id = self.env["ir.model"]._get_id("stock.transfer.request")
        self.env["mail.activity"].sudo().search(
            [
                ("res_model_id", "=", model_id),
                ("res_id", "in", self.ids),
                ("state", "=", "planned"),
            ]
        ).unlink()

    def _notify_users(self, users, subject, body):
        self.ensure_one()
        users = users.filtered(lambda u: u.id)
        if not users:
            return
        partners = users.mapped("partner_id").filtered(lambda p: p.id)
        if partners:
            self.message_subscribe(partner_ids=partners.ids)
        self.message_post(
            subject=subject,
            body=body,
            partner_ids=partners.ids if partners else [],
            subtype_xmlid="mail.mt_comment",
        )

    def _schedule_request_activity(self, users, summary, note=None):
        self.ensure_one()
        users = users.filtered(lambda u: u.id)
        if not users:
            return
        todo = self.env.ref(
            "mail.mail_activity_data_todo",
            raise_if_not_found=False,
        )
        activity_type_id = todo.id if todo else False
        model_id = self.env["ir.model"]._get_id("stock.transfer.request")
        existing = self.env["mail.activity"].sudo().search(
            [
                ("res_model_id", "=", model_id),
                ("res_id", "=", self.id),
                ("user_id", "in", users.ids),
                ("state", "=", "planned"),
                ("summary", "=", summary),
            ]
        )
        existing_user_ids = set(existing.mapped("user_id").ids)
        for user in users:
            if user.id in existing_user_ids:
                continue
            self.env["mail.activity"].sudo().create(
                {
                    "res_model_id": model_id,
                    "res_id": self.id,
                    "activity_type_id": activity_type_id,
                    "user_id": user.id,
                    "summary": summary,
                    "note": note or summary,
                }
            )

    @api.depends("company_id")
    def _compute_allowed_warehouses(self):
        user = self.env.user
        for req in self:
            company_id = req.company_id.id if req.company_id else False
            if user.has_group(
                "stock_internal_transfer_approval.group_stock_transfer_request_manager"
            ):
                warehouses = self.env["stock.warehouse"].search(
                    [("company_id", "=", company_id)]
                )
                req.allowed_source_warehouse_ids = warehouses
                req.allowed_dest_warehouse_ids = warehouses
                continue

            dest = False
            if user.home_warehouse_id and (
                not company_id
                or user.home_warehouse_id.company_id.id == company_id
            ):
                dest = user.home_warehouse_id
            if not dest and company_id:
                company_wh = self.env["stock.warehouse"].search(
                    [("company_id", "=", company_id)]
                )
                if len(company_wh) == 1:
                    dest = company_wh[0]
            allowed = user.allowed_request_warehouse_ids
            req.allowed_source_warehouse_ids = allowed or dest
            req.allowed_dest_warehouse_ids = dest

    def _default_dest_warehouse(self):
        user = self.env.user
        if user.home_warehouse_id:
            return user.home_warehouse_id.id
        company_wh = self.env["stock.warehouse"].search(
            [("company_id", "=", self.env.company.id)]
        )
        if len(company_wh) == 1:
            return company_wh[0].id
        return False

    def _compute_is_stock_manager(self):
        is_manager = self.env.user.has_group(
            "stock_internal_transfer_approval.group_stock_transfer_request_manager"
        )
        for req in self:
            req.is_stock_manager = bool(is_manager)

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            if vals.get("name", "/") == "/":
                vals["name"] = (
                    seq.next_by_code("stock.transfer.request") or "/"
                )
            if not vals.get("requested_by_id"):
                vals["requested_by_id"] = self.env.user.id
            if not vals.get("company_id"):
                vals["company_id"] = self.env.company.id
            if (
                not vals.get("dest_warehouse_id")
                and self.env.user.home_warehouse_id
            ):
                vals["dest_warehouse_id"] = (
                    self.env.user.home_warehouse_id.id
                )
        return super().create(vals_list)

    def action_submit(self):
        for req in self:
            if not req.line_ids.filtered(lambda line: not line.is_excluded):
                raise UserError(_("Add at least one product line."))
            if not req.source_warehouse_id:
                raise UserError(
                    _(
                        "Select a source warehouse. If none are available, "
                        "ask an administrator to set Allowed Source Warehouses "
                        "on your user."
                    )
                )
            req.line_ids._set_review_baseline()
            req.state = "submitted"
            req._clear_request_activities()
            req._schedule_request_activity(
                req._get_source_io_users(),
                _("Validate availability for %s") % (req.name or ""),
                _("Please validate availability for this transfer request."),
            )
            req._notify_users(
                req._get_source_io_users(),
                _("Transfer request submitted: %s") % (req.name or ""),
                _("A new transfer request is awaiting availability validation."),
            )
        return True

    def action_open_replenishment_wizard(self):
        self.ensure_one()
        if self.state not in ("draft", "submitted", "availability_validated"):
            raise UserError(
                _(
                    "You can only populate replenishment lines before approval, "
                    "because approval creates the stock pickings."
                )
            )
        return {
            "type": "ir.actions.act_window",
            "name": _("Populate From Sales"),
            "res_model": "stock.transfer.request.replenishment.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_request_id": self.id,
                "active_id": self.id,
            },
        }

    def action_validate_availability(self):
        if not self.env.user.has_group(
            "stock_internal_transfer_approval.group_warehouse_inventory_officer"
        ):
            raise UserError(_("Only inventory officers can validate."))
        for req in self:
            if req.state != "submitted":
                continue
            req._check_source_stock_availability()
            if (
                req.source_warehouse_id
                and self.env.user.home_warehouse_id
                and req.source_warehouse_id.id
                != self.env.user.home_warehouse_id.id
            ):
                raise UserError(
                    _(
                        "You can only validate requests from your own warehouse."
                    )
                )
            if req.requested_by_id.id == self.env.user.id:
                raise UserError(
                    _("You cannot validate availability for your own request.")
                )
            req.with_context(
                transfer_request_validate_availability=True
            ).write(
                {
                    "state": "availability_validated",
                    "availability_validated_by_id": self.env.user.id,
                    "availability_validated_date": fields.Datetime.now(),
                }
            )
            req._clear_request_activities()
            req._schedule_request_activity(
                req._get_manager_users(),
                _("Approve transfer request %s") % (req.name or ""),
                _("Please approve this transfer request."),
            )
            req._notify_users(
                req._get_manager_users(),
                _("Transfer request ready for approval: %s")
                % (req.name or ""),
                _("Availability has been validated and the request is ready for approval."),
            )
        return True

    def action_approve(self):
        if not self.env.user.has_group(
            "stock_internal_transfer_approval.group_stock_transfer_request_manager"
        ):
            raise UserError(_("Only transfer request managers can approve."))
        for req in self:
            if req.state != "availability_validated":
                continue
            req._create_pickings()
            req.approved_by_id = self.env.user.id
            req.approved_date = fields.Datetime.now()
            req.state = "approved"
            req._clear_request_activities()
            req._schedule_request_activity(
                req.requested_by_id,
                _("Receive transfer %s") % (req.name or ""),
                _("Please validate the incoming receipt once stock arrives."),
            )
            req._notify_users(
                req.requested_by_id,
                _("Transfer approved: %s") % (req.name or ""),
                _("Your transfer request has been approved. Please receive the incoming shipment when it arrives."),
            )
        return True

    def action_reject(self):
        if not self.env.user.has_group(
            "stock_internal_transfer_approval.group_stock_transfer_request_manager"
        ):
            raise UserError(_("Only transfer request managers can reject."))
        for req in self:
            if req.state not in (
                "submitted",
                "availability_validated",
                "approved",
            ):
                continue
            req._cancel_pickings()
            req.state = "cancelled"
            req._clear_request_activities()
            req._notify_users(
                req.requested_by_id,
                _("Transfer request cancelled: %s") % (req.name or ""),
                _("Your transfer request has been cancelled."),
            )
        return True

    def action_cancel(self):
        user = self.env.user
        is_manager = user.has_group(
            "stock_internal_transfer_approval.group_stock_transfer_request_manager"
        )
        for req in self:
            if req.state in ("approved", "received", "acknowledged"):
                raise UserError(
                    _("You can only cancel before approval."))
            if not is_manager and req.requested_by_id.id != user.id:
                raise UserError(
                    _("Only the requester can cancel this request.")
                )
            req._cancel_pickings()
            req.state = "cancelled"
            req._clear_request_activities()
            req._notify_users(
                req._get_source_io_users(),
                _("Transfer request cancelled: %s") % (req.name or ""),
                _("This transfer request has been cancelled by the requester."),
            )
            req._notify_users(
                req._get_manager_users(),
                _("Transfer request cancelled: %s") % (req.name or ""),
                _("This transfer request has been cancelled by the requester."),
            )
        return True

    def action_acknowledge(self):
        for req in self:
            if req.state != "received":
                continue
            if req.picking_in_id and req.picking_in_id.state != "done":
                raise UserError(
                    _("Cannot acknowledge before the receipt is validated.")
                )
            if req.requested_by_id.id != self.env.user.id:
                raise UserError(_("Only the requester can acknowledge receipt."))
            req.state = "acknowledged"
            req.acknowledged_by_id = self.env.user.id
            req.acknowledged_date = fields.Datetime.now()
            req._clear_request_activities()
        return True

    def action_open_incoming_picking(self):
        self.ensure_one()
        if not self.picking_in_id:
            raise UserError(_("No incoming receipt has been created yet."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Incoming Receipt"),
            "res_model": "stock.picking",
            "view_mode": "form",
            "res_id": self.picking_in_id.id,
        }

    def write(self, vals):
        user = self.env.user
        if "active" in vals:
            for req in self:
                if req.state != "draft":
                    raise UserError(
                        _("You can only archive/unarchive draft requests.")
                    )
                if (
                    req.requested_by_id.id != user.id
                    and not user.has_group(
                        "stock_internal_transfer_approval.group_stock_transfer_request_manager"
                    )
                ):
                    raise UserError(
                        _("Only the requester can archive/unarchive this request.")
                    )
            return super().write(vals)
        if (
            user.has_group(
                "stock_internal_transfer_approval.group_warehouse_inventory_officer"
            )
            and not user.has_group(
                "stock_internal_transfer_approval.group_stock_transfer_request_manager"
            )
            and not self.env.context.get("transfer_request_validate_availability")
        ):
            allowed_fields = {
                "state",
                "availability_validated_by_id",
                "availability_validated_date",
            }
            disallowed = set(vals) - allowed_fields
            if disallowed:
                for req in self:
                    if req.requested_by_id.id == user.id:
                        continue
                    raise UserError(
                        _(
                            "Inventory officers can only validate availability "
                            "for requests in their warehouse."
                        )
                    )
        return super().write(vals)

    def unlink(self):
        for req in self:
            if req.state != "draft":
                raise UserError(
                    _("You can only delete draft requests.")
                )
        return super().unlink()

    def _get_transit_location(self):
        self.ensure_one()
        if not self.dest_warehouse_id:
            raise UserError(_("Select a destination warehouse."))
        dest_company_id = self.dest_warehouse_id.company_id.id
        domain = [
            ("usage", "=", "transit"),
            ("interwarehouse_dest_warehouse_id", "=", self.dest_warehouse_id.id),
        ]
        loc = self.env["stock.location"].search(
            domain + [("company_id", "=", False)], limit=1
        )
        if not loc:
            loc = self.env["stock.location"].search(
                domain + [("company_id", "=", dest_company_id)], limit=1
            )
        if not loc:
            raise UserError(
                _(
                    "No transit location configured for destination warehouse "
                    "%s. Set 'Inter-warehouse Destination Warehouse' on a transit "
                    "location."
                )
                % self.dest_warehouse_id.display_name
            )
        return loc

    def _check_source_stock_availability(self):
        self.ensure_one()
        if not self.source_warehouse_id:
            raise UserError(_("Select a source warehouse."))
        if not self.source_warehouse_id.lot_stock_id:
            raise UserError(
                _("Source warehouse is missing a Stock Location.")
            )
        src_company = (
            self.source_warehouse_id.company_id or self.company_id
        )
        location = self.source_warehouse_id.lot_stock_id
        shortages = []
        for line in self.line_ids:
            if line.is_excluded or line.product_qty <= 0:
                continue
            product = line.product_id.with_company(src_company)
            demanded = line.product_uom_id._compute_quantity(
                line.product_qty,
                product.uom_id,
            )
            available = self.env["stock.quant"]._get_available_quantity(
                product,
                location,
                lot_id=False,
                package_id=False,
                owner_id=False,
                strict=True,
            )
            if available + 1e-6 < demanded:
                shortages.append(
                    _(
                        "%(product)s: demanded %(demand).2f %(uom)s, "
                        "available %(avail).2f %(uom)s"
                    )
                    % {
                        "product": product.display_name,
                        "demand": demanded,
                        "avail": available,
                        "uom": product.uom_id.name,
                    }
                )
        if shortages:
            raise UserError(
                _(
                    "Insufficient stock in source warehouse:\n%s"
                )
                % "\n".join(shortages)
            )

    def _get_picking_type(self, warehouse, code):
        picking_type = self.env["stock.picking.type"].search(
            [
                ("warehouse_id", "=", warehouse.id),
                ("code", "=", code),
            ],
            limit=1,
        )
        if not picking_type:
            raise UserError(
                _(
                    "No %(code)s picking type found for warehouse %(wh)s."
                )
                % {"code": code, "wh": warehouse.display_name}
            )
        return picking_type

    def _prepare_move_vals(
        self, picking, line, location_id, location_dest_id
    ):
        return {
            "name": line.product_id.display_name,
            "product_id": line.product_id.id,
            "product_uom_qty": line.product_qty,
            "product_uom": line.product_uom_id.id,
            "location_id": location_id.id,
            "location_dest_id": location_dest_id.id,
            "picking_id": picking.id,
            "company_id": picking.company_id.id,
        }

    def _create_pickings(self):
        self.ensure_one()
        if self.picking_out_id or self.picking_in_id:
            raise UserError(
                _(
                    "Pickings already exist for this request (%s / %s)."
                )
                % (
                    self.picking_out_id.name or "-",
                    self.picking_in_id.name or "-",
                )
            )
        if not self.source_warehouse_id:
            raise UserError(_("Select a source warehouse."))
        if not self.dest_warehouse_id:
            raise UserError(_("Select a destination warehouse."))
        if self.source_warehouse_id == self.dest_warehouse_id:
            raise UserError(
                _(
                    "Source and destination warehouses must be different for "
                    "inter-warehouse transfers."
                )
            )
        if not self.line_ids.filtered(lambda line: not line.is_excluded):
            raise UserError(_("Add at least one product line."))

        transit = self._get_transit_location()
        src_wh = self.source_warehouse_id
        dst_wh = self.dest_warehouse_id
        src_company = src_wh.company_id or self.company_id
        out_type = self.with_company(src_company)._get_picking_type(
            src_wh, "outgoing"
        )

        if not src_wh.lot_stock_id or not dst_wh.lot_stock_id:
            raise UserError(
                _(
                    "Missing stock location on warehouse. Check warehouse "
                    "configuration."
                )
            )

        picking_out = (
            self.with_company(src_company)
            .with_context(allow_interwarehouse_request=True)
            .env["stock.picking"]
            .create(
            {
                "picking_type_id": out_type.id,
                "location_id": src_wh.lot_stock_id.id,
                "location_dest_id": transit.id,
                "company_id": src_company.id,
                "origin": self.name,
                "transfer_request_id": self.id,
                "transferred_by_id": self.env.user.id,
            }
        )
        )
        if picking_out.company_id != src_company:
            picking_out.sudo().write({"company_id": src_company.id})

        move_model_out = self.with_company(src_company).env["stock.move"]
        for line in self.line_ids:
            if line.is_excluded or line.product_qty <= 0:
                continue
            move_model_out.create(
                self._prepare_move_vals(
                    picking_out,
                    line,
                    src_wh.lot_stock_id,
                    transit,
                )
            )

        picking_out.action_confirm()
        picking_out.action_assign()
        if picking_out.approval_required:
            picking_out.action_approve_transfer()
        res = picking_out.button_validate()
        if isinstance(res, dict) and res.get("res_model") and res.get(
            "res_id"
        ):
            wiz = self.env[res["res_model"]].browse(res["res_id"])
            if hasattr(wiz, "process"):
                wiz.process()

        self.picking_out_id = picking_out.id

        dst_company = dst_wh.company_id or self.company_id
        in_type = self.with_company(dst_company)._get_picking_type(
            dst_wh, "incoming"
        )
        picking_in = (
            self.with_company(dst_company)
            .with_context(allow_interwarehouse_request=True)
            .env["stock.picking"]
            .create(
                {
                    "picking_type_id": in_type.id,
                    "location_id": transit.id,
                    "location_dest_id": dst_wh.lot_stock_id.id,
                    "company_id": dst_company.id,
                    "origin": self.name,
                    "transfer_request_id": self.id,
                }
            )
        )
        if picking_in.company_id != dst_company:
            picking_in.sudo().write({"company_id": dst_company.id})

        move_model_in = self.with_company(dst_company).env["stock.move"]
        for line in self.line_ids:
            if line.is_excluded or line.product_qty <= 0:
                continue
            move_model_in.create(
                self._prepare_move_vals(
                    picking_in,
                    line,
                    transit,
                    dst_wh.lot_stock_id,
                )
            )

        picking_in.action_confirm()
        picking_in.action_assign()
        self.picking_in_id = picking_in.id

    def _cancel_pickings(self):
        for picking in (self.picking_out_id, self.picking_in_id):
            if not picking:
                continue
            if picking.state in ("done", "cancel"):
                continue
            picking.sudo().action_cancel()


class StockTransferRequestLine(models.Model):
    _name = "stock.transfer.request.line"
    _description = "Stock Transfer Request Line"

    request_id = fields.Many2one(
        "stock.transfer.request",
        required=True,
        ondelete="cascade",
    )
    product_id = fields.Many2one(
        "product.product",
        required=True,
    )
    product_uom_id = fields.Many2one(
        "uom.uom",
        required=True,
    )
    product_qty = fields.Float(
        required=True,
        default=1.0,
    )
    is_excluded = fields.Boolean(
        string="Excluded",
        copy=False,
        default=False,
    )
    change_indicator = fields.Selection(
        [
            ("unchanged", "Unchanged"),
            ("new", "New"),
            ("modified", "Modified"),
            ("excluded", "Excluded"),
        ],
        string="Review Status",
        default="unchanged",
        required=True,
        copy=False,
    )
    baseline_product_id = fields.Many2one(
        "product.product",
        string="Original Product",
        copy=False,
        readonly=True,
    )
    baseline_product_uom_id = fields.Many2one(
        "uom.uom",
        string="Original UoM",
        copy=False,
        readonly=True,
    )
    baseline_product_qty = fields.Float(
        string="Original Qty",
        digits="Product Unit of Measure",
        copy=False,
        readonly=True,
    )
    excluded_by_id = fields.Many2one(
        "res.users",
        copy=False,
        readonly=True,
    )
    excluded_date = fields.Datetime(
        copy=False,
        readonly=True,
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            request = self.env["stock.transfer.request"].browse(
                vals.get("request_id")
            )
            if (
                request
                and request.state != "draft"
                and not vals.get("change_indicator")
            ):
                vals["change_indicator"] = "new"
        lines = super().create(vals_list)
        for line in lines:
            if line.request_id.state == "draft":
                line._set_review_baseline()
        return lines

    def write(self, vals):
        tracked_fields = {
            "product_id",
            "product_uom_id",
            "product_qty",
            "is_excluded",
        }
        res = super().write(vals)
        if tracked_fields.intersection(vals):
            self._refresh_change_indicators()
        return res

    def unlink(self):
        draft_lines = self.filtered(lambda line: line.request_id.state == "draft")
        review_lines = self - draft_lines
        if review_lines:
            review_lines.write(
                {
                    "is_excluded": True,
                    "change_indicator": "excluded",
                    "product_qty": 0.0,
                    "excluded_by_id": self.env.user.id,
                    "excluded_date": fields.Datetime.now(),
                }
            )
        if draft_lines:
            return super(StockTransferRequestLine, draft_lines).unlink()
        return True

    def _set_review_baseline(self):
        for line in self:
            line.write(
                {
                    "baseline_product_id": line.product_id.id,
                    "baseline_product_uom_id": line.product_uom_id.id,
                    "baseline_product_qty": line.product_qty,
                    "change_indicator": (
                        "excluded" if line.is_excluded else "unchanged"
                    ),
                }
            )

    def _refresh_change_indicators(self):
        for line in self:
            if line.request_id.state == "draft":
                if not line.is_excluded:
                    line.change_indicator = "unchanged"
                continue
            if line.is_excluded:
                line.change_indicator = "excluded"
                continue
            if not line.baseline_product_id:
                line.change_indicator = "new"
                continue
            if (
                line.product_id != line.baseline_product_id
                or line.product_uom_id != line.baseline_product_uom_id
                or abs(line.product_qty - line.baseline_product_qty) > 1e-6
            ):
                line.change_indicator = "modified"
            else:
                line.change_indicator = "unchanged"
    source_qty_on_hand = fields.Float(
        string="Source On Hand",
        compute="_compute_stock_on_hand",
        digits="Product Unit of Measure",
        readonly=True,
    )
    source_qty_available = fields.Float(
        string="Source Available",
        compute="_compute_stock_on_hand",
        digits="Product Unit of Measure",
        readonly=True,
    )
    dest_qty_on_hand = fields.Float(
        string="Destination On Hand",
        compute="_compute_stock_on_hand",
        digits="Product Unit of Measure",
        readonly=True,
    )
    dest_qty_available = fields.Float(
        string="Destination Available",
        compute="_compute_stock_on_hand",
        digits="Product Unit of Measure",
        readonly=True,
    )

    @api.onchange("product_id")
    def _onchange_product_id(self):
        for line in self:
            if line.product_id:
                line.product_uom_id = line.product_id.uom_id

    @api.depends(
        "product_id",
        "request_id.source_warehouse_id",
        "request_id.dest_warehouse_id",
        "request_id.company_id",
    )
    def _compute_stock_on_hand(self):
        # Use sudo so IO record rules (quants restricted to own warehouse) don't hide stock for other allowed warehouses.
        # Rely on Odoo's own warehouse/location stock computation so it matches what "On Hand" shows in the UI.
        Product = self.env["product.product"].sudo()

        def _read_product_quantities(warehouse, product_ids):
            if not warehouse or not product_ids:
                return {}
            products = Product.with_context(
                warehouse=warehouse.id,
                warehouse_id=warehouse.id,
            ).browse(product_ids)
            # qty_available = on hand, free_qty = unreserved (available)
            values = {
                p["id"]: (p.get("qty_available") or 0.0, p.get("free_qty") or 0.0)
                for p in products.read(["qty_available", "free_qty"])
            }
            return values

        lines = self.filtered(lambda l: l.product_id and l.request_id)
        product_ids = lines.mapped("product_id").ids
        src_wh_ids = {l.request_id.source_warehouse_id.id for l in lines if l.request_id.source_warehouse_id}
        dst_wh_ids = {l.request_id.dest_warehouse_id.id for l in lines if l.request_id.dest_warehouse_id}

        src_map = {}
        for wh_id in src_wh_ids:
            warehouse = self.env["stock.warehouse"].browse(wh_id)
            src_map[wh_id] = _read_product_quantities(warehouse, product_ids)

        dst_map = {}
        for wh_id in dst_wh_ids:
            warehouse = self.env["stock.warehouse"].browse(wh_id)
            dst_map[wh_id] = _read_product_quantities(warehouse, product_ids)

        for line in self:
            line.source_qty_on_hand = 0.0
            line.source_qty_available = 0.0
            line.dest_qty_on_hand = 0.0
            line.dest_qty_available = 0.0

        for line in lines:
            if line.request_id.source_warehouse_id:
                wh_id = line.request_id.source_warehouse_id.id
                qty, avail = src_map.get(wh_id, {}).get(line.product_id.id, (0.0, 0.0))
                line.source_qty_on_hand = qty
                line.source_qty_available = avail
            if line.request_id.dest_warehouse_id:
                wh_id = line.request_id.dest_warehouse_id.id
                qty, avail = dst_map.get(wh_id, {}).get(line.product_id.id, (0.0, 0.0))
                line.dest_qty_on_hand = qty
                line.dest_qty_available = avail


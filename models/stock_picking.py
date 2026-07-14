from odoo import _, api, fields, models
from odoo.exceptions import UserError


class StockTransferApprovalHistory(models.Model):
    _name = "stock.transfer.approval.history"
    _description = "Stock Transfer Approval History"
    _order = "create_date desc, id desc"
    _log_access = True

    picking_id = fields.Many2one(
        "stock.picking",
        required=True,
        ondelete="cascade",
        index=True,
    )
    action = fields.Selection(
        [
            ("requested", "Approval Requested"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
        ],
        required=True,
    )
    user_id = fields.Many2one(
        "res.users",
        required=True,
        default=lambda self: self.env.user,
    )
    note = fields.Text()
    create_date = fields.Datetime(readonly=True)


class StockPicking(models.Model):
    _inherit = "stock.picking"

    approval_state = fields.Selection(
        [
            ("not_required", "Not Required"),
            ("pending", "Pending Approval"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
        ],
        default="not_required",
        tracking=True,
        copy=False,
    )
    approval_required = fields.Boolean(
        compute="_compute_approval_required",
        store=True,
        readonly=True,
    )
    approver_user_ids = fields.Many2many(
        "res.users",
        compute="_compute_approver_user_ids",
        string="Approvers",
        readonly=True,
    )
    src_warehouse_id = fields.Many2one(
        "stock.warehouse",
        compute="_compute_transfer_warehouses",
        store=True,
        readonly=True,
    )
    dest_warehouse_id = fields.Many2one(
        "stock.warehouse",
        compute="_compute_transfer_warehouses",
        store=True,
        readonly=True,
    )
    requested_by_id = fields.Many2one(
        "res.users",
        string="Requested By",
        default=lambda self: self.env.user,
        copy=False,
        tracking=True,
    )
    transferred_by_id = fields.Many2one(
        "res.users",
        string="Transferred By",
        default=lambda self: self.env.user,
        copy=False,
        tracking=True,
    )
    received_by_id = fields.Many2one(
        "res.users",
        string="Received By",
        copy=False,
        tracking=True,
    )
    approval_history_ids = fields.One2many(
        "stock.transfer.approval.history",
        "picking_id",
        string="Approval History",
        copy=False,
    )
    transfer_request_id = fields.Many2one(
        "stock.transfer.request",
        copy=False,
        readonly=True,
    )
    transfer_request_ref = fields.Char(
        related="transfer_request_id.name",
        string="Request Document",
        store=True,
        readonly=True,
    )

    def _apply_request_defaults(self):
        for picking in self:
            req = picking.transfer_request_id
            if not req:
                continue
            code = getattr(picking.picking_type_id, "code", False)
            if code == "incoming" and req.dest_warehouse_id:
                dst_company = req.dest_warehouse_id.company_id
                if dst_company and picking.company_id != dst_company:
                    picking.sudo().write({"company_id": dst_company.id})
            elif code in ("outgoing", "internal") and req.source_warehouse_id:
                src_company = req.source_warehouse_id.company_id
                if src_company and picking.company_id != src_company:
                    picking.sudo().write({"company_id": src_company.id})
            if not picking.partner_id:
                src_wh = req.source_warehouse_id
                partner = False
                if src_wh and src_wh.partner_id:
                    partner = src_wh.partner_id
                elif src_wh and src_wh.company_id:
                    partner = src_wh.company_id.partner_id
                if partner:
                    picking.partner_id = partner.id


    def _link_request_from_origin(self):
        for picking in self:
            if picking.transfer_request_id or not picking.origin:
                continue
            origin = picking.origin
            req = self.env["stock.transfer.request"].sudo().search(
                [("name", "=", origin)], limit=1
            )
            if not req:
                req = (
                    self.env["stock.picking"]
                    .sudo()
                    .search([("name", "=", origin)], limit=1)
                    .transfer_request_id
                )
            if req:
                picking.transfer_request_id = req.id
    show_approve_button = fields.Boolean(
        compute="_compute_show_approval_buttons",
    )
    show_reject_button = fields.Boolean(
        compute="_compute_show_approval_buttons",
    )

    @api.depends(
        "picking_type_id",
        "requested_by_id",
        "company_id",
        "src_warehouse_id",
        "dest_warehouse_id",
        "src_warehouse_id.inventory_manager_id",
        "dest_warehouse_id.inventory_manager_id",
    )
    def _compute_approval_required(self):
        for picking in self:
            approvers = picking._get_transfer_approver_users()
            picking.approval_required = bool(approvers)
            if not picking.approval_required:
                if picking.approval_state != "not_required":
                    picking.approval_state = "not_required"
                continue
            if picking.approval_state == "not_required":
                picking.approval_state = "pending"
        self._ensure_pending_if_required()

    @api.depends(
        "location_id",
        "location_id.parent_path",
        "location_id.interwarehouse_dest_warehouse_id",
        "location_dest_id",
        "location_dest_id.parent_path",
        "location_dest_id.interwarehouse_dest_warehouse_id",
    )
    def _compute_transfer_warehouses(self):
        for picking in self:
            picking.src_warehouse_id = picking._warehouse_from_location(
                picking.location_id
            )
            picking.dest_warehouse_id = picking._dest_warehouse_from_location(
                picking.location_dest_id
            )

    @api.depends(
        "picking_type_id",
        "requested_by_id",
        "src_warehouse_id",
        "dest_warehouse_id",
        "src_warehouse_id.inventory_manager_id",
        "dest_warehouse_id.inventory_manager_id",
    )
    def _compute_approver_user_ids(self):
        for picking in self:
            picking.approver_user_ids = [
                (6, 0, picking._get_transfer_approver_users().ids)
            ]

    @api.depends("approval_required", "approval_state", "approver_user_ids")
    def _compute_show_approval_buttons(self):
        uid = self.env.user.id
        for picking in self:
            is_approver = uid in picking.approver_user_ids.ids
            picking.show_approve_button = bool(
                picking.approval_required
                and picking.approval_state == "pending"
                and is_approver
            )
            picking.show_reject_button = picking.show_approve_button

    def _warehouse_from_location(self, location):
        if not location:
            return self.env["stock.warehouse"]
        return self.env["stock.warehouse"].search(
            [("view_location_id", "parent_of", location.id)],
            limit=1,
        )

    def _is_interwarehouse(self):
        self.ensure_one()
        src_wh = self.src_warehouse_id
        dst_wh = self.dest_warehouse_id
        if not src_wh or not dst_wh:
            return False
        return src_wh.id != dst_wh.id

    def _check_manual_interwarehouse(self):
        # Keep standard Odoo behavior for manual transfers.
        # Transfer-request constraints are enforced only when a request link exists.
        return

    def _dest_warehouse_from_location(self, location):
        """Resolve destination warehouse for approval.

        Inter-warehouse flows in this database use transit locations like
        'Inter-warehouse/To X' which are not children of a warehouse view
        location.
        For those, allow an explicit mapping on the location itself.
        """
        wh = self._warehouse_from_location(location)
        if wh:
            return wh
        if location and getattr(
            location,
            "interwarehouse_dest_warehouse_id",
            False,
        ):
            return location.interwarehouse_dest_warehouse_id
        return self.env["stock.warehouse"]

    def _get_transfer_approver_users(self):
        self.ensure_one()
        # Approval gating is scoped to request-driven inter-warehouse transfers.
        if not self.transfer_request_id:
            return self.env["res.users"]
        if not self.picking_type_id:
            return self.env["res.users"]

        code = getattr(self.picking_type_id, "code", False)
        src_wh = self.src_warehouse_id
        dst_wh = self.dest_warehouse_id

        # Only gate inter-warehouse moves.
        # If either side can't be resolved, don't block.
        if not src_wh or not dst_wh:
            return self.env["res.users"]

        if src_wh.id == dst_wh.id:
            return self.env["res.users"]

        # Outgoing = sending warehouse approves shipment.
        if code == "outgoing":
            return src_wh.inventory_manager_id
        # Incoming = receiving warehouse approves receipt.
        if code == "incoming":
            return dst_wh.inventory_manager_id

        # If your inter-warehouse flow uses a single internal picking,
        # require source manager (ship).
        if code == "internal":
            return src_wh.inventory_manager_id

        return self.env["res.users"]

    def _ensure_pending_if_required(self):
        for picking in self:
            if picking.state in ("done", "cancel"):
                continue
            if not picking.approval_required:
                if picking.approval_state != "not_required":
                    picking.approval_state = "not_required"
                continue
            if picking.approval_state in ("approved", "rejected", "pending"):
                continue
            picking.approval_state = "pending"
            picking._create_transfer_approval_activity()
            picking.env["stock.transfer.approval.history"].sudo().create(
                {
                    "picking_id": picking.id,
                    "action": "requested",
                    "user_id": picking.env.user.id,
                    "note": _("Approval requested"),
                }
            )

    def _create_transfer_approval_activity(self):
        self.ensure_one()
        approvers = self._get_transfer_approver_users()
        if not approvers:
            return
        todo = self.env.ref(
            "mail.mail_activity_data_todo",
            raise_if_not_found=False,
        )
        activity_type_id = todo.id if todo else False
        model_id = self.env["ir.model"]._get_id("stock.picking")

        existing = self.env["mail.activity"].search(
            [
                ("res_model_id", "=", model_id),
                ("res_id", "=", self.id),
                ("user_id", "in", approvers.ids),
                ("state", "=", "planned"),
            ]
        )
        existing_user_ids = set(existing.mapped("user_id").ids)
        for user in approvers:
            if user.id in existing_user_ids:
                continue
            self.env["mail.activity"].create(
                {
                    "res_model_id": model_id,
                    "res_id": self.id,
                    "activity_type_id": activity_type_id,
                    "user_id": user.id,
                    "summary": _("Approval required for transfer %s")
                    % (self.name or ""),
                    "note": _(
                        "Please approve this inter-warehouse transfer before it can be "
                        "validated."
                    ),
                }
            )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("transferred_by_id"):
                vals["transferred_by_id"] = self.env.user.id
        pickings = super(
            StockPicking,
            self.with_context(
                allow_interwarehouse_request=self.env.context.get(
                    "allow_interwarehouse_request"
                )
            ),
        ).create(vals_list)
        pickings._link_request_from_origin()
        pickings._apply_request_defaults()
        for picking in pickings:
            req = picking.transfer_request_id
            if not req:
                continue
            code = getattr(picking.picking_type_id, "code", False)
            if code in ("outgoing", "internal") and not req.picking_out_id:
                req.sudo().write({"picking_out_id": picking.id})
            elif code == "incoming" and not req.picking_in_id:
                req.sudo().write({"picking_in_id": picking.id})
        pickings._check_manual_interwarehouse()
        pickings._ensure_pending_if_required()
        return pickings

    def write(self, vals):
        res = super().write(vals)
        if "transfer_request_id" in vals or "origin" in vals:
            self._link_request_from_origin()
            self._apply_request_defaults()
        if any(
            k in vals
            for k in (
                "picking_type_id",
                "location_id",
                "location_dest_id",
                "transfer_request_id",
            )
        ):
            self._check_manual_interwarehouse()
        if any(
            k in vals
            for k in (
                "picking_type_id",
                "location_id",
                "location_dest_id",
            )
        ):
            self._ensure_pending_if_required()
        if "state" in vals:
            self._update_transfer_request_state()
        return res

    def _update_transfer_request_state(self):
        for picking in self:
            req = picking.transfer_request_id.sudo()
            if not req and picking.origin:
                req = self.env["stock.transfer.request"].sudo().search(
                    [("name", "=", picking.origin)], limit=1
                )
                if not req:
                    req = (
                        self.env["stock.picking"]
                        .sudo()
                        .search([("name", "=", picking.origin)], limit=1)
                        .transfer_request_id
                    )
            if not req:
                continue
            if picking.state != "done":
                continue
            code = getattr(picking.picking_type_id, "code", False)
            if code == "incoming":
                if req.state not in ("acknowledged", "cancelled"):
                    req.state = "received"
                    # Auto-acknowledge upon receipt validation.
                    if req.requested_by_id:
                        req.acknowledged_by_id = req.requested_by_id.id
                    req.acknowledged_date = fields.Datetime.now()
                    req.state = "acknowledged"
                    req._clear_request_activities()

    def action_confirm(self):
        res = super().action_confirm()
        self._ensure_pending_if_required()
        return res

    def action_approve_transfer(self):
        result = True
        for picking in self:
            if not picking.approval_required:
                picking.approval_state = "not_required"
                continue
            if self.env.user not in picking.approver_user_ids:
                raise UserError(
                    _("You are not an approver for this transfer.")
                )
            picking.approval_state = "approved"
            code = getattr(picking.picking_type_id, "code", False)
            if code in ("outgoing", "internal") and not picking.transferred_by_id:
                picking.transferred_by_id = picking.env.user.id
            if code == "incoming" and not picking.received_by_id:
                picking.received_by_id = picking.env.user.id
            picking.env["stock.transfer.approval.history"].sudo().create(
                {
                    "picking_id": picking.id,
                    "action": "approved",
                    "user_id": picking.env.user.id,
                    "note": _("Approved"),
                }
            )
            if (
                code in ("outgoing", "internal")
                and picking.state not in ("done", "cancel")
            ):
                result = picking.button_validate()
        return result

    def action_reject_transfer(self):
        for picking in self:
            if not picking.approval_required:
                picking.approval_state = "not_required"
                continue
            if self.env.user not in picking.approver_user_ids:
                raise UserError(
                    _("You are not an approver for this transfer.")
                )
            picking.approval_state = "rejected"
            if picking.transfer_request_id:
                picking.transfer_request_id._cancel_pickings()
                picking.transfer_request_id.sudo().write(
                    {"state": "cancelled"}
                )
            picking.env["stock.transfer.approval.history"].sudo().create(
                {
                    "picking_id": picking.id,
                    "action": "rejected",
                    "user_id": picking.env.user.id,
                    "note": _("Rejected"),
                }
            )
        return True

    def button_validate(self):
        for picking in self:
            if picking.picking_type_code == "incoming":
                picking._link_request_from_origin()
                picking._apply_request_defaults()
                req = picking.transfer_request_id
                if req:
                    is_io = self.env.user.has_group(
                        "stock_internal_transfer_approval.group_warehouse_inventory_officer"
                    )
                    is_dest_warehouse = (
                        picking.dest_warehouse_id
                        and self.env.user.home_warehouse_id
                        and picking.dest_warehouse_id.id
                        == self.env.user.home_warehouse_id.id
                    )
                    is_requester = req.requested_by_id.id == self.env.user.id
                    if not (is_io and is_dest_warehouse and is_requester):
                        raise UserError(
                            _(
                                "Only the requesting inventory officer in the "
                                "destination warehouse can validate the receipt."
                            )
                        )
                req = picking.transfer_request_id
                if req and req.picking_out_id.sudo().state != "done":
                    raise UserError(
                        _(
                            "Cannot receive this transfer before the dispatch "
                            "is validated. Please wait for the source warehouse to "
                            "complete the outgoing transfer."
                        )
                    )
            if (
                picking.approval_required
                and picking.approval_state != "approved"
            ):
                raise UserError(
                    _(
                        "This inter-warehouse transfer requires approval before "
                        "validation.\nApprovers: %(approvers)s"
                    )
                    % {
                        "approvers": ", ".join(
                            picking.approver_user_ids.mapped("name")
                        )
                        or "-"
                    }
                )
            if (
                picking.picking_type_code == "incoming"
                and not picking.received_by_id
            ):
                picking.received_by_id = picking.env.user.id
        res = super().button_validate()
        self._update_transfer_request_state()
        return res


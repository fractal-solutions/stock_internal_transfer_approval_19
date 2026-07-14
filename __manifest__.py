{
    "name": "Internal Transfer Approval (Multi-Warehouse)",
    "version": "19.0.3.0.0",
    "category": "Inventory/Inventory",
    "summary": "Two-sided approvals for inter-warehouse transfers with printable reports and smart POS replenishment",
    "description": """
Internal Transfer Approval (Multi-Warehouse)
=======================================
Adds an approval gate for inter-warehouse stock transfers so:

- Outgoing picking (sending warehouse): must be approved by the **source warehouse** inventory manager before validation.
- Incoming picking (receiving warehouse): must be approved by the **destination warehouse** inventory manager before validation.

Features:

- Printable PDF transfer requests with product lines, checkboxes, and signature blocks for assembly teams.
- Smart POS replenishment that deducts destination stock, applies safety stock days, and ranks products by sales velocity to avoid overstocking.

Approvers are configured on the Warehouse form.
""",
    "author": "Jeremy Mumia",
    "depends": ["stock", "mail", "stock_account", "point_of_sale", "sale"],
    "data": [
        "security/stock_transfer_request_groups.xml",
        "security/ir.model.access.csv",
        "security/branch_inventory_rules.xml",
        "security/branch_inventory_rules_force_update.xml",
        "security/stock_transfer_request_rules.xml",
        "data/stock_transfer_request_sequence.xml",
        "data/pos_replenishment_cron.xml",
        "views/stock_warehouse_views.xml",
        "views/stock_location_views.xml",
        "views/stock_picking_views.xml",
        "views/res_users_views.xml",
        "report/stock_transfer_request_report.xml",
        "views/stock_transfer_request_views.xml",
        "views/stock_transfer_request_replenishment_wizard_views.xml",
        "views/pos_replenishment_views.xml",
        "views/res_config_settings_views.xml",
    ],
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}

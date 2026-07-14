# Stock Internal Transfer Approval (Multi-Warehouse)

## Purpose
This module controls inter-warehouse stock transfers through a Transfer Request workflow.
It is designed for businesses with multiple warehouses that need approval, availability checks,
and clear handover between the sending and receiving teams.

The module also supports replenishment: users can populate transfer request lines from recent
Sales Orders or POS sales, then send those lines through the same approval workflow.

## What This Module Adds
- Inter-warehouse transfers must be created from a Transfer Request.
- Source warehouse stock is checked before approval.
- Manager approval creates both stock pickings:
  - outgoing picking from source warehouse to transit
  - incoming receipt from transit to destination warehouse
- The requester validates the incoming receipt and acknowledges completion.
- Transfer request lines show a review status so teams can see what changed after submission.
- Replenishment lines can be populated from Sales Orders or POS Orders for a selected period.
- **Printable PDF reports** for transfer requests with product lines, checkboxes, and signature blocks.
- **Smart POS replenishment** with destination stock deduction, safety stock days, and velocity-based priority.

## Main Roles
- Warehouse Inventory Officer: creates requests and validates availability for their warehouse.
- Transfer Request Manager: approves or rejects transfer requests.
- Requester: usually the destination warehouse user who needs stock replenished.
- Warehouse Inventory Manager: configured on warehouses for approval visibility and ownership.

## Initial Setup
1. Users
   - Open each relevant user.
   - Set `Home Warehouse`.
   - Set `Allowed Source Warehouses` for users who can request stock from other warehouses.
   - Assign the correct groups:
     - `Warehouse Inventory Officer`
     - `Transfer Request Manager`, where approval rights are needed

2. Warehouses
   - Open each warehouse.
   - Set the `Inventory Manager`.
   - Confirm each warehouse has a stock location configured.

3. Transit Locations
   - Go to `Inventory -> Configuration -> Locations`.
   - Find or create the transit location used between warehouses.
   - Set `Inter-warehouse Destination Warehouse` on that transit location.
   - This mapping tells the request which transit location to use for the destination receipt.

4. Dependencies
   - Inventory, Sales, POS, Mail, and Stock Accounting must be available because replenishment reads Sales Orders and POS Orders.

## Standard Transfer Request Flow
1. The destination warehouse user opens `Inventory -> Operations -> Inter-warehouse Transfer Requests`.
2. Create a new request.
3. Confirm the `Destination Warehouse`.
4. Select the `Source Warehouse`.
5. Add product lines manually or use `Populate From Sales`.
6. Click `Submit`.
7. The Source Warehouse Inventory Officer validates availability.
8. The Transfer Request Manager approves the request.
9. Approval creates:
   - outgoing picking from source warehouse to transit
   - incoming picking from transit to destination warehouse
10. The requester opens the incoming receipt from the request banner.
11. The requester validates the incoming receipt.
12. The requester returns to the request and clicks `Acknowledge Receipt`.

## Printing Transfer Requests
Each transfer request has a **Print** button in the form header. The PDF includes:

- Request number, requester, date, and current state
- Source and destination warehouse
- Product lines table with product name, UoM, and quantity
- **Checkbox column** at the end of each row for the assembly team to tick off items as they are picked
- **Signature block** at the bottom with spaces for:
  - Picked By (name / signature / date)
  - Verified By - Assembly (name / signature / date)
  - Received By (name / signature / date)

The report is also available from the list view via the Print menu (action binding).

## Replenishment From Sales
Use replenishment when a warehouse or shop needs stock based on what was recently sold.

### Sales Order Replenishment
1. Open or create a Transfer Request.
2. Click `Populate From Sales`.
3. Set `Source` to `Sales Orders`.
4. Choose the period:
   - last 1 day
   - last 2 days
   - last 1 week
   - last 2 weeks
   - last 1 month
   - custom period
5. Optionally select a customer.
6. Optionally select a salesperson.
7. Choose `Replace Existing Lines` or `Merge With Existing Lines`.
8. Click `Populate Lines`.

The wizard groups sold quantities by product and creates one transfer line per product.
Only confirmed Sales Orders are included.

### POS Replenishment
1. Open or create a Transfer Request.
2. Click `Populate From Sales`.
3. Set `Source` to `POS Orders`.
4. Choose the sales period.
5. Select one or more POS shops.
6. Choose `Replace Existing Lines` or `Merge With Existing Lines`.
7. Click `Populate Lines`.

Only paid, done, or invoiced POS Orders are included.

### Replace vs Merge
- `Replace Existing Lines`: clears the current active lines and rebuilds the request from the selected sales period.
- `Merge With Existing Lines`: adds sold quantities to matching products and creates new lines for products not already listed.

### When Replenishment Can Be Used
Replenishment can be used before approval:
- Draft
- Submitted
- Availability Validated

It cannot be used after approval because approval creates the outgoing and incoming stock pickings.

## Line Review Indicators
Each transfer request line has a `Review Status` badge.

- `Unchanged`: line matches the submitted baseline.
- `New`: line was added after the request was submitted.
- `Modified`: product, unit of measure, or quantity changed after submission.
- `Excluded`: line was removed from the active request after submission.

Excluded lines remain visible for review instead of disappearing. They are skipped when checking availability
and when pickings are created.

The product grid also includes original product, original unit of measure, and original quantity columns.
These help reviewers compare what was submitted against what changed later.

## Scheduled POS Replenishment
The module also supports scheduled POS replenishment through configurations.

### Setup
1. Enable `Enable POS Replenishment Requests` in Settings.
2. Open `Inventory -> POS Replenishment`.
3. Create a configuration.
4. Set:
   - source warehouse
   - destination warehouse
   - requester
   - POS shops
   - allowed products, if needed
   - quantity rule
   - run days
   - pending request behavior

The POS Replenishment form shows `Global Scheduler Enabled`. If this is off, scheduled runs will not process
even when run days are selected. The `Run Now` button can still be used to test a configuration manually.

### Quantity Rules
- `Exactly Sold Quantity`: request exactly what was sold.
- `Sold Quantity + Fixed Buffer`: add a fixed extra quantity.
- `Sold Quantity + Percentage Buffer`: add a percentage buffer.

### Smart Restock (Destination-Aware Replenishment)
POS replenishment includes smart criteria to prevent overstocking and prioritize restocking based on actual demand:

1. **Destination Stock Deduction** (`Dest Stock Policy`):
   - `Ignore Destination Stock`: legacy behavior, requests the full sold quantity regardless of what is already at the destination.
   - `Deduct Destination Stock From Need`: subtracts the quantity currently on hand at the destination warehouse from the replenishment need. For example, if 15 units were sold but the destination already has 10, only 5 are requested.

2. **Safety Stock Days** (`Dest Safety Stock Days`):
   - Ensures the destination maintains a minimum number of days of stock cover.
   - If a product sells 2 units/day and safety stock is set to 3 days, at least 6 units are requested even if current stock covers part of that need.
   - Set to 0 to disable this feature.

3. **Velocity-Based Priority** (`Velocity Lookback Days`):
   - Products are ranked by their sales velocity (units per day) over a configurable lookback period (default 30 days).
   - High-velocity products appear first on the transfer request, ensuring the most in-demand items are picked and shipped first.
   - This replaces the default alphabetical or insertion-order listing.

### Pending Request Behavior
- `Ignore`: skip this run if a previous request is still open.
- `Cancel Previous`: cancel open requests and create a fresh one.
- `Merge`: add new demand into an existing pending request.

### Run Modes
- Scheduler: runs daily and only processes configurations scheduled for that weekday.
- Manual: use the `Run Now` button on a POS Replenishment configuration.

### Run Diagnostics
Each configuration records the result of the most recent run:
- `Last Run Status`
- `Last Run Message`
- demand window start and end
- number of products found
- total demand quantity

If `Run Now` says no demand was found, check the demand window first. After a successful run, the next run starts
from `Last Successful Run`, so it only processes new POS sales. Use `Reset Demand Window` when you intentionally
want the next run to look back using `Initial Lookback Days` again.

## Where To Validate Receipts
The receipt is an incoming picking, usually named like `WH/IN/...`.
Open it from the Transfer Request banner using `Open Incoming Receipt`.

Do not validate a delivery order for the destination warehouse. The receiving team validates the incoming receipt.

## Common Issues
- `Inter-warehouse transfers must be created from a Transfer Request.`
  - Create the transfer from the Transfer Request screen instead of manually creating an inter-warehouse picking.

- `No transit location configured for destination warehouse ...`
  - Open the transit location and set `Inter-warehouse Destination Warehouse`.

- `Approve` or `Validate Availability` button is missing.
  - Check the user's groups and `Home Warehouse`.
  - Confirm the request source warehouse matches the user's home warehouse for availability validation.

- Request is stuck on `Approved`.
  - Open the incoming receipt and validate it as the requester.
  - Then click `Acknowledge Receipt` on the request.

- Replenishment found no products.
  - Confirm the selected period contains confirmed Sales Orders or paid/done POS Orders.
  - Confirm the sold products are storable products.
  - For POS replenishment, confirm the correct POS shop was selected.
  - Check the run diagnostics window. If it starts after the sales you expected, click `Reset Demand Window` and run again.

- Scheduled POS replenishment does not run.
  - Confirm `Enable POS Replenishment Requests` is enabled in Inventory Settings.
  - Confirm `Global Scheduler Enabled` is on in the POS Replenishment configuration form.
  - Confirm the configuration itself is enabled.
  - Confirm today's weekday is selected on the configuration.
  - Check Odoo Scheduled Actions for `POS Replenishment: Generate Transfer Requests`.

## Testing
Tests are located in:

```text
custom/stock_internal_transfer_approval/tests
```

Example command:

```bash
./odoo-bin -d YOUR_DB -u stock_internal_transfer_approval --test-enable --stop-after-init
```

Replace `YOUR_DB` with the test database name and include your normal `--addons-path` if needed.

## Team Notes
- Requests should be reviewed before approval, especially when line badges show `New`, `Modified`, or `Excluded`.
- Replenishment is a helper for calculating demand; the approval flow still controls whether stock moves.
- After approval, stock pickings are the source of truth for actual movement.
- Keep warehouse, user, and transit-location setup current as teams or locations change.

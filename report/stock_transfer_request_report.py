from odoo import models


class StockTransferRequestReport(models.AbstractModel):
    _name = "report.stock_internal_transfer_approval.report_transfer_request"
    _description = "Stock Transfer Request Report"

    def _get_report_values(self, docids, data=None):
        docs = self.env["stock.transfer.request"].browse(docids)
        lines_by_doc = {}
        for doc in docs:
            lines_by_doc[doc.id] = [
                {
                    "product": line.product_id.display_name,
                    "uom": line.product_uom_id.name,
                    "qty": line.product_qty,
                }
                for line in doc.line_ids
                if not line.is_excluded and line.product_qty > 0
            ]
        return {
            "doc_ids": docids,
            "doc_model": "stock.transfer.request",
            "docs": docs,
            "lines_by_doc": lines_by_doc,
        }

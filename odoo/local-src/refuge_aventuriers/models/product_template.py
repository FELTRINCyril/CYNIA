from odoo import api, fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    refuge_menu_category = fields.Selection(
        [
            ("biere", "Biere"),
            ("vin_rouge", "Vin rouge"),
            ("vin_blanc", "Vin blanc"),
            ("cocktail", "Cocktail"),
            ("alcool_fort", "Alcool fort"),
            ("soft", "Soft"),
            ("ingredient", "Ingredient"),
        ],
        string="Categorie Refuge",
    )
    refuge_is_ingredient = fields.Boolean("Ingredient critique")
    refuge_stock_minimum = fields.Float("Seuil minimum", digits="Product Unit of Measure")
    refuge_dynamic_cost = fields.Float(
        "Cout dynamique",
        compute="_compute_refuge_dynamic_cost",
        digits="Product Price",
    )
    refuge_available_on_table = fields.Boolean("Disponible commande table", default=True)

    @api.depends(
        "bom_ids.bom_line_ids.product_id.standard_price",
        "bom_ids.bom_line_ids.product_qty",
        "standard_price",
    )
    def _compute_refuge_dynamic_cost(self):
        for template in self:
            bom = self.env["mrp.bom"].search(
                [("product_tmpl_id", "=", template.id), ("type", "=", "phantom")],
                limit=1,
            )
            if bom:
                template.refuge_dynamic_cost = sum(
                    line.product_id.standard_price * line.product_qty for line in bom.bom_line_ids
                )
            else:
                template.refuge_dynamic_cost = template.standard_price

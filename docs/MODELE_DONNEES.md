# Modele de donnees - Refuge des Aventuriers

Document de reference du livrable "Modele de donnees".

## Modeles principaux
- `product.template`
- `mrp.bom`
- `stock.warehouse.orderpoint`
- `res.partner`
- `loyalty` (via champs personnalises + POS)
- `pos.order` / `pos.order.line`
- `stock.move` (standard Odoo, utilise via flux POS/stock)
- `refuge.table`
- `refuge.service.order` / `refuge.service.order.line`
- `hr.employee`
- `refuge.employee.availability`
- `refuge.schedule.week` / `refuge.schedule.shift`

## Relations clefs et justification
- `refuge.service.order` -> `refuge.table` (Many2one): une commande est liee a une table optionnelle.
- `refuge.service.order` -> `res.partner` (Many2one): une commande peut etre rattachee a un client Odoo.
- `refuge.service.order` -> `refuge.service.order.line` (One2many): une commande contient plusieurs lignes.
- `refuge.service.order.line` -> `product.product` (Many2one): chaque ligne correspond a un article vendu.
- `refuge.schedule.week` -> `refuge.schedule.shift` (One2many): une semaine contient plusieurs shifts.
- `refuge.schedule.shift` -> `hr.employee` (Many2one): un shift est affecte a un employe.
- `hr.employee` -> `refuge.employee.availability` (One2many): disponibilites hebdomadaires de l'employe.
- `product.template` -> `mrp.bom` (One2many logique): recettes cocktails/alcools en BoM phantom.
- `product.template` -> `product.supplierinfo` (One2many standard): fournisseurs et delais d'achat.

## Diagramme simplifie

```mermaid
erDiagram
  RES_PARTNER ||--o{ REFUGE_SERVICE_ORDER : "client"
  REFUGE_TABLE ||--o{ REFUGE_SERVICE_ORDER : "table"
  REFUGE_SERVICE_ORDER ||--|{ REFUGE_SERVICE_ORDER_LINE : "lignes"
  PRODUCT_PRODUCT ||--o{ REFUGE_SERVICE_ORDER_LINE : "article"

  HR_EMPLOYEE ||--o{ REFUGE_EMPLOYEE_AVAILABILITY : "disponibilites"
  REFUGE_SCHEDULE_WEEK ||--o{ REFUGE_SCHEDULE_SHIFT : "shifts"
  HR_EMPLOYEE ||--o{ REFUGE_SCHEDULE_SHIFT : "affectation"

  PRODUCT_TEMPLATE ||--o{ MRP_BOM : "recette"
  PRODUCT_TEMPLATE ||--o{ STOCK_WAREHOUSE_ORDERPOINT : "reappro"
  POS_ORDER ||--o{ POS_ORDER_LINE : "lignes POS"
```

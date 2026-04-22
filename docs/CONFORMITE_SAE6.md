# Conformite SAE6 - Refuge des Aventuriers

Ce document mappe les exigences du sujet vers leur implementation dans le depot.

## 3.1 Gestion clientele
- Import clients depuis donnees source: `refuge_setup.py` (`_ensure_clients`)
- Fidelite 1 point / euro: `models/pos_order.py` (`earned_points = int(max(order.amount_total, 0))`)
- Paliers 50/100/200: `static/src/pos/refuge_pos.js` + `models/res_partner.py`
- Expiration 6 mois inactivite: `models/res_partner.py` + cron `data/ir_cron.xml`
- Solde visible ticket/POS: `static/src/pos/refuge_pos.xml`

## 3.2 Produits & stock
- Creation catalogue + categories: `refuge_setup.py` (`_ensure_products`)
- Suivi stock: produits en `type=product`, update quants (`_ensure_stock_levels`)
- Nomenclatures cocktails/alcools: `_ensure_boms` + `mrp.bom` phantom
- Conso ingredients a la vente: `models/pos_order.py` (`_refuge_sync_after_payment`)
- Cout de revient: `models/product_template.py` (`refuge_dynamic_cost`)

## 3.3 Achats & reappro
- Fournisseurs et delais: `_ensure_suppliers`
- Liaison produits/fournisseurs: `_ensure_products` (seller_ids)
- Reappro stock mini: `_ensure_orderpoints`

## 3.4 POS
- POS bar configure: `_ensure_pos_config`
- Categories POS organisees: `_ensure_reference_data` + `_ensure_pos_config`
- Fidelite integree en caisse: `static/src/pos/refuge_pos.js`
- Cohabitation POS + app table: modele commun `refuge.service.order`

## 3.5 App OWL commande table
- QR/table token: `models/refuge_table.py`
- Interface client categories + panier + total + confirmation: `static/src/frontend/*`
- Bouton passer commande: `RefugeCartPanel`
- Espace barman temps reel: `RefugeBarmanDashboard` (polling 5s)
- Etats commande preparation/prete: `models/refuge_service_order.py`
- Gestion erreurs reseau: `refuge_table_app.js` + `refuge_dashboards.js`

## 3.6 App OWL planning
- Disponibilites employees: `refuge.employee.availability`
- Generation auto: `refuge.schedule.week.action_generate_proposal`
- Validation/modification manuelle: vues planning + dashboard OWL planning
- Contraintes legales appliquees:
  - max 10h/jour: contraintes `refuge.schedule.shift`
  - repos min 11h: contraintes `refuge.schedule.shift`
  - pas de shift lundi: creneaux societe (mardi->dimanche)
  - couverture ouverture: generation sur creneaux societe
  - min 1 barman par creneau: selection + contrainte server-side

## Livrables documentation
- Journal IA: `AI_LOG.md`
- Architecture OWL: `docs/OWL_ARCHITECTURE.md`
- Modele de donnees: `docs/MODELE_DONNEES.md`
- Algo planning: `odoo/local-src/refuge_aventuriers/PLANNING_ALGORITHM.md`

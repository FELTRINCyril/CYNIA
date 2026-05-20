# Comparaison SAE6 / Excel / implementation Odoo

Document de reference : `SAE6 Refuge Aventuriers.pdf`  
Donnees : `data/Refuge des Aventuriers - Donnees.xlsx`

## 1. Donnees Excel attendues vs import

| Feuille | Attendu (SAE6) | Import module | Statut |
|---------|----------------|---------------|--------|
| Produits | 47 references | 47 lignes importees + BOM cocktails | OK |
| Clients | 15 clients | 15 clients (email obligatoire) | OK |
| Fournisseurs | 6 fournisseurs | 6 partenaires + delais | OK |
| Employes | 4 employes | 4 + alignement noms reference (Corentin vs Pierre) | OK |
| Disponibilites | 4 lignes O/X/~ | Sync apres employes de reference | Corrige v1.2.16 |

## 2. Volet Odoo natif (PDF section 3)

### 3.1 Clientele & fidelite

| Exigence | Implementation | Statut |
|----------|----------------|--------|
| Import clients Contacts | `refuge_setup._ensure_clients` | OK |
| 1 pt / euro | `pos_order` + `res_partner.refuge_apply_loyalty_change` | OK |
| 50 / 100 / 200 pts paliers | POS `refuge_pos.js` + statut partenaire | OK |
| Expiration 6 mois inactivite | `res_partner` + cron `ir_cron.xml` | OK |
| Solde sur ticket + POS | `refuge_pos.xml` ticket + ecran paiement | OK |
| Consultation client au POS | Selection client standard Odoo | OK |

### 3.2 Produits & stock

| Exigence | Implementation | Statut |
|----------|----------------|--------|
| Catalogue complet | Import Excel | OK |
| Categories bar/vin/cocktail/ingredient | `refuge_menu_category` + POS categories | OK |
| BOM phantom cocktails | `_ensure_boms` + destock POS | OK (heuristiques recettes) |
| Cout dynamique visible | `product_template.refuge_dynamic_cost` | OK |
| Alertes stock minimum | `refuge_stock_minimum` + orderpoints | OK |

### 3.3 Achats

| Exigence | Implementation | Statut |
|----------|----------------|--------|
| Fournisseurs | Import Excel | OK |
| Prix achat par fournisseur | `product.supplierinfo` dans `_ensure_products` | OK |
| Regles reappro | `stock.warehouse.orderpoint` | OK |
| Demo bon de commande | `_ensure_demo_purchase_orders` | OK (demo) |

### 3.4 Point de vente

| Exigence | Implementation | Statut |
|----------|----------------|--------|
| Config POS nom / categories | `_ensure_pos_config` | OK |
| Methodes de paiement | `_ensure_pos_payment_methods` + plan comptable `l10n_fr` | Corrige v1.2.16 |
| Fidelite POS | `refuge_pos.js` | OK |
| Decote stock cocktails | BOM phantom a la validation POS | OK |
| Coexistence POS + commande table | `pos.order` (`refuge_source` table/pos) | OK |

### 3.5 Commande table OWL

| Exigence | Implementation | Statut |
|----------|----------------|--------|
| QR par table | `refuge.table` token + URL `/refuge/app?table=` | OK |
| Menu par categories | `RefugeOrderPanel` | OK |
| Panier + commande | `refuge_order.js` | OK |
| Paiement au comptoir | Pas de paiement en ligne (voulu) | OK |
| Espace barman temps reel | App OWL onglet Commandes + refresh 5s | OK |
| Etats attente / prep / pret | `pos.order.refuge_preparation_state` | OK |
| Responsive | SCSS table app | OK |

### 3.6 Planning OWL

| Exigence | Implementation | Statut |
|----------|----------------|--------|
| 4 employes configures | `hr.employee` + reference data | OK |
| Disponibilites O/X/~ | `refuge.employee.availability` | OK |
| Generation auto | `refuge.schedule.week.action_generate_proposal` | OK |
| Validation / edition | Calendrier OWL admin | OK |
| Max 10h/jour | Contraintes shift | OK |
| Repos 11h | Contraintes shift | OK |
| 24h/semaine | `refuge_weekly_hours` | OK |
| Ferme lundi | `refuge.company.opening.day` | OK |
| 1 barman par creneau | `_check_barman_presence_per_slot` | OK |
| Algorithme documente | `PLANNING_ALGORITHM.md` | OK |

## 3. Volet OWL / roles

| Role SAE6 | Implementation | Statut |
|-----------|----------------|--------|
| Client QR | guest/client + commande | OK |
| Barman | employee + onglets Commandes/Calendrier | OK |
| Admin | `group_refuge_manager` + vue complete | Corrige v1.2.16 (assignation admin) |
| Groupe `Refuge Barman` menus Odoo | `group_refuge_barman` assigne aux employes | Corrige v1.2.16 |

## 4. Ecarts connus / limites

| Sujet | Detail | Priorite |
|-------|--------|----------|
| Planning couverture 90h vs 80h | Alerte `uncovered_hours` documentee | Info |
| Recettes Excel | Parsing heuristique (noms ingredients) | Moyen |
| 12 tables | Hors Excel, ajoute pour exploitation reelle | OK metier |
| Donnees demo | Clients/commandes supplementaires `[DEMO]` | Optionnel |
| Logo POS | Pas de fichier logo fourni dans le repo | Bas |
| Session POS ouverte | Paiements / plan salle reportes si session active | Fermer session POS puis `-u` |
| Plan comptable absent | `_ensure_company_accounting` installe `l10n_fr` | Corrige v1.2.16 |

## 5. Commandes utiles

```bash
# Mise a jour module + conformite SAE
docker compose exec odoo odoo -d odoodb3 -u refuge_aventuriers --stop-after-init --workers=0 --http-port=8079 && docker compose restart odoo

# Re-import complet (shell Odoo), sans purger les demos
env['refuge.setup.service'].run_sae_compliance_refresh()

# Reset « strict » SAE + Excel : purge [DEMO], clients hors feuille Clients, puis reimport complet
# Voir aussi docs/ANALYSE_DONNEES_SAE6.md
env['refuge.setup.service'].run_sae_data_master_reset()
```

## 6. Verification manuelle recommandee

1. Fermer toute session POS ouverte.
2. Mettre a jour le module (`-u refuge_aventuriers`).
3. Point de vente → Configuration → verifier **Espèces Refuge** et **Carte / Banque**.
4. Ouvrir POS → plan **12 tables** + fidelite client.
5. Scanner QR table → passer commande → voir dans app Commandes.
6. Planning → generer semaine → valider.

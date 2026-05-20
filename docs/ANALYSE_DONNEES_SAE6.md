# Analyse complète — données SAE6 « Le Refuge des Aventuriers »

Ce document recense **tout ce que le sujet et le fichier Excel exigent** pour la base Odoo, afin de ne rien omettre en soutenance. Il complète `odoo/local-src/refuge_aventuriers/COMPARAISON_SAE6.md`.

**Sources officielles du périmètre**

| Source | Emplacement dans le dépôt |
|--------|---------------------------|
| Cahier des charges | `odoo/local-src/SAE6 Refuge Aventuriers.pdf` |
| Données tabulaires | `odoo/local-src/refuge_aventuriers/data/Refuge des Aventuriers - Donnees.xlsx` (copie de référence aussi sous `odoo/local-src/`) |
| Brief projet | `docs/PROJECT_SAE6.md` |

---

## 1. Données Excel — feuilles et contenu attendu

Le module lit le classement via `refuge.setup.service._load_workbook_data()` (même logique que l’import : `zipfile` + XML). Contrôle effectué sur le fichier actuel du dépôt :

| Feuille | Rôle | Contenu vérifié |
|---------|------|-----------------|
| **Produits** | Catalogue, coûts, marges, UoM, stock mini/courant, fournisseur, recettes | **47** lignes produit + en-tête (≈ 48 lignes non vides) ; colonnes : `Nom`, `Catégorie`, `Prix de vente (€)`, `Coût (€)`, `Fournisseur`, `Recette / Composition`, `Unité de vente`, `Stock actuel`, `Stock minimum`, `Notes`. |
| **Clients** | Contacts + fidélité initiale | **15** clients + en-tête ; colonnes : `Nom`, `Prénom`, `Email`, `Téléphone`, `Date de naissance`, `Date 1ère visite`, `Points fidélité`, `Montant total dépensé (€)`, `Notes`. L’import fabrique le nom affiché « Prénom Nom ». La **date de 1ère visite** ne doit pas servir de « dernière activité fidélité » : pour tout client avec des points dans l’Excel, `refuge_loyalty_last_activity` est mise à **aujourd’hui** à l’import, sinon la règle d’**expiration 6 mois** remettait les points à 0 à l’affichage de la fiche. |
| **Employés** | RH temps partiel (20 h) | **4** employés + en-tête ; la feuille cite **Pierre Leblanc** : le code le rattache ensuite à **Corentin Leblanc** via `refuge_reference_data.py` (`legacy_names`). |
| **Fournisseurs** | Achats, délais | **6** fournisseurs + en-tête ; colonnes alignées avec `_ensure_suppliers` (`Nom fournisseur`, `Pays`, `Ville`, `Adresse`, `Email`, `Téléphone`, `Délai livraison (jours)`, `Conditions de paiement`, `Produits fournis`). |
| **Disponibilités Planning** | Grille O / X / ~ pour l’algo | Lignes **titre + légende** puis en-tête (`Employé`, jours, `Préférence horaire`). Les noms « Pierre Leblanc » etc. sont résolus vers les employés **après** `sync_reference_team_data()`. |

---

## 2. Exigences métier (structure du PDF / SAÉ)

Synthèse alignée sur les sections habituelles du livrable et sur `COMPARAISON_SAE6.md` :

### 2.1 Contexte et périmètre

- Migration d’**EBP** vers **Odoo 17**.
- Bar ~**4 employés** à temps partiel, petit catalogue, POS bar / restaurant.
- Cohabitation **commande caisse (POS)** et **commande table (OWL)** sur les **mêmes modèles Odoo** (`pos.order`, stocks, fidélité).

### 2.2 Clientèle et fidélité

- Import des **15 clients** depuis l’Excel.
- **1 point / euro** dépensé ; paliers **50 / 100 / 200** points (ex. 5 %, 10 %, boisson offerte selon règles du programme).
- **Expiration** des points après **6 mois** sans activité (cron / champs métier — voir module).
- **Ticket / POS** : affichage solde et mouvements cohérents avec `loyalty` / `pos_loyalty` et correctifs `refuge_aventuriers`.

### 2.3 Produits, nomenclatures et stock

- **47 références** importées ; catégories cohérentes (bière, vin, cocktail, alcool fort, soft, ingrédients).
- **BoM fantômes** pour cocktails / recettes (composition dérivée des colonnes recette — heuristique documentée).
- **Stock minimum**, **qtés** initiales, **règles de réappro** (`orderpoint`) et prise en compte des **délais fournisseur**.

### 2.4 Achats

- **6 fournisseurs** ; prix d’achat via `product.supplierinfo`.
- Capacité de déclencher / illustrer un **bon de commande** en rupture simulée (scénario démo optionnel dans le setup historique).

### 2.5 Point de vente (POS)

- Configuration **Refuge** : catégories, modes de paiement (après plan comptable **FR** ou fallback), lien **restaurant / tables**.
- **Fidélité** intégrée au flux natif (récompenses, client sur commande).
- Tables : le module synchronise **12 tables** métier (`refuge.table`) avec le plan de salle POS (hors Excel, usage opérationnel SAE).

### 2.6 Application OWL — commande table

- Accès **QR** par table, menu, panier, pas de paiement en ligne (paiement comptoir).
- **Espace barman** : file des commandes, états **attente / préparation / prête** (champs sur `pos.order`), rafraîchissement temps réel.
- Interface **responsive** (ex. deux résolutions testées en manuel).

### 2.7 Application OWL — planning

- **4 employés**, disponibilités **O / X / ~** depuis l’Excel.
- Génération / édition avec contraintes : **max 10 h** d’affilée, **11 h** de repos entre deux shifts, **20 h / semaine** contractuelles, **couverture** des créneaux (dont **au moins un barman** par créneau selon implémentation).
- **Horaires d’ouverture** pilotés par la **société** (grille jour/soir, lendemain pour fin après minuit).
- **Emploi du temps type** vs semaines personnalisées (comportement documenté dans le code société / planning).

### 2.8 Rôles et sécurité

- **Client** (invité / compte portal le cas échéant), **employé / barman**, **admin**.
- Accès POS pour les profils qui encaissent ; groupes `group_refuge_barman`, `group_refuge_manager`.

### 2.9 Livrables pédagogiques

- Documentation, schémas (ex. `docs/MODELE_DONNEES.md`, `docs/OWL_ARCHITECTURE.md`), **journal IA** (`AI_LOG.md`), plan de tests / démo.

---

## 3. Écarts fréquents et jeu de démonstration `[DEMO]`

- Le **hook** `post_init_hook` exécute `run_full_setup()`, qui appelle `_ensure_demo_dataset()` : clients fictifs **« [DEMO] »**, commandes POS brouillon de démo, RFQ de démo, semaines de planning de démo, en-têpes de ticket **localhost**.
- Ces éléments **ne font pas partie** des 15 clients / 47 produits du fichier officiel.
- Pour retrouver **strictement** le périmètre Excel + SAE, utiliser la remise à plat décrite en section 4.

---

## 4. Remettre les données « comme demandé »

### 4.1 Commande Odoo (shell)

Après **fermeture des sessions POS** si possible (évite les verrous sur plan de salle / paiements) :

```bash
docker compose exec odoo odoo shell -d odoodb3 --no-http
```

```python
env["refuge.setup.service"].run_sae_data_master_reset()
env.cr.commit()
```

Cette méthode :

1. Vérifie la présence du fichier **Excel** (`data/` ou `local-src/`).
2. **Purge** clients / commandes POS / achats marqués **`[DEMO]`** et retire les en-têpes ticket **localhost** sur le POS Refuge.
3. **Supprime** les partenaires `refuge_partner_type = client` dont l’**e-mail** n’est **pas** dans la feuille Clients, s’ils n’ont **pas** d’utilisateur lié et **aucune** commande POS (évite de casser l’historique utile).
4. Relance **`run_sae_compliance_refresh()`** : société, compta, import complet Excel, équipe, planning, stocks, BOM, POS, fidélité, droits admin.

### 4.2 Alternative légère (sans purge clients hors Excel)

```python
env["refuge.setup.service"].run_sae_compliance_refresh()
env.cr.commit()
```

### 4.3 Limites (à connaître pour la soutenance)

- Les **commandes POS payées** ou les **clients** déjà liés à des commandes ne sont **pas** supprimés par sécurité ; une base « neuve » ou une copie de démo dédiée reste l’idéal pour une démo figée.
- Les **12 tables** ne sont pas dans l’Excel : elles restent créées par `_ensure_tables()` (exigence d’exploitation QR).
- Les **recettes** cocktail dépendent du texte libre Excel : ce n’est pas une saisie ligne à ligne du PDF.

---

## 5. Vérifications manuelles recommandées (checklist)

1. **Contacts** : 15 clients avec e-mails Excel ; pas de clients `@refuge.demo` si le reset a été joué.
2. **Produits** : 47 articles « bar » + produit technique fidélité si présent.
3. **Employés** : 4 fiches ; noms finaux **Corentin Leblanc** (et pas Pierre) après `sync_reference_team_data`.
4. **Planning** : grille disponibilités cohérente avec la feuille ; ouverture **lundi fermé** selon `_ensure_company_profile`.
5. **POS** : modes de paiement, plan **12 tables**, fidélité testable avec un client du fichier.
6. **App table** : QR, commande, file barman.

---

*Document généré pour cadrage SAE ; le détail « statut OK / corrigé » par ligne fonctionnelle reste dans `COMPARAISON_SAE6.md`.*

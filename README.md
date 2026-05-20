# CYNIA — Le Refuge des Aventuriers

Projet SAE 6.Integ.01 (BUT Informatique) : migration ERP vers Odoo 17 et developpement d'interfaces OWL pour **Le Refuge des Aventuriers**.

## Objectifs du projet

- Migrer et configurer Odoo pour un bar (clients, produits, achats, stock, POS).
- Implementer un programme de fidelite.
- Ajouter une application OWL de commande sur table (QR code + espace barman).
- Ajouter une application OWL de planning employes avec generation automatique.

## Perimetre fonctionnel implemente

- **Clients & fidelite**: import clients, points, paliers, expiration.
- **Produits & stock**: catalogue, categories, unites de vente, seuils mini.
- **Nomenclatures cocktails**: BoM configurees pour deduction des ingredients.
- **Fournisseurs & reappro**: fournisseurs lies aux produits + regles de reappro.
- **POS**: configuration du point de vente et categories de vente.
- **Commande table (OWL)**: interface client + espace barman temps reel.
- **Planning (OWL)**: disponibilites, proposition automatique, edition manuelle.
- **Horaires d'ouverture dynamiques**: configures dans la societe et utilises par l'algo planning.

## Donnees sources

- `odoo/local-src/Refuge des Aventuriers - Donnees.xlsx`
- `odoo/local-src/SAE6 Refuge Aventuriers.pdf`

## Arborescence utile

- Module metier principal: `odoo/local-src/refuge_aventuriers`
- Configuration Docker: `docker-compose.yml`
- Documentation additionnelle: `docs/PROJECT_SAE6.md`, `docs/COLLABORATEUR_SETUP.md`, **`docs/ANALYSE_DONNEES_SAE6.md`** (checklist complète PDF + Excel et commande de reset données)
- Livrables documentation:
  - `AI_LOG.md`
  - `docs/OWL_ARCHITECTURE.md`
  - `docs/MODELE_DONNEES.md`
  - `docs/CONFORMITE_SAE6.md`

## Lancement rapide

```bash
docker compose up -d db odoo
```

Application Odoo disponible sur [http://localhost:8071](http://localhost:8071).

## Mise a jour module apres modifications

```bash
docker compose exec odoo odoo -d odoodb3 -u refuge_aventuriers --stop-after-init --workers=0 --http-port=8079
docker compose restart odoo
# Attendre ~10 s puis precharger les assets (evite page blanche au 1er chargement)
sleep 10
curl -sf "http://localhost:8071/web/login" >/dev/null
curl -sf "http://localhost:8071/refuge/login" >/dev/null || true
```

Le POS utilise le login Odoo standard (`/web/login?redirect=/pos/...`). Le login Refuge custom reste sur `/` et `/refuge/login`.


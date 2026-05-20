# Journal IA — SAÉ « Le Refuge des Aventuriers »

Ce document répond au **livrable type journal d’usage de l’IA** prévu par le cahier des charges SAE6 (migration EBP → **Odoo 17**, **fidélité**, **POS**, **deux applications OWL**, **planning employés**, données **Excel**). Il synthétise les échanges enregistrés dans les exports `HistoriqueIA-01` à `HistoriqueIA-06` et les objectifs du projet décrits dans `docs/PROJECT_SAE6.md`.

Chaque entrée suit la même grille : **prompt**, **réponse de l’IA**, **ce qui a été ajusté ou validé côté projet**, **enseignement**.

---

## Entrée 1 — Environnement Docker et collaboration (Windows / Mac)

- **Prompt utilisé** : Un collègue ne peut pas lancer l’instance après `git clone` / `docker compose up` ; erreur DNS/Caddy sur un registre OVH privé, puis `camptocamp/odoo-project:18.0-1.0.2` introuvable sur Docker Hub.
- **Ce que l’IA a produit** : Diagnostic (registre privé, guillemet parasite dans le tag, tag public inexistant) ; procédure complète PowerShell (clone, correction `FROM`, `docker compose build`, `up`) ; alternative `ghcr.io/camptocamp/odoo-project:18.0-latest` ou retour au registre OVH avec `docker login`.
- **Ce qu’on a modifié** : Compréhension que l’image de base dépend du dépôt (privée vs publique) ; procédure de dépannage réseau/DNS pour les environnements scolaires.
- **Ce qu’on a appris** : Aligner **toute l’équipe** sur la même source d’image Docker et documenter les prérequis réseau évite des heures de support à chaque clone.

---

## Entrée 2 — Instance locale, erreur OWL « target is not a valid DOM element »

- **Prompt utilisé** : Lancer l’instance ; l’app Refuge n’affiche qu’un fond ; console : `Cannot mount component: the target is not a valid DOM element`.
- **Ce que l’IA a produit** : Identification d’un montage Owl trop tôt sur `document.body` ; proposition d’un conteneur dédié et de `whenReady`.
- **Ce qu’on a modifié** : Ajout de `#refuge-app-root` dans la page et montage Owl après chargement du DOM (`main.js` + vue index).
- **Ce qu’on a appris** : En Odoo/OWL, le **point de montage** doit exister et être stable avant `App.mount` — sinon écran vide sans message clair pour l’utilisateur final.

---

## Entrée 3 — Données métier : Tetras, employés, société, fournisseurs, Excel

- **Prompt utilisé** : Liste de tâches (supprimer Tetras, créer utilisateurs employés, UoM produits, date d’embauche, champ poste standard, tableau fournisseurs auto, horaires, etc.).
- **Ce que l’IA a produit** : Audit module puis implémentations (suppression module Tetras du périmètre, `refuge_hire_date`, bascule vers `job_title` puis `job_id`, `product.supplierinfo` sur partenaires, affichage UoM, setup depuis Excel).
- **Ce qu’on a modifié** : Correctifs itératifs après erreurs (`refuge_job_label` colonne manquante — cache/upgrade) ; import des unités de vente depuis la colonne *Unité de vente* du fichier Excel.
- **Ce qu’on a appris** : Toute **suppression de champ** exige upgrade propre **et** nettoyage des vues/métadonnées référençant encore l’ancien nom ; l’Excel doit être versionné pour la **reproductibilité** du setup.

---

## Entrée 4 — Société, horaires d’ouverture : du texte à la configuration pilotant le planning

- **Prompt utilisé** : Où voir les horaires dans l’UI ; nom de société ; supprimer `refuge_notes` ; ne pas dupliquer `job_title` ; puis exiger que les horaires ne soient plus en dur dans `refuge_schedule.py`.
- **Ce que l’IA a produit** : Champs sur `res.company`, onglet Refuge dans la fiche société ; explication que `refuge_schedule.py` sert au **moteur** de génération, pas seulement à l’affichage ; refonte vers créneaux éditables puis grille hebdo (jour/soir, lendemain pour fin après minuit).
- **Ce qu’on a modifié** : Modèles `refuge.company.opening.slot` / `refuge.company.opening.day`, validations anti-chevauchement, génération des slots pour l’app ; correctifs après erreurs serveur (`refuge_notes` alias temporaire vers `comment`).
- **Ce qu’on a appris** : Séparer **donnée éditable métier** (société) et **algo** évite les incohérences « papier vs code » et permet d’expliquer en soutenance où se configure l’ouverture.

---

## Entrée 5 — Pilotage projet GitHub (labels, jalons, issues, board)

- **Prompt utilisé** : Créer labels, milestones M1–M5, issues détaillées depuis le PDF ; puis « Fais tout » (board, priorités, sprints) ; documentation de la méthode.
- **Ce que l’IA a produit** : Utilisation de `gh` : labels (`epic`, `odoo-config`, `owl-frontend`, `backend`, `documentation`, `bug`), jalons alignés sur la SAÉ, 17 tickets avec checklists, projet « CYNIA - SAE6 Pilotage Agile », champs Priorité / Effort / Sprint ; fichier `docs/GESTION_PROJET.md`.
- **Ce qu’on a modifié** : Authentification `gh auth login` / device flow nécessaire une fois sur la machine.
- **Ce qu’on a appris** : Le **cahier des charges** se traduit bien en **couverture de tickets** ; sans auth CLI, l’automatisation s’arrête — prévoir ce passage en amont.

---

## Entrée 6 — Commandes table, RSO et alignement avec le POS (exigence « même flux Odoo »)

- **Prompt utilisé** : Où trouver les numéros `RSO/...` ; le module ouvre directement l’app OWL ; le PDF semble exiger des commandes **POS**.
- **Ce que l’IA a produit** : Clarification initiale `refuge.service.order` vs `pos.order` ; ajustements de menu ; proposition de sync vers POS ; session POS manquante ; auto-création de session pour débloquer la sync.
- **Ce qu’on a modifié** : Évolution ultérieure (voir entrée 9) vers **tout `pos.order`** pour supprimer la double pile ; cette entrée documente la phase d’apprentissage et les garde-fous POS.
- **Ce qu’on a appris** : Dès qu’on duplique un flux métier hors modèles natifs, il faut **tracer** où vit la « vérité » comptable/caisse pour rester crédible face au sujet.

---

## Entrée 7 — Audit « PDF vs instance » et fermeture des écarts documentés

- **Prompt utilisé** : Liste exhaustive des non-conformités ; puis « corriger tout pour être 100 % conforme ».
- **Ce que l’IA a produit** : Matrice d’écarts (architecture OWL monolithique, erreurs réseau, contraintes planning, livrables doc, Excel absent du repo, etc.) puis correctifs : refactor composants (`RefugeMenuList`, `RefugeCartPanel`…), try/catch et messages utilisateur, contraintes légales + présence barman, vues calendrier, livrables `AI_LOG.md`, `docs/OWL_ARCHITECTURE.md`, `docs/MODELE_DONNEES.md`, `docs/CONFORMITE_SAE6.md`.
- **Ce qu’on a modifié** : Plusieurs passes UX planning (cartes → vrai calendrier → style Tetras) ; corrections XML vides, `Number()` interdit dans templates OWL, fermeture de jours selon société.
- **Ce qu’on a appris** : La **conformité** est itérative : le PDF + données + démo doivent être suivis par des **preuves** (fichiers, captures, tests).

---

## Entrée 8 — Application unifiée (Control Center) : navigation, staff, profil, stock

- **Prompt utilisé** : Sticky panier, textes calendrier, droits employés (lecture planning, édition préférences), profil avec mot de passe, page `/` login Refuge, bouton retour Odoo, vue d’ensemble, pagination stock, harmonisation `/web/login`, etc.
- **Ce que l’IA a produit** : nombreux patchs SCSS/XML/JS ; espace barman/planning redirigés vers `/refuge/app` ; emploi du temps type avec semaines « personnalisées » ; toasts contraintes légales ; corrections `min()` SCSS incompatible avec le compilateur Odoo ; login allégé après timeouts post `-u`.
- **Ce qu’on a modifié** : when `/web/login` surchargé provoquait page blanche après upgrade → retour au login standard Odoo pour POS + styles légers `refuge_form.scss` pour `/` et `/refuge/login`.
- **Ce qu’on a appris** : Les **bundles** Odoo mélangent coût de compilation et UX : tout charger sur la page de login est risqué ; séparer les asset bundles par **écran**.

---

## Entrée 9 — Refonte majeure : fin de `refuge.service.order`, statuts cuisine sur `pos.order`

- **Prompt utilisé** : Supprimer commandes de service et la sync ; garder statuts préparation ; tout passer par le POS sans changer le design général.
- **Ce que l’IA a produit** : Champs `refuge_preparation_state`, `refuge_source`, lien table ; migration des données ; API barman sur `pos.order`.
- **Ce qu’on a modifié** : Correctif **`sudo()`** pour utilisateur public (QR) sur création `pos.order` ; ACL sur `refuge.app.service` pour `set_order_state` ; état « terminé » après paiement ; groupe POS pour employés.
- **Ce qu’on a appris** : Quand on bascule sur un modèle **système** (`pos.order`), il faut revoir **droits**, **sessions** et **parcours anonymes** en même temps.

---

## Entrée 10 — Fidélité : module natif `loyalty` / `pos_loyalty`, scénarios table + caisse

- **Prompt utilisé** : S’aligner sur le SAE6 (1 pt/€, paliers 50/100/200, boisson plafonnée, cumul) ; corriger doubles utilisations de points, affichage POS, PDF facture vide (`wkhtmltopdf`), crash `reward_product_id`, validation paiement « pas assez de points » après débit anticipé.
- **Ce que l’IA a produit** : intégration programme natif, plafond boisson sur société, lignes de récompense cohérentes, débit immédiat réservation + remboursement annulation, overrides `validate_coupon_programs` / `confirm_coupon_programs`, tests dans `tests/test_refuge_loyalty.py`, correctifs JS POS.
- **Ce qu’on a modifié** : Ajustements successifs jusqu’aux versions **17.0.1.2.30–1.2.31** (compensation si `recordset` vide sur `validate_coupon_programs`, etc.) ; correction ultérieure **double crédit de points** au paiement dans `_refuge_sync_after_payment` lorsque `pos_loyalty` a déjà crédité le partenaire (ne pas ré-ajouter `earned_points` hors flux « commande table avec débit anticipé »).
- **Qu’on a appris** : **Une seule source de vérité** pour le solde (champ métier + carte Odoo) et des **tests** sur les transitions brouillon → paiement évitent les régressions coûteuses entre app table et POS.

---

## Entrée 11 — UX fidélité « boisson offerte » sur l’app table (simplification et quantités)

- **Prompt utilisé** : UX plus simple (pas de catalogue lourd), message si aucune boisson éligible au panier ; puis stepper pour indiquer **combien d’unités** offrir sur une ligne au lieu d’un simple toggle ; corriger page blanche et erreurs SCSS.
- **Ce que l’IA a produit** : Suppression du panneau catalogue, `loyaltyHint` dynamique, stepper −/+ avec points par ligne, refonte cartes panier (XML + SCSS), correction erreur SCSS (sélecteur `.rta-field__label`) et restauration fonction JS tronquée (`canAddMoreFree`).
- **Ce qu’on a modifié** : Itérations design ; maintien de la logique serveur (`refuge_loyalty_get_options_payload`, pas de `eligible_catalog` côté API après simplification).
- **Ce qu’on a appris** : Les refactorings OWL doivent être validés par **compilation assets** et **console** immédiatement — une erreur de syntaxe ou de SCSS peut rendre toute l’app inutilisable.

---

## Entrée 12 — Maintenance, mises à jour module et scripts utilisateur

- **Prompt utilisé** : Raccourci Apple pour lancer Docker ; lenteur ; commande unique pour `-u refuge_aventuriers` sans « devoir tout éteindre ».
- **Ce que l’IA a produit** : Scripts shell (répertoire projet, `docker compose up -d`, ouverture Chrome) ; rappel que `-u` exige souvent **`docker compose restart odoo`** et hard refresh ; variante `docker compose stop` / `run --rm`.
- **Ce qu’on a modifié** : Version « rapide » du raccourci (ouvre le navigateur sans attendre indéfiniment le `curl`).
- **Ce qu’on a appris** : Documenter la **procédure de mise à jour** dans le README évite d’attribuer à tort des bugs à l’application alors que le serveur sert d’anciens assets.

---

## Synthèse pour la soutenance (lien avec le cahier des charges)

| Thème SAE6 | Travaux principaux issus de l’historique IA |
|------------|---------------------------------------------|
| Intégration Odoo + données | Setup Excel, compta FR, POS, fournisseurs, 47 produits, rôles |
| App OWL commande + barman | Refactor, erreurs réseau, statuts cuisine sur `pos.order`, UX fidélité |
| App OWL planning | Calendrier, contraintes légales, grille société, emploi du temps type |
| Qualité / livrables | Journal IA (ce fichier), schémas, comparaison SAE6, tests fidélité |
| Outils | GitHub Projects, procédures Docker, scripts locaux |

---

*Fin du journal à la date de rédaction (synthèse des exports HistoriqueIA et du périmètre SAE6). Pour le détail « exigence par exigence », se référer aussi à `odoo/local-src/refuge_aventuriers/COMPARAISON_SAE6.md`.*

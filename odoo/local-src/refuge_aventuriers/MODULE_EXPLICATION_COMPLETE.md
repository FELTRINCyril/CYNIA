# Refuge des Aventuriers

## Vue d'ensemble

Le module `refuge_aventuriers` est un addon Odoo 17 qui transforme une base standard en instance metier adaptee au cas du "Refuge des Aventuriers".

L'objectif du module est de couvrir les besoins suivants :

- importer les donnees fournies dans le classeur Excel ;
- structurer les clients, fournisseurs, produits, ingredients et employes ;
- gerer la fidelite client ;
- gerer les stocks, les seuils mini et les nomenclatures de cocktails ;
- configurer un point de vente de type bar / restaurant ;
- proposer une prise de commande sur table via une page web publique ;
- fournir un ecran barman pour suivre les commandes ;
- generer un planning hebdomadaire a partir des disponibilites.

Le module agit donc a la fois comme :

- un module metier ;
- un module de migration / initialisation ;
- un module de demonstration avec donnees de test ;
- un module d'interface avec composants OWL.

## Ce que j'ai fait

### 1. Creation du module complet

J'ai cree un addon Odoo 17 complet dans `odoo/local-src/refuge_aventuriers` avec :

- un manifest ;
- un hook d'installation ;
- des modeles Python ;
- des vues XML ;
- des regles de securite ;
- des donnees techniques ;
- des composants frontend OWL ;
- des extensions du POS.

### 2. Import automatique du fichier Excel

J'ai implemente un service d'installation dans `models/refuge_setup.py` qui lit directement :

- `Refuge des Aventuriers - Donnees.xlsx`

Cet import ne repose pas sur `openpyxl`. Le fichier Excel est lu en Python standard via `zipfile` et `xml.etree.ElementTree`, ce qui evite d'ajouter une dependance supplementaire dans le conteneur.

Le setup cree automatiquement :

- les categories produits ;
- les categories POS ;
- les fournisseurs ;
- les produits ;
- les clients ;
- les employes ;
- les disponibilites de planning ;
- les tables ;
- les BOM phantom ;
- les stocks initiaux ;
- les regles de reapprovisionnement ;
- la configuration POS ;
- des donnees de demonstration complementaires.

### 3. Corrections de compatibilite Odoo 17

J'ai corrige plusieurs points bloquants pour que le module s'installe correctement sur Odoo 17 :

- remplacement d'un XML ID de categorie de groupe invalide ;
- suppression de l'ancienne syntaxe `attrs` dans les vues ;
- correction d'un `xpath` devenu faux sur la vue liste des contacts ;
- adaptation du `post_init_hook` a la signature effectivement utilisee ;
- correction d'une recherche sur `company_type` car le champ n'est pas stocke ;
- tolerance sur les valeurs Excel non numeriques comme `Sur recette` ;
- ajout de `pos_restaurant` dans les dependances pour eviter une installation dynamique interdite pendant le hook.

### 4. Passage en environnement local de test sur le port 8071

J'ai commence a faire evoluer la configuration pour considerer `http://localhost:8071` comme URL locale de reference.

L'idee est la suivante :

- exposer le conteneur Odoo sur `8071:8069` dans `docker-compose.yml` ;
- forcer `web.base.url` et `report.url` vers `http://localhost:8071` ;
- garantir que les liens publics et QR codes pointent vers le bon port.

### 5. Enrichissement de la base avec des donnees de demonstration

Pour faciliter les tests, j'ai ajoute un principe de reseed de donnees metier supplementaires :

- clients de demonstration ;
- commandes de demonstration sur table ;
- semaines de planning supplementaires ;
- brouillons d'achats / demandes fournisseurs ;
- tables supplementaires ;
- configuration POS annotee pour les tests.

Le but est que la base soit directement exploitable, meme sans tout saisir a la main.

## Structure du module

### Fichiers racine

- `__manifest__.py`
  definit les dependances, les donnees a charger et les assets frontend/backend/POS.

- `__init__.py`
  charge les modeles, les controllers et le hook.

- `hooks.py`
  appelle le service `refuge.setup.service` apres installation.

- `README.md`
  resume rapide du module.

- `PLANNING_ALGORITHM.md`
  documentation dediee a l'algorithme de planning.

### Dossier `models`

- `res_partner.py`
  extension des partenaires avec fidelite, notes Refuge, type client/fournisseur et cron d'expiration des points.

- `product_template.py`
  extension des produits avec categorie Refuge, ingredient critique, seuil mini, cout dynamique et disponibilite sur table.

- `hr_employee.py`
  extension des employes avec type de contrat, volume hebdo, poste Refuge, preferences horaires et disponibilites hebdomadaires.

- `refuge_table.py`
  gestion des tables, du token public, de l'URL publique et du QR code.

- `refuge_service_order.py`
  gestion des commandes de service et de leurs lignes, pour les commandes table et POS.

- `refuge_schedule.py`
  gestion des semaines de planning, shifts, calculs de duree, generation automatique et alertes.

- `pos_session.py`
  chargement de champs supplementaires dans le POS.

- `pos_order.py`
  extension des commandes POS avec fidelite et synchronisation metier apres paiement.

- `refuge_setup.py`
  coeur du seed / import / configuration initiale.

### Dossier `controllers`

- `main.py`
  expose les routes web publiques et JSON pour la commande sur table.

### Dossier `views`

- `menu_views.xml`
  menus backend et actions.

- `res_partner_views.xml`
  onglet Refuge sur les contacts.

- `product_views.xml`
  champs produits supplementaires.

- `hr_employee_views.xml`
  champs employes + disponibilites.

- `refuge_table_views.xml`
  vues des tables.

- `refuge_service_order_views.xml`
  vues des commandes de service.

- `refuge_schedule_views.xml`
  vues du planning.

- `website_templates.xml`
  page web publique pour la commande sur table.

### Dossier `static/src`

- `backend/*`
  dashboards OWL pour barman et planning.

- `frontend/*`
  application publique mobile de prise de commande sur table.

- `pos/*`
  extension de l'interface POS pour la fidelite.

## Ce que fait le module fonctionnellement

## 1. Gestion des partenaires

Le module ajoute un typage Refuge sur `res.partner` :

- `client`
- `supplier`
- `other`

Il ajoute aussi :

- date de premiere visite ;
- date de naissance ;
- points fidelite ;
- date de derniere activite fidelite ;
- montant total depense ;
- notes metier ;
- statut fidelite calcule.

Le statut fidelite est calcule automatiquement selon les paliers :

- moins de 50 points : aucun palier ;
- 50 points : palier 5 % ;
- 100 points : palier 10 % ;
- 200 points : boisson offerte.

Le module gere aussi l'expiration des points apres 6 mois d'inactivite via une methode cron.

## 2. Gestion des produits et des stocks

Le module enrichit `product.template` avec :

- une categorie Refuge ;
- un indicateur ingredient ;
- un seuil minimum ;
- un cout dynamique ;
- un indicateur de disponibilite pour la commande sur table.

Les categories gerees sont :

- biere ;
- vin rouge ;
- vin blanc ;
- cocktail ;
- alcool fort ;
- soft ;
- ingredient.

Le cout dynamique est calcule automatiquement :

- s'il existe une BOM phantom, le cout est somme des composants ;
- sinon, le cout standard du produit est utilise.

## 3. Gestion des fournisseurs et du reapprovisionnement

Le setup cree :

- les fournisseurs ;
- les seller lines sur les produits ;
- les delais d'approvisionnement ;
- les orderpoints sur les produits concernes.

Les cocktails et alcools forts composes ne recoivent pas d'orderpoints directs car ce sont les composants qui pilotent le stock.

## 4. Gestion des employes et disponibilites

Chaque employe recoit :

- son poste ;
- son contrat ;
- son volume horaire hebdomadaire ;
- ses horaires preferes ;
- son email professionnel.

Une table metier `refuge.employee.availability` stocke les disponibilites hebdomadaires par jour avec :

- disponible ;
- sur demande ;
- indisponible.

Des plages preferentielles de debut / fin peuvent aussi etre stockees.

## 5. Gestion des tables

Le module ajoute un modele `refuge.table` avec :

- nom ;
- ordre ;
- nombre de places ;
- note ;
- token public ;
- URL publique ;
- URL du QR code.

L'URL publique est calculee a partir de `web.base.url`, ce qui permet de diffuser directement une URL ou un QR code par table.

## 6. Commandes de service

Le modele `refuge.service.order` centralise les commandes metier issues :

- d'une table ;
- du POS.

Etats possibles :

- `pending`
- `preparing`
- `ready`
- `cancelled`

Chaque commande contient :

- une table eventuelle ;
- un client eventuel ;
- un nom client libre ;
- une note ;
- une date / heure ;
- un total calcule ;
- des lignes de commande.

Cela permet d'avoir un flux unique visible cote exploitation.

## 7. Fidelite dans le POS

Le module etend `pos.order` avec :

- code de recompense ;
- points depenses ;
- points gagnes ;
- solde apres vente ;
- lien vers une commande de service.

Le POS charge aussi les champs fidelite des partenaires.

Le bouton de fidelite dans l'interface POS permet :

- d'appliquer 5 % pour 50 points ;
- d'appliquer 10 % pour 100 points ;
- d'appliquer une boisson offerte plafonnee a 8 EUR pour 200 points ;
- de retirer la recompense active.

Techniquement :

- un produit technique `REFUGE_LOYALTY_REWARD` est cree ;
- la recompense est ajoutee comme ligne negative ;
- les valeurs sont exportees dans le JSON de commande POS ;
- apres paiement, les points sont debites / credites ;
- le solde est recalcule.

## 8. Synchronisation POS -> metier

Une fois une commande POS enregistree :

- les points de fidelite du partenaire sont mis a jour ;
- une `refuge.service.order` est creee si elle n'existe pas ;
- les composants des produits a BOM phantom sont consommes en stock.

La consommation de stock se fait en decomposant la BOM phantom et en decrementant les quants des composants.

## 9. BOM phantom des cocktails

Le setup lit les recettes du classeur et essaie de les transformer en composants stockables.

Exemples de mapping pris en charge :

- tequila ;
- cointreau ;
- rhum blanc ;
- sirop de canne ;
- perrier / eau gazeuse ;
- whisky ;
- feuilles de menthe ;
- gouttes d'angostura ;
- orange ;
- citron vert.

L'idee est que vendre un cocktail fasse baisser les bonnes bouteilles / ingredients.

## 10. Commande sur table via site web

Le module expose :

- `/refuge/menu/<token>` pour la page publique ;
- `/refuge/menu/data/<token>` pour recuperer le menu ;
- `/refuge/order/create` pour creer la commande.

La page publique permet :

- d'afficher les categories et produits ;
- de constituer un panier ;
- de saisir un nom client ;
- d'ajouter une note ;
- d'envoyer la commande.

La commande creee arrive alors dans `refuge.service.order`.

## 11. Ecran barman

Le dashboard OWL barman :

- charge les commandes non annulees ;
- recharge automatiquement toutes les 5 secondes ;
- affiche les lignes de commande ;
- permet de passer les commandes en preparation ou pretes.

Cet ecran sert de poste de suivi en temps reel cote bar.

## 12. Planning

Le module ajoute :

- `refuge.schedule.week`
- `refuge.schedule.shift`

Le planning genere :

- deux shifts par jour ;
- une couverture sur les jours d'ouverture definis ;
- une affectation selon disponibilites, heures contractuelles, repos mini et limite quotidienne.

Regles principales prises en compte :

- maximum d'heures hebdo par employe ;
- maximum de 10 h par jour ;
- 11 h de repos entre deux prises ;
- prise en compte des disponibilites ;
- prise en compte des preferences horaires ;
- bonus leger pour les barmans.

Le systeme sait aussi signaler explicitement qu'une couverture totale est impossible.

Dans ce cas precis, il remonte un message car :

- 6 jours d'ouverture ;
- 15 h d'ouverture par jour ;
- soit 90 h a couvrir ;
- pour seulement 80 h contractuelles disponibles.

## Ce que fait le hook d'installation

Le `post_init_hook` appelle `env["refuge.setup.service"].run_full_setup()`.

Cela declenche :

- la lecture du classeur ;
- la creation des references ;
- la creation / mise a jour des donnees ;
- la configuration POS ;
- la generation de planning ;
- l'injection de donnees de demonstration.

L'avantage est qu'une installation du module peuple directement la base.

## Donnees de demonstration ajoutees

Le module ne se limite pas aux donnees du fichier Excel.

Il peut aussi injecter des donnees de test complementaires :

- clients de demo avec niveaux de fidelite differents ;
- commandes table dans plusieurs etats ;
- semaines de planning supplementaires ;
- demandes d'achat fournisseurs ;
- tables supplementaires ;
- URLs locales pointees vers `localhost:8071`.

Le but est de permettre une recette rapide sans tout saisir manuellement.

## Changements techniques importants realises

Voici les corrections marquantes apportees pendant le developpement :

- correction des vues XML pour Odoo 17 ;
- correction des droits et groupes ;
- correction du hook d'initialisation ;
- robustification du parseur Excel ;
- ajout explicite de `pos_restaurant` dans le manifest ;
- adaptation du POS pour la fidelite ;
- ajout des routes publiques ;
- ajout des dashboards OWL ;
- centralisation des commandes de service ;
- documentation du planning.

## Limites actuelles

Le module est fonctionnel, mais il faut garder en tete quelques limites :

- le parsing des recettes repose sur des heuristiques ;
- certaines formulations libres du fichier Excel peuvent demander un ajustement ;
- la partie POS et commandes de table gagnerait encore a etre testee scenario par scenario dans l'interface ;
- la couverture complete du planning est impossible avec les horaires contractuels fournis ;

## Comment le tester

Le plus simple est :

1. lancer Odoo ;
2. verifier que `Refuge des Aventuriers` est installe ;
3. controler les contacts, produits, employes, tables et commandes ;
4. ouvrir le POS ;
5. tester la fidelite ;
6. ouvrir une URL de table publique ;
7. passer une commande ;
8. verifier l'ecran barman ;
9. generer et valider un planning.

## Fichiers les plus importants

Si tu dois presenter ou maintenir le module, les fichiers les plus importants a lire en priorite sont :

- `models/refuge_setup.py`
- `models/pos_order.py`
- `models/refuge_schedule.py`
- `controllers/main.py`
- `static/src/pos/refuge_pos.js`
- `static/src/backend/refuge_dashboards.js`
- `static/src/frontend/refuge_table_app.js`

## Resume court

En une phrase :

Ce module transforme Odoo 17 en solution complete de gestion pour le Refuge des Aventuriers, en couvrant import de donnees, fidelite, POS, stock, commande sur table, espace barman et planning, avec une installation automatisee et des donnees prêtes pour les tests.

# Reproduire l'environnement (collegue)

Ce guide permet a un collegue de recuperer exactement le meme projet et de lancer l'instance.

## 1) Prerequis

- Docker Desktop installe et demarre.
- Git installe.

## 2) Cloner le repo

```bash
git clone https://github.com/FELTRINCyril/CYNIA.git
cd CYNIA
```

## 3) Choisir la branche

- Branche principale:

```bash
git checkout main
```

- Branche de test:

```bash
git checkout test
```

## 4) Lancer l'instance

```bash
docker compose up -d db odoo
```

Acces: [http://localhost:8071](http://localhost:8071)

## 5) Verifier les conteneurs

```bash
docker ps
```

## 6) Mettre a jour le module custom si besoin

```bash
docker exec odoo17-iut-odoo-run-8855eb62a6b2 odoo -d odoodb3 -u refuge_aventuriers --stop-after-init --http-port=8079
```

## 7) Arreter l'environnement

```bash
docker compose down
```


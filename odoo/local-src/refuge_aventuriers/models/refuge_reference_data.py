# Donnees de reference du Refuge (employes, disponibilites) — source SAE / cahier des charges.

REFUGE_REFERENCE_EMPLOYEES = [
    {
        "first_name": "Corentin",
        "last_name": "Leblanc",
        "legacy_names": ["Pierre Leblanc"],
        "job": "Barman",
        "hire_date": "2021-06-03",
        "email": "corentin.leblanc@refuge-aventuriers.fr",
        "contract": "CDI Temps Partiel",
        "weekly_hours": 24.0,
        "preferred_start": 10.0,
        "preferred_end": 18.0,
        "preferred_ends_next_day": False,
        "phone": "0600000001",
    },
    {
        "first_name": "Marlène",
        "last_name": "Dupont",
        "legacy_names": [],
        "job": "Barmaid",
        "hire_date": "2021-09-15",
        "email": "marlene.dupont@refuge-aventuriers.fr",
        "contract": "CDI Temps Partiel",
        "weekly_hours": 24.0,
        "preferred_start": 18.0,
        "preferred_end": 1.0,
        "preferred_ends_next_day": True,
        "phone": "0600000002",
    },
    {
        "first_name": "Anthony",
        "last_name": "Faure",
        "legacy_names": [],
        "job": "Barman",
        "hire_date": "2022-03-01",
        "email": "anthony.faure@refuge-aventuriers.fr",
        "contract": "CDI Temps Partiel",
        "weekly_hours": 24.0,
        "preferred_start": 10.0,
        "preferred_end": 1.0,
        "preferred_ends_next_day": True,
        "phone": "0600000003",
    },
    {
        "first_name": "Julie",
        "last_name": "Perrin",
        "legacy_names": [],
        "job": "Barmaid",
        "hire_date": "2022-11-14",
        "email": "julie.perrin@refuge-aventuriers.fr",
        "contract": "CDI Temps Partiel",
        "weekly_hours": 24.0,
        "preferred_start": 16.0,
        "preferred_end": 1.0,
        "preferred_ends_next_day": True,
        "phone": "0600000004",
    },
]

REFUGE_REFERENCE_AVAILABILITY_ROWS = [
    {
        "name": "Corentin Leblanc",
        "preference": "10h–18h",
        "days": {"0": "X", "1": "O", "2": "O", "3": "O", "4": "O", "5": "O", "6": "O"},
    },
    {
        "name": "Marlène Dupont",
        "preference": "18h–01h",
        "days": {"0": "X", "1": "X", "2": "O", "3": "O", "4": "O", "5": "O", "6": "O"},
    },
    {
        "name": "Anthony Faure",
        "preference": "Flexible",
        "days": {"0": "X", "1": "O", "2": "O", "3": "O", "4": "O", "5": "O", "6": "O"},
    },
    {
        "name": "Julie Perrin",
        "preference": "Après 16h",
        "days": {"0": "X", "1": "X", "2": "O", "3": "O", "4": "O", "5": "O", "6": "O"},
    },
]

AVAILABILITY_SYMBOL_MAP = {"O": "available", "~": "on_request", "X": "unavailable"}

# 12 shifts : 6 jours ouverts, 1 employe par creneau (jour 10h-17h30 + soir 17h30-01h).
# Planning manuel de reference (SAE) : 3 x 7,5 h = 22,5 h / employe / semaine.
REFUGE_OPTIMAL_WEEK_SHIFTS = [
    {"weekday": "1", "start": 10.0, "end": 17.5, "employee": "Corentin Leblanc"},
    {"weekday": "1", "start": 17.5, "end": 25.0, "employee": "Anthony Faure"},
    {"weekday": "2", "start": 10.0, "end": 17.5, "employee": "Corentin Leblanc"},
    {"weekday": "2", "start": 17.5, "end": 25.0, "employee": "Julie Perrin"},
    {"weekday": "3", "start": 10.0, "end": 17.5, "employee": "Anthony Faure"},
    {"weekday": "3", "start": 17.5, "end": 25.0, "employee": "Marlène Dupont"},
    {"weekday": "4", "start": 10.0, "end": 17.5, "employee": "Julie Perrin"},
    {"weekday": "4", "start": 17.5, "end": 25.0, "employee": "Marlène Dupont"},
    {"weekday": "5", "start": 10.0, "end": 17.5, "employee": "Corentin Leblanc"},
    {"weekday": "5", "start": 17.5, "end": 25.0, "employee": "Marlène Dupont"},
    {"weekday": "6", "start": 10.0, "end": 17.5, "employee": "Anthony Faure"},
    {"weekday": "6", "start": 17.5, "end": 25.0, "employee": "Julie Perrin"},
]

REFUGE_DEFAULT_TEMPLATE_SHIFTS = REFUGE_OPTIMAL_WEEK_SHIFTS


def refuge_reference_employee_names():
    """Noms HR des 4 employes du Refuge (y compris alias legacy)."""
    names = set()
    for spec in REFUGE_REFERENCE_EMPLOYEES:
        names.add(f"{spec['first_name']} {spec['last_name']}")
        for legacy in spec.get("legacy_names", []):
            names.add(legacy)
    return names

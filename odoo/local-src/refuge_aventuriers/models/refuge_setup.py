import logging
import os
import re
from datetime import datetime, timedelta
from fractions import Fraction
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET

from odoo import Command, _, fields, models

from .refuge_reference_data import (
    AVAILABILITY_SYMBOL_MAP,
    REFUGE_REFERENCE_AVAILABILITY_ROWS,
    REFUGE_REFERENCE_EMPLOYEES,
)

_logger = logging.getLogger(__name__)

# Jus extractible d'un citron vert (stock ingredient en « piece ») — conversion recettes « X cl Citron vert ».
REFUGE_CITRON_VERT_CL_PER_PIECE = 20.0


class RefugeSetupService(models.AbstractModel):
    _name = "refuge.setup.service"
    _description = "Service de configuration Refuge"
    _demo_base_url = "http://localhost:8071"

    def run_full_setup(self):
        workbook = self._load_workbook_data()
        self._ensure_company_profile()
        self._ensure_company_accounting()
        self._ensure_runtime_urls()
        refs = self._ensure_reference_data()
        suppliers = self._ensure_suppliers(workbook["Fournisseurs"])
        products = self._ensure_products(workbook["Produits"], refs, suppliers)
        reward_product = self._ensure_reward_product(refs)
        self._ensure_clients(workbook["Clients"])
        self._ensure_employees(workbook["Employés"])
        self.sync_reference_team_data()
        employees = self._get_team_employees_dict()
        self._ensure_employee_availability(workbook["Disponibilités Planning"], employees)
        self._ensure_tables()
        self._ensure_boms(workbook["Produits"], products)
        self._ensure_stock_levels(workbook["Produits"], products, refs["stock_location"])
        self._ensure_orderpoints(workbook["Produits"], products, refs["warehouse"])
        pos_config = self._ensure_pos_config(refs, reward_product)
        self.env.company.sudo()._ensure_refuge_loyalty_program()
        self._ensure_admin_refuge_access()
        self.env.company.sudo().generate_schedule_template_from_preferences()
        self._ensure_demo_schedule()
        self._ensure_demo_dataset(products, suppliers, pos_config)

    def sync_opening_slot_weekdays_if_needed(self):
        """Corrige l'ancien decalage des jours (1=lundi) vers le format Odoo (0=lundi)."""
        slots = self.env["refuge.company.opening.slot"].sudo().search([])
        if not slots or slots.filtered(lambda slot: slot.weekday == "0"):
            return
        for slot in slots:
            weekday = int(slot.weekday)
            if 1 <= weekday <= 6:
                slot.weekday = str(weekday - 1)

    def _ensure_runtime_urls(self):
        base_url = os.environ.get("REFUGE_PUBLIC_BASE_URL", "").strip() or self._demo_base_url
        base_url = self.env["refuge.table"]._normalize_public_base_url(base_url)
        params = self.env["ir.config_parameter"].sudo()
        params.set_param("web.base.url", base_url)
        params.set_param("report.url", base_url)
        params.set_param("refuge_aventuriers.public_base_url", base_url)
        params.set_param("web.base.url.freeze", True)

    def _ensure_company_profile(self):
        company = self.env.company.sudo()
        company.write({"name": "Le Refuge des Aventuriers"})
        company.refuge_opening_day_ids.unlink()
        opening_days = [
            ("0", True, False, 10.0, 17.5, False, 17.5, 1.0, True),
            ("1", False, True, 10.0, 17.5, True, 17.5, 1.0, True),
            ("2", False, True, 10.0, 17.5, True, 17.5, 1.0, True),
            ("3", False, True, 10.0, 17.5, True, 17.5, 1.0, True),
            ("4", False, True, 10.0, 17.5, True, 17.5, 1.0, True),
            ("5", False, True, 10.0, 17.5, True, 17.5, 1.0, True),
            ("6", False, True, 10.0, 17.5, True, 17.5, 1.0, True),
        ]
        Day = self.env["refuge.company.opening.day"].sudo().with_context(refuge_skip_opening_sync=True)
        for weekday, is_closed, day_on, d_start, d_end, eve_on, e_start, e_end, e_next in opening_days:
            Day.create(
                {
                    "company_id": company.id,
                    "weekday": weekday,
                    "is_closed": is_closed,
                    "day_enabled": day_on,
                    "day_start_hour": d_start,
                    "day_end_hour": d_end,
                    "evening_enabled": eve_on,
                    "evening_start_hour": e_start,
                    "evening_end_hour": e_end,
                    "evening_ends_next_day": e_next,
                }
            )
        company._sync_opening_slots_from_days()

    def _ensure_company_accounting(self):
        """Installe un plan comptable si absent (requis pour journaux POS / paiements)."""
        company = self.env.company.sudo()
        if company.chart_template:
            return
        template = self.env.ref("l10n_fr.account_chart_template", raise_if_not_found=False)
        if not template:
            template = self.env.ref("l10n_generic_coa.configurable_chart_template", raise_if_not_found=False)
        if template:
            template.try_loading(company=company, install_demo=False)

    def run_sae_compliance_refresh(self):
        """Reapplique import Excel, POS, paiements et equipe (sans demo supplementaire)."""
        workbook = self._load_workbook_data()
        self._ensure_company_profile()
        self._ensure_company_accounting()
        self._ensure_runtime_urls()
        refs = self._ensure_reference_data()
        suppliers = self._ensure_suppliers(workbook["Fournisseurs"])
        products = self._ensure_products(workbook["Produits"], refs, suppliers)
        self._ensure_reward_product(refs)
        self._ensure_clients(workbook["Clients"])
        self._ensure_employees(workbook["Employés"])
        self.sync_reference_team_data()
        employees = self._get_team_employees_dict()
        self._ensure_employee_availability(workbook["Disponibilités Planning"], employees)
        self._ensure_tables()
        self._ensure_boms(workbook["Produits"], products)
        self._ensure_stock_levels(workbook["Produits"], products, refs["stock_location"])
        self._ensure_orderpoints(workbook["Produits"], products, refs["warehouse"])
        pos_config = self._ensure_pos_config(refs, self._ensure_reward_product(refs))
        self._ensure_admin_refuge_access()
        self.env.company.sudo().generate_schedule_template_from_preferences()
        return pos_config

    def _workbook_client_emails(self, workbook):
        """Emails clients attendus (feuille Clients), en minuscule."""
        rows = workbook["Clients"]
        header = rows[0]
        emails = set()
        for row in rows[1:]:
            values = dict(zip(header, row))
            if not self._is_data_row(values, ["Nom", "Prénom", "Email"]):
                continue
            em = (values.get("Email") or "").strip().lower()
            if em:
                emails.add(em)
        return emails

    def purge_refuge_demonstration_data(self):
        """Supprime les donnees de demonstration [DEMO] (clients, commandes POS brouillon, RFQ)."""
        Partner = self.env["res.partner"].sudo()
        demo_clients = Partner.search(
            [
                ("refuge_partner_type", "=", "client"),
                "|",
                ("comment", "ilike", "[DEMO]"),
                ("name", "ilike", "[DEMO]"),
            ]
        )
        demo_clients.filtered(lambda p: not p.user_ids).unlink()

        Pos = self.env["pos.order"].sudo()
        demo_pos = Pos.search([("note", "ilike", "[DEMO]")])
        for order in demo_pos:
            if order.state in ("draft", "cancel"):
                order.unlink()

        Purchase = self.env["purchase.order"].sudo()
        demo_po = Purchase.search([("notes", "ilike", "[DEMO]")])
        for po in demo_po:
            if po.state == "draft":
                po.unlink()
            elif po.state == "cancel":
                po.unlink()
            else:
                po.button_cancel()

        configs = self.env["pos.config"].sudo().search([("name", "ilike", "Refuge")])
        for cfg in configs:
            header = (cfg.receipt_header or "").lower()
            footer = (cfg.receipt_footer or "").lower()
            if "localhost" in header or "localhost" in footer:
                cfg.write({"receipt_header": False, "receipt_footer": False})

    def remove_refuge_clients_not_in_workbook(self, workbook):
        """Retire les partenaires clientele Refuge dont l'email n'est pas dans l'Excel (perimetre SAE)."""
        allowed = self._workbook_client_emails(workbook)
        Partner = self.env["res.partner"].sudo()
        candidates = Partner.search(
            [
                ("refuge_partner_type", "=", "client"),
                ("user_ids", "=", False),
            ]
        )
        Pos = self.env["pos.order"].sudo()
        to_remove = self.env["res.partner"]
        for partner in candidates:
            email = (partner.email or "").strip().lower()
            if email in allowed:
                continue
            if Pos.search_count([("partner_id", "=", partner.id)]):
                continue
            to_remove |= partner
        to_remove.unlink()

    def run_sae_data_master_reset(self):
        """Remet les donnees alignees sur le fichier Excel + SAE : purge demo, clients hors jeu, reimport."""
        module_xlsx = Path(__file__).resolve().parent.parent / "data" / "Refuge des Aventuriers - Donnees.xlsx"
        fallback_xlsx = Path(__file__).resolve().parents[2] / "Refuge des Aventuriers - Donnees.xlsx"
        if not module_xlsx.exists() and not fallback_xlsx.exists():
            raise ValueError(
                "Fichier Excel introuvable (refuge_aventuriers/data/ ou odoo/local-src/). "
                "Restaurez « Refuge des Aventuriers - Donnees.xlsx » avant le reset."
            )
        workbook = self._load_workbook_data()
        self.purge_refuge_demonstration_data()
        self.remove_refuge_clients_not_in_workbook(workbook)
        return self.run_sae_compliance_refresh()

    def _load_workbook_data(self):
        module_data = Path(__file__).resolve().parent.parent / "data" / "Refuge des Aventuriers - Donnees.xlsx"
        workbook_path = module_data if module_data.exists() else Path(__file__).resolve().parents[2] / "Refuge des Aventuriers - Donnees.xlsx"
        if not workbook_path.exists():
            # Keep setup operational when the source file is missing from the repository clone.
            # Existing data can still be managed, and integrators can later restore the workbook.
            return {
                "Produits": [[
                    "Nom",
                    "Catégorie",
                    "Prix de vente (€)",
                    "Coût (€)",
                    "Unité de vente",
                    "Fournisseur",
                    "Notes",
                    "Stock minimum",
                    "Stock actuel",
                    "Recette / Composition",
                ]],
                "Clients": [[
                    "Prénom",
                    "Nom",
                    "Email",
                    "Téléphone",
                    "Date 1ère visite",
                    "Date de naissance",
                    "Points fidélité",
                    "Montant total dépensé (€)",
                    "Notes",
                ]],
                "Fournisseurs": [[
                    "Nom fournisseur",
                    "Email",
                    "Téléphone",
                    "Adresse",
                    "Ville",
                    "Pays",
                    "Conditions de paiement",
                    "Délai livraison (jours)",
                ]],
                "Disponibilités Planning": self._fallback_availability_sheet(),
                "Employés": self._fallback_employee_sheet(),
            }
        namespace = {
            "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
            "rels": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
        }
        data = {}
        with ZipFile(workbook_path) as archive:
            shared_strings = []
            if "xl/sharedStrings.xml" in archive.namelist():
                shared_root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
                for shared_item in shared_root.findall("main:si", namespace):
                    text = "".join(node.text or "" for node in shared_item.iterfind(".//main:t", namespace))
                    shared_strings.append(text)
            workbook_root = ET.fromstring(archive.read("xl/workbook.xml"))
            rels_root = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
            rel_map = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels_root}
            for sheet in workbook_root.find("main:sheets", namespace):
                sheet_name = sheet.attrib["name"]
                rel_id = sheet.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"]
                sheet_target = "xl/" + rel_map[rel_id]
                sheet_root = ET.fromstring(archive.read(sheet_target))
                rows = []
                for row in sheet_root.iterfind(".//main:sheetData/main:row", namespace):
                    values = []
                    for cell in row.findall("main:c", namespace):
                        value_node = cell.find("main:v", namespace)
                        cell_type = cell.attrib.get("t")
                        if cell_type == "inlineStr":
                            inline = cell.find("main:is", namespace)
                            values.append(
                                "".join(node.text or "" for node in inline.iterfind(".//main:t", namespace))
                                if inline is not None
                                else ""
                            )
                        elif value_node is None:
                            values.append("")
                        else:
                            raw = value_node.text or ""
                            values.append(shared_strings[int(raw)] if cell_type == "s" else raw)
                    if any(values):
                        rows.append(values)
                data[sheet_name] = rows
        return data

    def _ensure_reference_data(self):
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", self.env.company.id)], limit=1)
        unit = self.env.ref("uom.product_uom_unit")
        technique_pos_category = self._get_or_create_pos_category("Technique")
        refs = {
            "warehouse": warehouse,
            "stock_location": warehouse.lot_stock_id,
            "unit": unit,
            "sale_uoms": {
                "Pièce": self._get_or_create_unit_uom("Piece"),
                "Bouteille": self._get_or_create_unit_uom("Bouteille"),
                "Canette": self._get_or_create_unit_uom("Canette"),
                "Verre": self._get_or_create_unit_uom("Verre"),
                "Brick": self._get_or_create_unit_uom("Brick"),
                "Botte": self._get_or_create_unit_uom("Botte"),
            },
            "product_categories": {
                "biere": self._get_or_create_product_category("Biere", "Boissons"),
                "vin_rouge": self._get_or_create_product_category("Vin rouge", "Boissons"),
                "vin_blanc": self._get_or_create_product_category("Vin blanc", "Boissons"),
                "cocktail": self._get_or_create_product_category("Cocktail", "Boissons"),
                "alcool_fort": self._get_or_create_product_category("Alcool fort", "Boissons"),
                "soft": self._get_or_create_product_category("Soft", "Boissons"),
                "ingredient": self._get_or_create_product_category("Ingredient", "Stock bar"),
            },
            "pos_categories": {
                "biere": self._get_or_create_pos_category("Biere"),
                "vin_rouge": self._get_or_create_pos_category("Vin rouge"),
                "vin_blanc": self._get_or_create_pos_category("Vin blanc"),
                "cocktail": self._get_or_create_pos_category("Cocktail"),
                "alcool_fort": self._get_or_create_pos_category("Alcool fort"),
                "soft": self._get_or_create_pos_category("Soft"),
                "ingredient": self._get_or_create_pos_category("Ingredient"),
                "technique": technique_pos_category,
            },
        }
        return refs

    def _get_or_create_product_category(self, name, parent_name=False):
        product_category = self.env["product.category"].sudo()
        parent = False
        if parent_name:
            parent = product_category.search([("name", "=", parent_name)], limit=1)
            if not parent:
                parent = product_category.create({"name": parent_name})
        category = product_category.search([("name", "=", name), ("parent_id", "=", parent.id if parent else False)], limit=1)
        return category or product_category.create({"name": name, "parent_id": parent.id if parent else False})

    def _get_or_create_pos_category(self, name):
        pos_category = self.env["pos.category"].sudo().search([("name", "=", name)], limit=1)
        return pos_category or self.env["pos.category"].sudo().create({"name": name})

    def _get_or_create_unit_uom(self, name):
        uom = self.env["uom.uom"].sudo()
        category = self.env.ref("uom.product_uom_categ_unit")
        record = uom.search([("name", "=", name), ("category_id", "=", category.id)], limit=1)
        if record:
            return record
        return uom.create(
            {
                "name": name,
                "category_id": category.id,
                "uom_type": "bigger",
                "factor_inv": 1.0,
                "rounding": 0.01,
            }
        )

    def _is_data_row(self, values, required_keys):
        return all(values.get(key) not in (None, "", "/") for key in required_keys)

    def _get_team_employees_dict(self):
        employees = {}
        for employee in self.env["hr.employee"].sudo().search([]):
            employees[employee.name] = employee
        return employees

    def _resolve_planning_employee(self, label, employees):
        employee = employees.get(label)
        if employee:
            return employee
        for spec in REFUGE_REFERENCE_EMPLOYEES:
            full_name = f"{spec['first_name']} {spec['last_name']}"
            if label == full_name or label in spec.get("legacy_names", []):
                return employees.get(full_name) or self.env["hr.employee"].sudo().search(
                    [("name", "=", full_name)], limit=1
                )
        return self.env["hr.employee"].sudo().search([("name", "=", label)], limit=1)

    def _ensure_suppliers(self, rows):
        suppliers = {}
        header = rows[0]
        for row in rows[1:]:
            values = dict(zip(header, row))
            if not self._is_data_row(values, ["Nom fournisseur"]):
                continue
            partner = self.env["res.partner"].sudo().search(
                [("name", "=", values["Nom fournisseur"]), ("is_company", "=", True)],
                limit=1,
            )
            country = self.env["res.country"].search([("name", "ilike", values["Pays"])], limit=1)
            partner_values = {
                "name": values["Nom fournisseur"],
                "company_type": "company",
                "supplier_rank": 1,
                "email": values["Email"],
                "phone": values["Téléphone"],
                "street": values["Adresse"],
                "city": values["Ville"],
                "country_id": country.id,
                "comment": f"Conditions de paiement: {values['Conditions de paiement']}",
                "refuge_partner_type": "supplier",
            }
            if partner:
                partner.write(partner_values)
            else:
                partner = self.env["res.partner"].sudo().create(partner_values)
            suppliers[partner.name] = {
                "partner": partner,
                "delay": self._to_float(values["Délai livraison (jours)"]) or 0.0,
            }
        return suppliers

    def _ensure_products(self, rows, refs, suppliers):
        products = {}
        header = rows[0]
        for row in rows[1:]:
            values = dict(zip(header, row))
            if not self._is_data_row(values, ["Nom", "Catégorie"]):
                continue
            category_code = self._category_code(values["Catégorie"])
            sale_price = self._to_float(values["Prix de vente (€)"]) or 0.0
            cost = self._to_float(values["Coût (€)"]) or 0.0
            saleable = category_code != "ingredient"
            sale_uom = refs["sale_uoms"].get(values.get("Unité de vente")) or refs["unit"]
            template = self.env["product.template"].sudo().search([("name", "=", values["Nom"])], limit=1)
            template_values = {
                "name": values["Nom"],
                "detailed_type": "product",
                "type": "product",
                "sale_ok": saleable,
                "purchase_ok": True,
                "available_in_pos": saleable,
                "list_price": sale_price,
                "standard_price": cost,
                "uom_id": sale_uom.id,
                "uom_po_id": sale_uom.id,
                "categ_id": refs["product_categories"][category_code].id,
                "pos_categ_ids": [Command.set([refs["pos_categories"][category_code].id])],
                "description_sale": values["Notes"] or False,
                "refuge_menu_category": category_code,
                "refuge_is_ingredient": category_code == "ingredient",
                "refuge_stock_minimum": self._to_float(values["Stock minimum"]) or 0.0,
                "refuge_available_on_table": saleable,
                "default_code": self._slugify(values["Nom"]),
            }
            if template:
                template.write(template_values)
            else:
                template = self.env["product.template"].sudo().create(template_values)
            if values["Fournisseur"] and values["Fournisseur"] != "/":
                seller = template.seller_ids.filtered(lambda seller: seller.partner_id == suppliers[values["Fournisseur"]]["partner"])[:1]
                seller_values = {
                    "partner_id": suppliers[values["Fournisseur"]]["partner"].id,
                    "price": cost,
                    "delay": suppliers[values["Fournisseur"]]["delay"],
                }
                if seller:
                    seller.write(seller_values)
                else:
                    template.write({"seller_ids": [Command.create(seller_values)]})
            products[template.name] = template.product_variant_id
        return products

    def _ensure_reward_product(self, refs):
        template = self.env["product.template"].sudo().search([("default_code", "=", "REFUGE_LOYALTY_REWARD")], limit=1)
        values = {
            "name": "Avantage fidelite",
            "default_code": "REFUGE_LOYALTY_REWARD",
            "detailed_type": "product",
            "type": "product",
            "sale_ok": True,
            "purchase_ok": False,
            "available_in_pos": True,
            "list_price": 0.0,
            "standard_price": 0.0,
            "uom_id": refs["unit"].id,
            "uom_po_id": refs["unit"].id,
            "categ_id": refs["product_categories"]["cocktail"].id,
            "pos_categ_ids": [Command.set([refs["pos_categories"]["technique"].id])],
            "refuge_menu_category": "cocktail",
            "refuge_available_on_table": False,
        }
        if template:
            template.write(values)
        else:
            template = self.env["product.template"].sudo().create(values)
        return template.product_variant_id

    def reset_refuge_clients_from_excel(self):
        """Reinitialise les clients Refuge depuis l'Excel (supprime les demos, reapplique les 15 lignes)."""
        Partner = self.env["res.partner"].sudo()
        demos = Partner.search(
            [
                ("refuge_partner_type", "=", "client"),
                "|",
                ("comment", "ilike", "[DEMO]"),
                ("name", "ilike", "[DEMO]"),
            ]
        )
        demos.filtered(lambda partner: not partner.user_ids).unlink()
        workbook = self._load_workbook_data()
        self._ensure_clients(workbook["Clients"])

    def _ensure_clients(self, rows):
        header = rows[0]
        for row in rows[1:]:
            values = dict(zip(header, row))
            if not self._is_data_row(values, ["Nom", "Prénom", "Email"]):
                continue
            partner = self.env["res.partner"].sudo().search([("email", "=", values["Email"])], limit=1)
            first_visit = self._to_date(values["Date 1ère visite"])
            loyalty_points = int(self._to_float(values.get("Points fidélité")) or 0)
            # Ne pas utiliser la 1ère visite comme « dernière activité fidélité » : avec l’expiration
            # à 6 mois, tout import avec dates 2023/2024 remettait les points à 0 au premier affichage.
            loyalty_last = (
                fields.Date.today()
                if loyalty_points
                else (first_visit or False)
            )
            partner_values = {
                "name": f"{values['Prénom']} {values['Nom']}",
                "email": values["Email"],
                "phone": False if values["Téléphone"] in {"", "/"} else values["Téléphone"],
                "customer_rank": 1,
                "company_type": "person",
                "refuge_partner_type": "client",
                "refuge_first_visit_date": first_visit,
                "refuge_birthdate": self._to_date(values["Date de naissance"]),
                "refuge_loyalty_points": loyalty_points,
                "refuge_total_spent": self._to_float(values["Montant total dépensé (€)"]) or 0.0,
                "refuge_loyalty_last_activity": loyalty_last,
                "comment": values["Notes"] or False,
            }
            if partner:
                partner.write(partner_values)
            else:
                partner = self.env["res.partner"].sudo().create(partner_values)
            if partner:
                partner._refuge_ensure_loyalty_card()

    def _fallback_employee_sheet(self):
        header = [
            "Prénom",
            "Nom",
            "Poste",
            "Téléphone",
            "Email professionnel",
            "Date d'embauche",
            "Type de contrat",
            "Heures / semaine",
            "Heures préférées",
        ]
        rows = [header]
        for employee in REFUGE_REFERENCE_EMPLOYEES:
            end_label = f"{int(employee['preferred_end']):02d}h"
            if employee.get("preferred_ends_next_day"):
                end_label = f"{end_label}–01h"
            elif employee["preferred_end"] != int(employee["preferred_end"]):
                end_label = f"{employee['preferred_end']}h"
            pref_label = f"{int(employee['preferred_start']):02d}h–{end_label}"
            rows.append(
                [
                    employee["first_name"],
                    employee["last_name"],
                    employee["job"],
                    employee["phone"],
                    employee["email"],
                    employee["hire_date"],
                    employee["contract"],
                    employee["weekly_hours"],
                    pref_label,
                ]
            )
        return rows

    def _fallback_availability_sheet(self):
        header = [
            "Employé",
            "Lundi",
            "Mardi",
            "Mercredi",
            "Jeudi",
            "Vendredi",
            "Samedi",
            "Dimanche",
            "Préférence horaire",
        ]
        symbol_by_label = {"O": "O", "X": "X", "~": "~"}
        rows = [[], [], header]
        for row in REFUGE_REFERENCE_AVAILABILITY_ROWS:
            values = [row["name"]]
            for weekday in range(7):
                symbol = row["days"].get(str(weekday), "X")
                values.append(symbol_by_label.get(symbol, symbol))
            values.append(row["preference"])
            rows.append(values)
        return rows

    def sync_reference_team_data(self):
        """Aligne employes et disponibilites sur les donnees de reference du projet."""
        Employee = self.env["hr.employee"].sudo()
        employees = {}
        for spec in REFUGE_REFERENCE_EMPLOYEES:
            full_name = f"{spec['first_name']} {spec['last_name']}"
            employee = Employee.search([("name", "=", full_name)], limit=1)
            if not employee:
                for legacy_name in spec.get("legacy_names", []):
                    employee = Employee.search([("name", "=", legacy_name)], limit=1)
                    if employee:
                        break
            job = self._get_or_create_job(spec["job"])
            values = {
                "name": full_name,
                "job_id": job.id,
                "mobile_phone": spec["phone"],
                "work_email": spec["email"],
                "refuge_hire_date": fields.Date.to_date(spec["hire_date"]),
                "refuge_contract_type": spec["contract"],
                "refuge_weekly_hours": spec["weekly_hours"],
                "refuge_preferred_start": spec["preferred_start"],
                "refuge_preferred_end": spec["preferred_end"],
                "refuge_preferred_ends_next_day": spec["preferred_ends_next_day"],
                "refuge_email": spec["email"],
            }
            if employee:
                employee.write(values)
            else:
                employee = Employee.create(values)
            self._ensure_employee_user(
                employee,
                {
                    "Prénom": spec["first_name"],
                    "Nom": spec["last_name"],
                    "Email professionnel": spec["email"],
                    "Téléphone": spec["phone"],
                },
            )
            employees[full_name] = employee

        Availability = self.env["refuge.employee.availability"].sudo()
        for row in REFUGE_REFERENCE_AVAILABILITY_ROWS:
            employee = employees.get(row["name"])
            if not employee:
                continue
            spec = next((item for item in REFUGE_REFERENCE_EMPLOYEES if f"{item['first_name']} {item['last_name']}" == row["name"]), None)
            preferred_start = spec["preferred_start"] if spec else 10.0
            preferred_end_clock = spec["preferred_end"] if spec else 18.0
            preferred_ends_next_day = spec["preferred_ends_next_day"] if spec else False
            preferred_end = self._clock_to_slot_hour(preferred_end_clock, preferred_ends_next_day)
            for weekday, symbol in row["days"].items():
                availability = AVAILABILITY_SYMBOL_MAP.get(symbol, "unavailable")
                record = Availability.search(
                    [("employee_id", "=", employee.id), ("weekday", "=", weekday)],
                    limit=1,
                )
                values = {
                    "employee_id": employee.id,
                    "weekday": weekday,
                    "availability": availability,
                    "preferred_start": preferred_start,
                    "preferred_end": preferred_end,
                    "preferred_ends_next_day": preferred_ends_next_day,
                    "note": row["preference"],
                }
                if record:
                    record.write(values)
                else:
                    Availability.create(values)
        return employees

    def _ensure_admin_refuge_access(self):
        manager_group = self.env.ref("refuge_aventuriers.group_refuge_manager", raise_if_not_found=False)
        if not manager_group:
            return
        admin_users = self.env["res.users"].sudo().search(
            [("groups_id", "in", [self.env.ref("base.group_system").id])]
        )
        for user in admin_users:
            if manager_group not in user.groups_id:
                user.write({"groups_id": [Command.link(manager_group.id)]})

    def _ensure_employees(self, rows):
        employees = {}
        header = rows[0]
        for row in rows[1:5]:
            values = dict(zip(header, row))
            employee = self.env["hr.employee"].sudo().search(
                [("name", "=", f"{values['Prénom']} {values['Nom']}")],
                limit=1,
            )
            pref_label = values.get("Heures préférées") or ""
            pref_start, pref_end_clock = self._parse_preferred_window(pref_label)
            pref_ends_next_day = "01h" in pref_label.lower() or "flexible" in pref_label.lower()
            if "après 16" in pref_label.lower() or "apres 16" in pref_label.lower():
                pref_ends_next_day = True
            employee_values = {
                "name": f"{values['Prénom']} {values['Nom']}",
                "job_id": self._get_or_create_job(values["Poste"]).id,
                "mobile_phone": values["Téléphone"],
                "work_email": values["Email professionnel"],
                "refuge_hire_date": self._to_date(values.get("Date d'embauche")) or False,
                "refuge_contract_type": values["Type de contrat"],
                "refuge_weekly_hours": self._to_float(values["Heures / semaine"]) or 24.0,
                "refuge_preferred_start": pref_start,
                "refuge_preferred_end": pref_end_clock,
                "refuge_preferred_ends_next_day": pref_ends_next_day,
                "refuge_email": values["Email professionnel"],
            }
            if employee:
                employee.write(employee_values)
            else:
                employee = self.env["hr.employee"].sudo().create(employee_values)
            self._ensure_employee_user(employee, values)
            employees[employee.name] = employee
        return employees

    def _ensure_employee_user(self, employee, values):
        login = (values.get("Email professionnel") or employee.work_email or "").strip().lower()
        if not login:
            login = self._slugify(employee.name)
        users = self.env["res.users"].sudo().with_context(no_reset_password=True, active_test=False)
        user = users.search([("login", "=", login)], limit=1)
        if not user and employee.user_id:
            user = employee.user_id.sudo()
        group_ids = [self.env.ref("base.group_user").id]
        barman_group = self.env.ref("refuge_aventuriers.group_refuge_barman", raise_if_not_found=False)
        pos_user_group = self.env.ref("point_of_sale.group_pos_user", raise_if_not_found=False)
        if barman_group:
            group_ids.append(barman_group.id)
        elif pos_user_group:
            group_ids.append(pos_user_group.id)
        user_values = {
            "name": employee.name,
            "login": login,
            "email": values.get("Email professionnel") or employee.work_email or False,
            "phone": values.get("Téléphone") or employee.mobile_phone or False,
            "share": False,
            "groups_id": [Command.set(group_ids)],
        }
        if user:
            user.write(user_values)
        else:
            user = users.create(dict(user_values, active=True))
        employee.sudo().write({"user_id": user.id})

    def _get_or_create_job(self, name):
        job_model = self.env["hr.job"].sudo()
        job = job_model.search([("name", "=", name), ("company_id", "in", [False, self.env.company.id])], limit=1)
        if job:
            return job
        return job_model.create({"name": name, "company_id": self.env.company.id})

    def _ensure_employee_availability(self, rows, employees):
        weekday_columns = {
            "Lundi": "0",
            "Mardi": "1",
            "Mercredi": "2",
            "Jeudi": "3",
            "Vendredi": "4",
            "Samedi": "5",
            "Dimanche": "6",
        }
        header = rows[2]
        for row in rows[3:]:
            values = dict(zip(header, row))
            employee = self._resolve_planning_employee(values["Employé"], employees)
            if not employee:
                continue
            preference = values["Préférence horaire"]
            preferred_start, preferred_end_clock = self._parse_preferred_window(preference)
            preferred_ends_next_day = "01h" in (preference or "").lower() or "flexible" in (preference or "").lower()
            if "apres 16" in (preference or "").lower() or "après 16" in (preference or "").lower():
                preferred_ends_next_day = True
            preferred_end = self._clock_to_slot_hour(preferred_end_clock, preferred_ends_next_day)
            for label, weekday in weekday_columns.items():
                raw = values[label]
                availability = {
                    "O": "available",
                    "~": "on_request",
                    "X": "unavailable",
                }.get(raw, "unavailable")
                record = self.env["refuge.employee.availability"].sudo().search(
                    [("employee_id", "=", employee.id), ("weekday", "=", weekday)],
                    limit=1,
                )
                availability_values = {
                    "employee_id": employee.id,
                    "weekday": weekday,
                    "availability": availability,
                    "preferred_start": preferred_start,
                    "preferred_end": preferred_end,
                    "preferred_ends_next_day": preferred_ends_next_day,
                    "note": preference,
                }
                if record:
                    record.write(availability_values)
                else:
                    self.env["refuge.employee.availability"].sudo().create(availability_values)

    def _ensure_tables(self):
        table_model = self.env["refuge.table"].sudo()
        table_specs = [
            ("Table 1", 10, 2, "Pres de la vitrine"),
            ("Table 2", 20, 2, "Coin calme"),
            ("Table 3", 30, 4, "Vue montagne"),
            ("Table 4", 40, 4, "Banquette"),
            ("Table 5", 50, 4, "Zone centrale"),
            ("Table 6", 60, 4, "Pres du comptoir"),
            ("Table 7", 70, 6, "Grand groupe"),
            ("Table 8", 80, 6, "Famille"),
            ("Table 9", 90, 2, "Terrasse"),
            ("Table 10", 100, 2, "Terrasse"),
            ("Table 11", 110, 4, "Terrasse"),
            ("Table 12", 120, 8, "Grande tablée"),
        ]
        for name, sequence, seats, note in table_specs:
            table = table_model.search([("name", "=", name)], limit=1)
            values = {"name": name, "sequence": sequence, "seats": seats, "note": note}
            if table:
                table.write(values)
            else:
                table_model.create(values)

    def _ensure_boms(self, rows, products):
        header = rows[0]
        for row in rows[1:]:
            values = dict(zip(header, row))
            if not values["Recette / Composition"] or values["Recette / Composition"] == "/":
                continue
            product = products[values["Nom"]]
            bom = self.env["mrp.bom"].sudo().search([("product_tmpl_id", "=", product.product_tmpl_id.id)], limit=1)
            components = self._parse_recipe(values["Recette / Composition"], products)
            if bom:
                bom.write({"type": "phantom", "bom_line_ids": [Command.clear()]})
            else:
                bom = self.env["mrp.bom"].sudo().create(
                    {
                        "product_tmpl_id": product.product_tmpl_id.id,
                        "product_qty": 1.0,
                        "type": "phantom",
                    }
                )
            bom.write(
                {
                    "bom_line_ids": [
                        Command.create(
                            {
                                "product_id": component.id,
                                "product_qty": quantity,
                                "product_uom_id": component.uom_id.id,
                            }
                        )
                        for component, quantity in components
                    ]
                }
            )

    def _ensure_stock_levels(self, rows, products, stock_location):
        stock_quant = self.env["stock.quant"].sudo()
        header = rows[0]
        for row in rows[1:]:
            values = dict(zip(header, row))
            stock_target = self._to_float(values["Stock actuel"])
            if stock_target is None:
                continue
            product = products[values["Nom"]]
            current_qty = stock_quant._get_available_quantity(product, stock_location)
            delta = stock_target - current_qty
            if abs(delta) > 0.0001:
                stock_quant._update_available_quantity(product, stock_location, quantity=delta)

    def _ensure_orderpoints(self, rows, products, warehouse):
        header = rows[0]
        for row in rows[1:]:
            values = dict(zip(header, row))
            min_qty = self._to_float(values["Stock minimum"])
            if not min_qty or values["Catégorie"] in {"Cocktail", "Alcool Fort"}:
                continue
            product = products[values["Nom"]]
            orderpoint = self.env["stock.warehouse.orderpoint"].sudo().search(
                [("product_id", "=", product.id), ("location_id", "=", warehouse.lot_stock_id.id)],
                limit=1,
            )
            orderpoint_values = {
                "product_id": product.id,
                "location_id": warehouse.lot_stock_id.id,
                "company_id": self.env.company.id,
                "product_min_qty": min_qty,
                "product_max_qty": max(min_qty * 2, min_qty + 6),
                "qty_multiple": max(1.0, min_qty),
            }
            if orderpoint:
                orderpoint.write(orderpoint_values)
            else:
                self.env["stock.warehouse.orderpoint"].sudo().create(orderpoint_values)

    def _ensure_pos_config(self, refs, _reward_product):
        config = self.env["pos.config"].sudo().search([("name", "=", "Refuge des Aventuriers")], limit=1)
        available_categories = [
            refs["pos_categories"][key].id
            for key in ("biere", "vin_rouge", "vin_blanc", "cocktail", "alcool_fort", "soft")
        ]
        company = self.env.company
        values = {
            "name": "Refuge des Aventuriers",
            "receipt_header": "Le Refuge des Aventuriers\nSavoie",
            "receipt_footer": "Merci et a bientot au Refuge des Aventuriers.",
            "module_pos_restaurant": True,
            "iface_orderline_notes": True,
            "iface_printbill": True,
            "iface_splitbill": True,
            "limit_categories": True,
            "iface_available_categ_ids": [Command.set(available_categories)],
            "iface_start_categ_id": refs["pos_categories"]["cocktail"].id,
            "use_pricelist": False,
            "pricelist_id": self.env["product.pricelist"].search([], limit=1).id,
        }
        if config:
            config.write(values)
        else:
            config = self.env["pos.config"].sudo().create(values)
        self._ensure_pos_payment_methods(config)
        self._ensure_pos_restaurant_tables(config)
        return config

    def _ensure_pos_payment_methods(self, config):
        company = config.company_id or self.env.company
        config = config.sudo()
        self._ensure_company_accounting()
        if config.has_active_session:
            return
        if not config.journal_id:
            config.generate_pos_journal(company)
        config.setup_invoice_journal(company)
        valid_methods = config.payment_method_ids.exists()
        if not valid_methods:
            config.with_context(bypass_payment_method_ids_forbidden_change=True).write(
                {"payment_method_ids": [Command.clear()]}
            )
            config.assign_payment_journals(company)
        if not config.payment_method_ids:
            config.add_cash_payment_method()
        if not config.payment_method_ids:
            cash_journal = self.env["account.journal"].sudo().search(
                [
                    *self.env["account.journal"]._check_company_domain(company),
                    ("type", "=", "cash"),
                    ("code", "=", "RCSHRF"),
                ],
                limit=1,
            )
            if not cash_journal:
                cash_journal = self.env["account.journal"].sudo().create(
                    {
                        "name": _("Caisse Refuge"),
                        "code": "RCSHRF",
                        "type": "cash",
                        "company_id": company.id,
                    }
                )
            cash_method = self.env["pos.payment.method"].sudo().search(
                [
                    ("company_id", "=", company.id),
                    ("journal_id", "=", cash_journal.id),
                    ("name", "=", _("Especes Refuge")),
                ],
                limit=1,
            )
            if not cash_method:
                cash_method = self.env["pos.payment.method"].sudo().create(
                    {
                        "name": _("Especes Refuge"),
                        "journal_id": cash_journal.id,
                        "company_id": company.id,
                    }
                )
            config.with_context(bypass_payment_method_ids_forbidden_change=True).write(
                {"payment_method_ids": [Command.set(cash_method.ids)]}
            )
        if not config.payment_method_ids.filtered(lambda pm: not pm.is_cash_count):
            bank_journal = self.env["account.journal"].sudo().search(
                [
                    *self.env["account.journal"]._check_company_domain(company),
                    ("type", "=", "bank"),
                ],
                limit=1,
            )
            if not bank_journal:
                bank_journal = self.env["account.journal"].sudo().create(
                    {
                        "name": _("Banque Refuge"),
                        "code": "RBANK",
                        "type": "bank",
                        "company_id": company.id,
                    }
                )
            card_method = self.env["pos.payment.method"].sudo().search(
                [
                    ("company_id", "=", company.id),
                    ("journal_id", "=", bank_journal.id),
                    ("name", "=", _("Carte / Banque")),
                ],
                limit=1,
            )
            if not card_method:
                card_method = self.env["pos.payment.method"].sudo().create(
                    {
                        "name": _("Carte / Banque"),
                        "journal_id": bank_journal.id,
                        "company_id": company.id,
                    }
                )
            config.with_context(bypass_payment_method_ids_forbidden_change=True).write(
                {"payment_method_ids": [Command.link(card_method.id)]}
            )
        # Retirer le mode « compte client » (split_transactions) s'il est le seul disponible :
        # il impose un client et peut declencher une facture PDF au paiement.
        orphan_pay_later = config.payment_method_ids.filtered(
            lambda pm: pm.split_transactions and not pm.journal_id
        )
        if orphan_pay_later and len(config.payment_method_ids) <= 2:
            config.with_context(bypass_payment_method_ids_forbidden_change=True).write(
                {"payment_method_ids": [Command.unlink(*orphan_pay_later.ids)]}
            )
        if not config.payment_method_ids:
            _logger.warning(
                "Refuge POS : aucun mode de paiement configure (fermer la session POS puis relancer le setup)."
            )

    def _ensure_pos_restaurant_tables(self, config):
        """Synchronise les refuge.table vers restaurant.floor / restaurant.table du POS."""
        if not config.module_pos_restaurant:
            return
        config = config.sudo()
        session_open = config.has_active_session
        floor_model = self.env["restaurant.floor"].sudo()
        table_model = self.env["restaurant.table"].sudo()
        refuge_tables = self.env["refuge.table"].sudo().search([], order="sequence, name")
        if not refuge_tables:
            return

        floor = floor_model.search(
            [
                ("pos_config_ids", "in", config.id),
                ("name", "=", "Refuge des Aventuriers"),
            ],
            limit=1,
        )
        if not floor:
            floor = config.floor_ids.filtered(lambda item: item.active)[:1]
        if not floor and not session_open:
            floor = floor_model.create(
                {
                    "name": "Refuge des Aventuriers",
                    "pos_config_ids": [Command.link(config.id)],
                }
            )
        elif not floor:
            return
        elif not session_open:
            floor.write(
                {
                    "name": "Refuge des Aventuriers",
                    "active": True,
                }
            )
            if config.id not in floor.pos_config_ids.ids:
                floor.pos_config_ids = [Command.link(config.id)]
        elif floor.name != "Refuge des Aventuriers":
            floor.write({"name": "Refuge des Aventuriers"})

        if not session_open and floor.id not in config.floor_ids.ids:
            config.floor_ids = [Command.link(floor.id)]

        cols = 4
        spacing = 130
        synced_ids = []
        for index, refuge_table in enumerate(refuge_tables):
            row, col = divmod(index, cols)
            table_values = {
                "name": refuge_table.name,
                "floor_id": floor.id,
                "seats": refuge_table.seats or 4,
                "active": refuge_table.active,
                "position_h": 90 + col * spacing,
                "position_v": 90 + row * spacing,
                "width": 90,
                "height": 90,
                "shape": "round" if (refuge_table.seats or 0) >= 6 else "square",
            }
            pos_table = refuge_table.restaurant_table_id
            if pos_table and pos_table.floor_id == floor:
                pos_table.write(table_values)
            else:
                pos_table = table_model.search(
                    [("floor_id", "=", floor.id), ("name", "=", refuge_table.name)],
                    limit=1,
                )
                if pos_table:
                    pos_table.write(table_values)
                else:
                    pos_table = table_model.create(table_values)
                refuge_table.restaurant_table_id = pos_table.id
            synced_ids.append(pos_table.id)

        orphans = table_model.search(
            [
                ("floor_id", "=", floor.id),
                ("id", "not in", synced_ids),
            ]
        )
        if orphans:
            orphans.write({"active": False})

    def _ensure_demo_schedule(self):
        today = fields.Date.today()
        monday = today - timedelta(days=today.weekday())
        week = self.env["refuge.schedule.week"].sudo().search([("week_start", "=", monday)], limit=1)
        if not week:
            week = self.env["refuge.schedule.week"].sudo().create({"week_start": monday})
        if not week.shift_ids:
            week._apply_company_template()

    def _ensure_demo_dataset(self, products, suppliers, pos_config):
        demo_partners = self._ensure_demo_clients_extra()
        self._ensure_demo_pos_orders(demo_partners)
        self._ensure_demo_purchase_orders(products, suppliers)
        self._ensure_demo_schedule_weeks()
        self._ensure_demo_pos_notes(pos_config)

    def _ensure_demo_clients_extra(self):
        demo_clients = [
            {
                "name": "Alice Testeuse",
                "email": "alice.testeuse@refuge.demo",
                "phone": "0600000001",
                "refuge_loyalty_points": 42,
                "refuge_total_spent": 87.5,
                "comment": "[DEMO] Cliente reguliere cocktails.",
            },
            {
                "name": "Bruno Randonneur",
                "email": "bruno.randonneur@refuge.demo",
                "phone": "0600000002",
                "refuge_loyalty_points": 118,
                "refuge_total_spent": 204.0,
                "comment": "[DEMO] A tester avec avantage 10%.",
            },
            {
                "name": "Claire Famille",
                "email": "claire.famille@refuge.demo",
                "phone": "0600000003",
                "refuge_loyalty_points": 205,
                "refuge_total_spent": 412.0,
                "comment": "[DEMO] A tester avec boisson offerte.",
            },
            {
                "name": "David Afterwork",
                "email": "david.afterwork@refuge.demo",
                "phone": "0600000004",
                "refuge_loyalty_points": 9,
                "refuge_total_spent": 29.0,
                "comment": "[DEMO] Petit panier moyen.",
            },
            {
                "name": "Emma Terrasse",
                "email": "emma.terrasse@refuge.demo",
                "phone": "0600000005",
                "refuge_loyalty_points": 64,
                "refuge_total_spent": 135.0,
                "comment": "[DEMO] Test commande sur table.",
            },
            {
                "name": "Felix Groupe",
                "email": "felix.groupe@refuge.demo",
                "phone": "0600000006",
                "refuge_loyalty_points": 151,
                "refuge_total_spent": 299.0,
                "comment": "[DEMO] Reservation groupe.",
            },
        ]
        partners = []
        today = fields.Date.today()
        for offset, values in enumerate(demo_clients, start=1):
            partner = self.env["res.partner"].sudo().search([("email", "=", values["email"])], limit=1)
            partner_values = {
                "name": values["name"],
                "email": values["email"],
                "phone": values["phone"],
                "customer_rank": 1,
                "company_type": "person",
                "refuge_partner_type": "client",
                "refuge_first_visit_date": today - timedelta(days=30 * offset),
                "refuge_birthdate": today - timedelta(days=365 * (24 + offset)),
                "refuge_loyalty_points": values["refuge_loyalty_points"],
                "refuge_total_spent": values["refuge_total_spent"],
                "refuge_loyalty_last_activity": today - timedelta(days=offset * 3),
                "comment": values["comment"],
            }
            if partner:
                partner.write(partner_values)
            else:
                partner = self.env["res.partner"].sudo().create(partner_values)
            partners.append(partner)
        return partners

    def _ensure_demo_pos_orders(self, demo_partners):
        product_model = self.env["product.product"].sudo()
        tables = self.env["refuge.table"].sudo().search([], order="sequence")
        if not tables:
            return

        def pick(category, fallback=None):
            product = product_model.search(
                [("refuge_menu_category", "=", category), ("available_in_pos", "=", True)],
                limit=1,
            )
            if product:
                return product
            if fallback:
                return product_model.search([("name", "ilike", fallback)], limit=1)
            return product_model.search([("available_in_pos", "=", True)], limit=1)

        products = {
            "cocktail": pick("cocktail"),
            "biere": pick("biere"),
            "soft": pick("soft"),
            "vin": pick("vin_rouge"),
        }
        demo_orders = [
            {
                "marker": "[DEMO] Commande table en attente",
                "partner": demo_partners[4],
                "customer_name": "Emma Terrasse",
                "table": tables[0],
                "state": "pending",
                "delay_hours": -1,
                "lines": [("cocktail", 2), ("soft", 1)],
            },
            {
                "marker": "[DEMO] Commande barman en preparation",
                "partner": demo_partners[1],
                "customer_name": "Bruno Randonneur",
                "table": tables[2],
                "state": "preparing",
                "delay_hours": -2,
                "lines": [("biere", 2), ("cocktail", 1)],
            },
            {
                "marker": "[DEMO] Commande prete a servir",
                "partner": demo_partners[0],
                "customer_name": "Alice Testeuse",
                "table": tables[4],
                "state": "ready",
                "delay_hours": -3,
                "lines": [("vin", 1), ("soft", 2)],
            },
            {
                "marker": "[DEMO] Commande annulee",
                "partner": demo_partners[3],
                "customer_name": "David Afterwork",
                "table": tables[6],
                "state": "cancelled",
                "delay_hours": -5,
                "lines": [("cocktail", 1)],
            },
        ]
        pos_order_model = self.env["pos.order"].sudo()
        session = pos_order_model._refuge_get_or_create_pos_session()
        if not session:
            return
        for values in demo_orders:
            order = pos_order_model.search([("note", "=", values["marker"])], limit=1)
            line_specs = []
            amount_total = 0.0
            line_commands = []
            for category, qty in values["lines"]:
                product = products.get(category)
                if not product:
                    continue
                subtotal = product.lst_price * qty
                amount_total += subtotal
                line_specs.append({"product_id": product.id, "qty": qty})
                line_commands.append(
                    Command.create(
                        {
                            "product_id": product.id,
                            "name": product.display_name,
                            "qty": qty,
                            "price_unit": product.lst_price,
                            "price_subtotal": subtotal,
                            "price_subtotal_incl": subtotal,
                        }
                    )
                )
            if not line_commands:
                continue
            sequence_number = session.sequence_number
            pos_reference, _uid = pos_order_model._refuge_build_pos_reference(session, sequence_number)
            order_values = {
                "name": pos_reference,
                "pos_reference": pos_reference,
                "sequence_number": sequence_number,
                "session_id": session.id,
                "company_id": session.company_id.id,
                "partner_id": values["partner"].id,
                "refuge_source": "table",
                "refuge_preparation_state": values["state"],
                "refuge_table_id": values["table"].id,
                "refuge_customer_name": values["customer_name"],
                "date_order": fields.Datetime.now() + timedelta(hours=values["delay_hours"]),
                "amount_total": amount_total,
                "amount_tax": 0.0,
                "amount_paid": 0.0,
                "amount_return": 0.0,
                "state": "cancel" if values["state"] == "cancelled" else "draft",
                "note": values["marker"],
                "table_id": values["table"].restaurant_table_id.id
                if values["table"].restaurant_table_id
                else False,
                "lines": [Command.clear()] + line_commands,
            }
            if order:
                order.write(order_values)
            else:
                pos_order_model.create(order_values)
                session.sudo().write({"sequence_number": sequence_number + 1})

    def _ensure_demo_purchase_orders(self, products, suppliers):
        purchase_order_model = self.env["purchase.order"].sudo()
        supplier_products = [
            product
            for product in products.values()
            if product.product_tmpl_id.seller_ids and product.refuge_menu_category not in {"cocktail", "alcool_fort"}
        ]
        if not supplier_products:
            return
        grouped_products = {}
        for product in supplier_products:
            seller = product.product_tmpl_id.seller_ids[:1]
            if not seller:
                continue
            grouped_products.setdefault(seller.partner_id.id, [])
            if len(grouped_products[seller.partner_id.id]) < 3:
                grouped_products[seller.partner_id.id].append(product)
        for partner_id, partner_products in list(grouped_products.items())[:2]:
            marker = f"[DEMO] RFQ fournisseur {partner_id}"
            order = purchase_order_model.search([("notes", "=", marker)], limit=1)
            order_lines = []
            for product in partner_products:
                order_lines.append(
                    Command.create(
                        {
                            "product_id": product.id,
                            "name": product.display_name,
                            "product_qty": max(product.refuge_stock_minimum or 1.0, 2.0),
                            "price_unit": product.standard_price or product.lst_price,
                            "date_planned": fields.Datetime.now() + timedelta(days=2),
                            "product_uom": product.uom_po_id.id,
                        }
                    )
                )
            if not order_lines:
                continue
            values = {
                "partner_id": partner_id,
                "notes": marker,
                "date_order": fields.Datetime.now(),
                "order_line": [Command.clear()] + order_lines,
            }
            if order:
                order.write(values)
            else:
                purchase_order_model.create(values)

    def _ensure_demo_schedule_weeks(self):
        today = fields.Date.today()
        monday = today - timedelta(days=today.weekday())
        week_model = self.env["refuge.schedule.week"].sudo()
        for week_start, state in [
            (monday - timedelta(days=7), "validated"),
            (monday, "draft"),
            (monday + timedelta(days=7), "draft"),
        ]:
            week = week_model.search([("week_start", "=", week_start)], limit=1)
            if not week:
                week = week_model.create({"week_start": week_start})
            if not week.shift_ids:
                week._apply_company_template()
            if state == "validated" and week.state != "validated":
                week.action_validate()

    def _ensure_demo_pos_notes(self, pos_config):
        if not pos_config:
            return
        values = {
            "receipt_header": "Le Refuge des Aventuriers\nTests sur http://localhost:8071",
            "receipt_footer": "Merci et a bientot au Refuge des Aventuriers.\nPort de test: 8071",
        }
        pos_config.sudo().write(values)

    def _category_code(self, raw_category):
        return {
            "Bière": "biere",
            "Vin / Rouge": "vin_rouge",
            "Vin / Blanc": "vin_blanc",
            "Cocktail": "cocktail",
            "Alcool Fort": "alcool_fort",
            "Soft": "soft",
            "Ingrédient": "ingredient",
        }[raw_category]

    def _to_float(self, value):
        if value in {"", "/", None}:
            return None
        normalized = str(value).strip().replace(",", ".")
        try:
            return float(normalized)
        except ValueError:
            match = re.search(r"-?\d+(?:\.\d+)?", normalized)
            return float(match.group(0)) if match else None

    def _to_date(self, value):
        if not value or value == "/":
            return False
        return datetime.strptime(value, "%d/%m/%Y").date()

    def _slugify(self, value):
        slug = re.sub(r"[^a-z0-9]+", "_", value.lower())
        return slug.strip("_")[:64]

    def _parse_fraction(self, value):
        return float(Fraction(value.replace(",", ".")))

    @staticmethod
    def _clock_to_slot_hour(value, ends_next_day=False):
        from .refuge_company_opening import RefugeCompanyOpeningDay

        return RefugeCompanyOpeningDay._clock_to_slot_hour(value, ends_next_day)

    def _parse_preferred_window(self, preference):
        normalized = (preference or "").lower().replace("é", "e").replace("è", "e")
        if "flexible" in normalized:
            return 10.0, 1.0
        if "apres 16" in normalized or "après 16" in (preference or "").lower():
            return 16.0, 1.0
        if "18h" in normalized and "01h" in normalized:
            return 18.0, 1.0
        if "16h" in normalized and "01h" in normalized:
            return 16.0, 1.0
        if "10h" in normalized and "18h" in normalized:
            return 10.0, 18.0
        return 10.0, 18.0

    def _parse_recipe(self, recipe_text, products):
        components = []
        for raw_line in recipe_text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            lowered = line.lower()
            if "feuilles de menthe" in lowered:
                qty = self._parse_fraction(line.split()[0]) / 20.0
                components.append((products["Feuilles de Menthe"], qty))
                continue
            if "gouttes angostura" in lowered:
                qty = self._parse_fraction(line.split()[0]) / 400.0
                components.append((products["Angostura Bitters (20cl)"], qty))
                continue
            if "tranche d'orange" in lowered:
                qty = self._parse_fraction(line.split()[0]) / 8.0
                components.append((products["Orange (la pièce)"], qty))
                continue
            if "zeste d'orange" in lowered:
                qty = self._parse_fraction(line.split()[0]) / 20.0
                components.append((products["Orange (la pièce)"], qty))
                continue
            match = re.match(r"(?P<qty>[\d/.,]+)\s*(?P<unit>cl)?\s*(?P<name>.+)", line)
            if not match:
                continue
            qty = self._parse_fraction(match.group("qty"))
            unit = (match.group("unit") or "").strip().lower()
            ingredient_label = match.group("name").strip()
            if "citron vert" in lowered:
                # Excel : « 2 cl Citron vert » = volume de jus, pas 2 citrons entiers.
                # « 1/2 Citron vert » (sans cl) = demi-fruit, qty deja en nombre de pieces.
                if unit == "cl":
                    qty = qty / REFUGE_CITRON_VERT_CL_PER_PIECE
                components.append((products["Citron vert (la pièce)"], qty))
                continue
            if "tequila" in lowered:
                components.append((products["Tequila (75cl)"], qty / 75.0))
                continue
            if "cointreau" in lowered:
                components.append((products["Cointreau (1L)"], qty / 100.0))
                continue
            if "rhum blanc" in lowered:
                components.append((products["Rhum Blanc (75cl)"], qty / 75.0))
                continue
            if "sirop de canne" in lowered:
                components.append((products["Sirop de canne (70cl)"], qty / 70.0))
                continue
            if "perrier" in lowered or "eau gazeuse" in lowered:
                components.append((products["Perrier 1L"], qty / 100.0))
                continue
            if "whisky" in lowered:
                components.append((products["Whisky Scotch (75cl)"], qty / 75.0))
                continue
            if "vodka" in lowered:
                components.append((products["Vodka (75cl)"], qty / 75.0))
                continue
            if "ginger beer" in lowered:
                components.append((products["Ginger Beer (1L)"], qty / 100.0))
                continue
            if "prosecco" in lowered:
                components.append((products["Prosecco (75cl)"], qty / 75.0))
                continue
            if "aperol" in lowered:
                components.append((products["Aperol (1L)"], qty / 100.0))
                continue
            if "cranberry" in lowered:
                components.append((products["Cranberry (1L)"], qty / 100.0))
                continue
            if "gin" in lowered:
                components.append((products["Gin (75cl)"], qty / 75.0))
                continue
            if "campari" in lowered:
                components.append((products["Campari (75cl)"], qty / 75.0))
                continue
            if "vermouth rouge" in lowered:
                components.append((products["Vermouth Rouge (75cl)"], qty / 75.0))
                continue
            raise ValueError(f"Ingredient de recette non gere: {ingredient_label}")
        return components

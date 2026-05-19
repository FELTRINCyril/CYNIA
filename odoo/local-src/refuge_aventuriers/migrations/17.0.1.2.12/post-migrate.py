def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    employees = env["hr.employee"].sudo().search(
        ["|", ("refuge_first_name", "=", False), ("refuge_last_name", "=", False)]
    )
    for employee in employees:
        if employee.refuge_first_name and employee.refuge_last_name:
            continue
        parts = (employee.name or "").strip().split(None, 1)
        if not parts:
            continue
        values = {}
        if not employee.refuge_first_name:
            values["refuge_first_name"] = parts[0]
        if not employee.refuge_last_name:
            values["refuge_last_name"] = parts[1] if len(parts) > 1 else ""
        if values:
            employee.write(values)

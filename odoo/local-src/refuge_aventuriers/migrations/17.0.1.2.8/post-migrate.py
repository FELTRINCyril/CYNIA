def migrate(cr, version):
    from datetime import timedelta

    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    setup = env["refuge.setup.service"].sudo()
    setup.sync_reference_team_data()

    Employee = env["hr.employee"].sudo()
    for employee in Employee.search([]):
        if employee.refuge_preferred_start:
            continue
        label = employee.refuge_preferred_hours or ""
        if not label:
            continue
        start, end_clock = setup._parse_preferred_window(label)
        ends_next_day = "01h" in label.lower() or "lend" in label.lower() or "flexible" in label.lower()
        employee.write(
            {
                "refuge_preferred_start": start,
                "refuge_preferred_end": end_clock,
                "refuge_preferred_ends_next_day": ends_next_day,
            }
        )

    Week = env["refuge.schedule.week"].sudo()
    Shift = env["refuge.schedule.shift"].sudo()
    weeks_by_start = {}
    for week in Week.search([]):
        weeks_by_start.setdefault(week.week_start, []).append(week)
    for week_start, weeks in weeks_by_start.items():
        weeks = sorted(weeks, key=lambda item: item.id)
        keeper = weeks[0]
        for duplicate in weeks[1:]:
            Shift.search([("week_id", "=", duplicate.id)]).unlink()
            duplicate.unlink()
        week_end = week_start + timedelta(days=6)
        Shift.search(
            [
                ("week_id", "=", keeper.id),
                "|",
                ("date", "<", week_start),
                ("date", ">", week_end),
            ]
        ).unlink()

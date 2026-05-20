/** @odoo-module **/

/**
 * Generateur de planning Refuge (SAE 3.6).
 * - 1 employe par creneau d'ouverture
 * - Contraintes : 24 h/sem., 10 h/jour, 11 h repos, dispo X exclue
 * - Backtracking si un creneau bloque (evite les plannings incomplets)
 * - Aleatoire uniquement sur le choix entre candidats valides (variantes a chaque clic)
 */

const WEEKDAY_LABELS = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"];

function slotHourFromClock(clockHour, endsNextDay) {
    const hour = Number(clockHour);
    if (Number.isNaN(hour)) {
        return 18;
    }
    if (endsNextDay && hour < 12) {
        return hour + 24;
    }
    return hour;
}

function toAbsoluteHours(weekday, hourValue) {
    const wd = Number(weekday);
    const hour = Number(hourValue);
    if (hour >= 24) {
        return (wd + 1) * 24 + (hour - 24);
    }
    return wd * 24 + hour;
}

function shiftDuration(slot) {
    return Number(slot.end_hour) - Number(slot.start_hour);
}

function isMorningSlot(slot) {
    return Number(slot.start_hour) < 17;
}

function sortSlots(openingSlots) {
    return [...(openingSlots || [])].sort(
        (a, b) =>
            Number(a.weekday) - Number(b.weekday) ||
            Number(a.start_hour) - Number(b.start_hour)
    );
}

function getAvailability(employee, weekday) {
    const key = String(weekday);
    return employee.availability_map?.[key] || { availability: "available" };
}

function getPreferences(employee, weekday) {
    const info = getAvailability(employee, weekday);
    const prefStart =
        info.preferred_start != null ? Number(info.preferred_start) : Number(employee.preferred_start ?? 10);
    let prefEnd =
        info.preferred_end != null ? Number(info.preferred_end) : Number(employee.preferred_end ?? 18);
    if (info.preferred_end == null && employee.preferred_ends_next_day) {
        prefEnd = slotHourFromClock(employee.preferred_end ?? 1, true);
    } else if (info.preferred_ends_next_day) {
        prefEnd = slotHourFromClock(info.preferred_end ?? 1, true);
    }
    return { prefStart, prefEnd };
}

function isFlexibleEmployee(prefStart, prefEnd) {
    return prefStart <= 10.001 && prefEnd >= 24.5;
}

function canAssign(employee, weekday, slot, workedHours, dayHours, lastEndTime, shiftDateStr) {
    const duration = shiftDuration(slot);
    const maxHours = Number(employee.weekly_hours) || 24;
    if (workedHours[employee.id] + duration > maxHours + 0.001) {
        return false;
    }
    const dayKey = `${employee.id}-${shiftDateStr}`;
    if ((dayHours[dayKey] || 0) + duration > 10.001) {
        return false;
    }
    if (getAvailability(employee, weekday).availability === "unavailable") {
        return false;
    }
    const absStart = toAbsoluteHours(weekday, slot.start_hour);
    const prevEnd = lastEndTime[employee.id];
    if (prevEnd != null && absStart - prevEnd < 11 - 0.001) {
        return false;
    }
    return true;
}

function scoreCandidate(employee, weekday, slot, workedHours, randomBonus = 0) {
    const maxHours = Number(employee.weekly_hours) || 24;
    const { prefStart, prefEnd } = getPreferences(employee, weekday);
    const avail = getAvailability(employee, weekday).availability;
    const morning = isMorningSlot(slot);

    let score = 0;
    let isPrefViolation = true;

    if (morning) {
        if (prefStart <= 10.001 && prefEnd >= 17.5) {
            score += 20;
            isPrefViolation = false;
        } else if (isFlexibleEmployee(prefStart, prefEnd)) {
            score += 15;
            isPrefViolation = false;
        }
    } else if (prefStart >= 16) {
        score += 20;
        isPrefViolation = false;
    } else if (isFlexibleEmployee(prefStart, prefEnd)) {
        score += 15;
        isPrefViolation = false;
    }

    if (avail === "available") {
        score += 10;
    } else if (avail === "on_request") {
        score += 2;
    }

    score += maxHours - (workedHours[employee.id] || 0);
    score += randomBonus;

    return { score, isPrefViolation, isAvailWarning: avail === "on_request" };
}

function createState(employees) {
    const workedHours = {};
    const dayHours = {};
    const lastEndTime = {};
    const lastEndStack = {};
    for (const employee of employees) {
        workedHours[employee.id] = 0;
        lastEndStack[employee.id] = [];
    }
    return { workedHours, dayHours, lastEndTime, lastEndStack };
}

function applyToState(state, employee, weekday, slot, shiftDateStr) {
    const duration = shiftDuration(slot);
    state.workedHours[employee.id] = (state.workedHours[employee.id] || 0) + duration;
    const dayKey = `${employee.id}-${shiftDateStr}`;
    state.dayHours[dayKey] = (state.dayHours[dayKey] || 0) + duration;
    const stack = state.lastEndStack[employee.id] || [];
    stack.push(state.lastEndTime[employee.id]);
    state.lastEndStack[employee.id] = stack;
    state.lastEndTime[employee.id] = toAbsoluteHours(weekday, slot.end_hour);
}

function rollbackState(state, employee, weekday, slot, shiftDateStr) {
    const duration = shiftDuration(slot);
    state.workedHours[employee.id] -= duration;
    const dayKey = `${employee.id}-${shiftDateStr}`;
    state.dayHours[dayKey] = (state.dayHours[dayKey] || 0) - duration;
    if (state.dayHours[dayKey] <= 0.001) {
        delete state.dayHours[dayKey];
    }
    const stack = state.lastEndStack[employee.id] || [];
    const previous = stack.pop();
    if (previous === undefined) {
        delete state.lastEndTime[employee.id];
    } else {
        state.lastEndTime[employee.id] = previous;
    }
    state.lastEndStack[employee.id] = stack;
}

function buildAssignmentRow(employee, slot, weekday, shiftDate, meta) {
    return {
        weekday,
        date: shiftDate,
        start_hour: Number(slot.start_hour),
        end_hour: Number(slot.end_hour),
        label: slot.label || "",
        employee_id: employee.id,
        employee_name: employee.name,
        role: employee.job_label || "Equipe",
        is_pref_violation: meta.isPrefViolation,
        is_avail_warning: meta.isAvailWarning,
    };
}

/**
 * Backtracking : tous les creneaux doivent etre couverts sinon echec (null).
 */
function buildFullPlanning(employees, orderedSlots, weekDates, randomBonusFactory) {
    const empList = employees.map((e) => ({ ...e }));
    const state = createState(empList);
    const assignments = [];

    function recurse(slotIndex) {
        if (slotIndex >= orderedSlots.length) {
            return assignments.map((row) => ({ ...row }));
        }

        const slot = orderedSlots[slotIndex];
        const weekday = Number(slot.weekday);
        const shiftDate = weekDates?.[weekday] || null;
        const dateKey = shiftDate || String(weekday);

        const candidates = empList.filter((emp) =>
            canAssign(emp, weekday, slot, state.workedHours, state.dayHours, state.lastEndTime, dateKey)
        );
        if (!candidates.length) {
            return null;
        }

        const scored = candidates.map((emp) => {
            const bonus = randomBonusFactory ? randomBonusFactory() : 0;
            const meta = scoreCandidate(emp, weekday, slot, state.workedHours, bonus);
            return { emp, ...meta };
        });
        scored.sort((a, b) => b.score - a.score);

        // Tous les candidats valides (ordre par score) : le backtracking doit explorer
        // au-dela du « meilleur palier » sinon certains plannings restent incomplets.
        for (const pick of scored) {
            applyToState(state, pick.emp, weekday, slot, dateKey);
            assignments.push(buildAssignmentRow(pick.emp, slot, weekday, shiftDate, pick));
            const found = recurse(slotIndex + 1);
            if (found) {
                return found;
            }
            assignments.pop();
            rollbackState(state, pick.emp, weekday, slot, dateKey);
        }
        return null;
    }

    return recurse(0);
}

/**
 * @returns {{ assignments: Array, unassigned: Array, uncoveredHours: number } | null}
 */
export function generateRefugePlanning(employees, openingSlots, options = {}) {
    const orderedSlots = sortSlots(openingSlots);
    if (!orderedSlots.length) {
        return { assignments: [], unassigned: [], uncoveredHours: 0 };
    }
    const weekDates = options.weekDates || {};
    const plan = buildFullPlanning(employees, orderedSlots, weekDates, () => Math.random() * 5);
    if (!plan || plan.length !== orderedSlots.length) {
        return null;
    }
    return { assignments: plan, unassigned: [], uncoveredHours: 0 };
}

export function generateRefugePlanningVariants(employees, openingSlots, weekDates, maxVariants = 12) {
    const orderedSlots = sortSlots(openingSlots);
    if (!orderedSlots.length) {
        return [];
    }
    const seen = new Set();
    const variants = [];

    for (let attempt = 0; attempt < 200 && variants.length < maxVariants; attempt++) {
        const plan = buildFullPlanning(employees, orderedSlots, weekDates, () => Math.random() * 8);
        if (!plan || plan.length !== orderedSlots.length) {
            continue;
        }
        const signature = plan
            .map((row) => `${row.weekday}-${row.start_hour}-${row.end_hour}-${row.employee_id}`)
            .sort()
            .join("|");
        if (seen.has(signature)) {
            continue;
        }
        seen.add(signature);
        variants.push({ assignments: plan, unassigned: [], uncoveredHours: 0 });
    }

    for (let i = variants.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [variants[i], variants[j]] = [variants[j], variants[i]];
    }
    return variants;
}

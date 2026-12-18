
import csv
from pathlib import Path
from datetime import date, timedelta

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUTPUT = ROOT / "submission" / "H5_visit_list.csv"

TODAY = date(2026, 10, 26)
HORIZON = 6
GRACE = 28

VACCINES = {
    "BCG": (0, 365, None, 0),
    "HepB-0": (0, 0, None, 0),
    "OPV-0": (0, 15, None, 0),
    "OPV-1": (42, 1825, None, 0),
    "OPV-2": (70, 1825, "OPV-1", 28),
    "OPV-3": (98, 1825, "OPV-2", 28),
    "Penta-1": (42, 365, None, 0),
    "Penta-2": (70, 365, "Penta-1", 28),
    "Penta-3": (98, 365, "Penta-2", 28),
    "RVV-1": (42, 365, None, 0),
    "RVV-2": (70, 365, "RVV-1", 28),
    "RVV-3": (98, 365, "RVV-2", 28),
    "fIPV-1": (42, 365, None, 0),
    "fIPV-2": (98, 365, "fIPV-1", 56),
    "fIPV-3": (276, 729, "fIPV-2", 56),
    "PCV-1": (42, 365, None, 0),
    "PCV-2": (98, 729, "PCV-1", 60),
    "PCV-B": (276, 729, "PCV-2", 60),
    "MR-1": (276, 1825, None, 0),
    "MR-2": (490, 1825, "MR-1", 28),
    "OPV-B": (490, 1825, "OPV-3", 180),
    "DPT-B1": (490, 2554, "Penta-3", 180),
    "DPT-B2": (1827, 2554, "DPT-B1", 0),
}

VACCINE_ALIASES = {
    "penta1": "Penta-1",
    "penta2": "Penta-2",
    "penta3": "Penta-3",
    "pentab1": "DPT-B1",
    "pentab2": "DPT-B2",
    "dptb1": "DPT-B1",
    "dptb2": "DPT-B2",
    "opvb": "OPV-B",
    "mr1": "MR-1",
    "mr2": "MR-2",
    "pcvb": "PCV-B",
    "hepb0": "HepB-0",
}


def parse_date(value):
    value = (value or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def number(value):
    try:
        return float(str(value).strip())
    except (ValueError, TypeError):
        return None


def yes(value):
    return str(value or "").strip().upper() in {
        "Y", "YES", "TRUE", "1"
    }


def age_days(dob):
    return (TODAY - dob).days if dob else None


def add_item(
    items,
    member_id,
    item,
    due_date,
    high_risk=False,
    force_overdue=False,
    overdue_after_grace=True,
):
    if not due_date:
        return

    if force_overdue:
        status = "overdue"

    elif due_date < TODAY:
        if not overdue_after_grace:
            status = "overdue"
        elif (TODAY - due_date).days > GRACE:
            status = "overdue"
        else:
            status = "due_today"

    elif due_date == TODAY:
        status = "due_today"

    elif due_date <= TODAY + timedelta(days=HORIZON):
        status = "due_this_week"

    else:
        return

    if status == "due_this_week":
        priority = 3
    elif high_risk:
        priority = 1
    else:
        priority = 2

    items.append({
        "member_id": member_id,
        "due_item": item,
        "priority": priority,
        "status": status,
        "due_date": due_date.isoformat(),
    })


def normalize_vaccine_name(raw):
    value = "".join(
        ch for ch in raw.lower() if ch.isalnum()
    )

    for canonical in VACCINES:
        normalized = "".join(
            ch for ch in canonical.lower() if ch.isalnum()
        )
        if normalized == value:
            return canonical

    return VACCINE_ALIASES.get(value)


def read_vaccines(raw):
    result = {}

    for entry in (raw or "").split(";"):
        if ":" not in entry:
            continue

        name, raw_date = entry.split(":", 1)
        canonical = normalize_vaccine_name(name.strip())
        administered = parse_date(raw_date.strip())

        if canonical and administered:
            if (
                canonical not in result
                or administered < result[canonical]
            ):
                result[canonical] = administered

    return result


def read_td_doses(raw):
    result = {}

    for entry in (raw or "").split(";"):
        if ":" not in entry:
            continue

        name, raw_date = entry.split(":", 1)
        name = name.strip().upper()
        administered = parse_date(raw_date.strip())

        if name in {"TD-1", "TD-2", "TD-BST"} and administered:
            result[name] = administered

    return result


def parse_bp_reading(raw):
    values = [
        number(x)
        for x in (raw or "").replace("/", " ").split()
    ]

    if len(values) < 2 or values[0] is None or values[1] is None:
        return None

    if values[0] == 0 and values[1] == 0:
        return None

    return values[0], values[1]


def generate(output_path=OUTPUT, write_csv=True):
    with open(
        DATA / "household_register.csv",
        newline="",
        encoding="utf-8-sig",
    ) as f:
        members = list(csv.DictReader(f))

    items = []

    for m in members:
        mid = m["member_id"]
        dob = parse_date(m.get("dob"))
        age = age_days(dob)
        pregnant = yes(m.get("pregnant"))

        # ---------- MEMBER-LEVEL HIGH-RISK STATUS (VIS-5.1) ----------
        hb = number(m.get("last_hb_gdl"))
        anc_bp = parse_bp_reading(m.get("last_anc_bp"))
        high_anc_bp = (
            anc_bp is not None
            and (anc_bp[0] >= 140 or anc_bp[1] >= 90)
        )
        pregnancy_high_risk = pregnant and (
            (hb is not None and hb < 7)
            or high_anc_bp
        )

        newborn_high_risk = (
            dob is not None and age is not None and 0 <= age <= 42
        )

        muac = number(m.get("last_muac_cm"))
        oedema = yes(m.get("bilateral_pitting_oedema"))
        muac_high_risk = (
            dob is not None
            and age is not None
            and 184 <= age <= 1824
            and ((muac is not None and muac < 11.5) or oedema)
        )

        condition = (m.get("ncd_condition") or "").strip().upper()
        bp_reading = parse_bp_reading(m.get("last_bp_reading"))
        ncd_high_risk = (
            ("HTN" in condition or "DM" in condition)
            and bp_reading is not None
            and (bp_reading[0] >= 140 or bp_reading[1] >= 90)
        )

        member_high_risk = (
            pregnancy_high_risk
            or newborn_high_risk
            or muac_high_risk
            or ncd_high_risk
        )

        # ---------- PREGNANCY: ANC ----------
        lmp = parse_date(m.get("lmp_date"))

        anc_dates = [
            parse_date(x.strip())
            for x in (m.get("anc_visit_dates") or "").split(";")
        ]
        anc_dates = sorted(d for d in anc_dates if d)

        if pregnant and lmp and len(anc_dates) < 4:
            windows = [
                (0, 84),
                (98, 182),
                (196, 238),
                (252, 280),
            ]

            index = len(anc_dates)
            start, end = windows[index]

            due_start = lmp + timedelta(days=start)
            due_end = lmp + timedelta(days=end)

            if TODAY > due_end:
                add_item(
                    items, mid, f"ANC-{index + 1}", due_end,
                    high_risk=member_high_risk,
                    overdue_after_grace=False,
                )

            elif TODAY >= due_start:
                add_item(
                    items, mid, f"ANC-{index + 1}", due_start,
                    high_risk=member_high_risk,
                )

            elif due_start <= TODAY + timedelta(days=HORIZON):
                add_item(
                    items, mid, f"ANC-{index + 1}", due_start,
                    high_risk=member_high_risk,
                )

        # ---------- PREGNANCY: HIGH RISK ----------
        if pregnancy_high_risk:
            add_item(
                items, mid, "HRP-followup", TODAY,
                high_risk=True,
            )

        # ---------- PREGNANCY: Td ----------
        if pregnant and anc_dates:
            td_doses = read_td_doses(m.get("td_doses"))

            if yes(m.get("td_booster_eligible")):
                if "TD-BST" not in td_doses:
                    add_item(
                        items, mid, "Td-BST", anc_dates[0],
                        high_risk=member_high_risk,
                    )

            else:
                if "TD-1" not in td_doses:
                    add_item(
                        items, mid, "Td-1", anc_dates[0],
                        high_risk=member_high_risk,
                    )

                elif "TD-2" not in td_doses:
                    td2_due = (
                        td_doses["TD-1"] + timedelta(days=28)
                    )
                    add_item(
                        items, mid, "Td-2", td2_due,
                        high_risk=member_high_risk,
                    )

        # ---------- CHILD VACCINES ----------
        if dob and age is not None and 0 <= age <= 2554:
            given = read_vaccines(m.get("child_vaccines"))

            for vaccine, (
                due_age,
                last_age,
                previous,
                gap,
            ) in VACCINES.items():

                if vaccine in given:
                    continue

                if age > last_age:
                    continue

                if previous and previous not in given:
                    continue

                due = dob + timedelta(days=due_age)

                if previous:
                    due = max(
                        due,
                        given[previous] + timedelta(days=gap),
                    )

                if due > dob + timedelta(days=last_age):
                    continue

                upper_date = dob + timedelta(days=last_age)

                if TODAY >= upper_date and due <= TODAY:
                    add_item(
                        items, mid, vaccine, upper_date,
                        high_risk=member_high_risk,
                        force_overdue=True,
                    )
                else:
                    add_item(
                        items, mid, vaccine, due,
                        high_risk=member_high_risk,
                    )

        # ---------- NEWBORN HBNC ----------
        if dob and age is not None and 0 <= age <= 42:
            institutional = (
                (m.get("place_of_delivery") or "")
                .strip()
                .lower() == "institution"
            )

            if institutional:
                visit_days = [3, 7, 14, 21, 28, 42]
            else:
                visit_days = [1, 3, 7, 14, 21, 28, 42]

            done = set()

            for value in (
                m.get("hbnc_visits_done") or ""
            ).split(";"):

                value = (
                    value.strip()
                    .upper()
                    .replace("HBNC-D", "")
                    .replace("D", "")
                )

                if value.isdigit():
                    done.add(int(value))

            scheduled = [
                (d, dob + timedelta(days=d - 1))
                for d in visit_days
            ]

            past = [
                (d, dt) for d, dt in scheduled if dt <= TODAY
            ]

            future = [
                (d, dt) for d, dt in scheduled if dt > TODAY
            ]

            pending_past = [
                (d, dt) for d, dt in past if d not in done
            ]

            if pending_past:
                d, dt = pending_past[-1]

                add_item(
                    items, mid, f"HBNC-D{d}", dt,
                    high_risk=True,
                    overdue_after_grace=False,
                )

            else:
                pending_future = [
                    (d, dt) for d, dt in future if d not in done
                ]

                if pending_future:
                    d, dt = pending_future[0]

                    add_item(
                        items, mid, f"HBNC-D{d}", dt,
                        high_risk=True,
                    )

        # ---------- MUAC FOLLOW-UP ----------
        if dob and age is not None and 178 <= age <= 1824:
            last_muac_date = parse_date(m.get("last_muac_date"))

            if last_muac_date:
                due = last_muac_date + timedelta(days=30)
            else:
                due = dob + timedelta(days=184)

            muac = number(m.get("last_muac_cm"))
            oedema = yes(m.get("bilateral_pitting_oedema"))

            muac_high_risk = (
                184 <= age <= 1824
                and (
                    (muac is not None and muac < 11.5)
                    or oedema
                )
            )

            add_item(
                items, mid, "MUAC-check", due,
                high_risk=member_high_risk,
            )

        # ---------- NCD FOLLOW-UP ----------
        last_bp = parse_date(m.get("last_bp_check_date"))
        last_sugar = parse_date(m.get("last_sugar_check_date"))

        if "HTN" in condition:
            if last_bp:
                add_item(
                    items, mid, "BP-followup",
                    last_bp + timedelta(days=30),
                    high_risk=member_high_risk,
                )
            else:
                add_item(
                    items, mid, "BP-followup", TODAY,
                    high_risk=member_high_risk,
                    force_overdue=True,
                )

        if "DM" in condition:
            if last_sugar:
                add_item(
                    items, mid, "Sugar-followup",
                    last_sugar + timedelta(days=30),
                    high_risk=member_high_risk,
                )
            else:
                add_item(
                    items, mid, "Sugar-followup", TODAY,
                    high_risk=member_high_risk,
                    force_overdue=True,
                )

    # ---------- REMOVE DUPLICATES ----------
    unique = {}

    for item in items:
        key = (item["member_id"], item["due_item"])

        if (
            key not in unique
            or item["priority"] < unique[key]["priority"]
        ):
            unique[key] = item

    sorted_items = sorted(
        unique.values(),
        key=lambda x: (
            x["priority"],
            x["member_id"],
            x["due_item"],
        ),
    )

    # ---------- SAVE CSV ----------
    if write_csv:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(
            output_path,
            "w",
            newline="",
            encoding="utf-8",
        ) as f:
            writer = csv.DictWriter(
                f,
                fieldnames=["member_id", "due_item", "priority"],
            )

            writer.writeheader()

            for item in sorted_items:
                writer.writerow({
                    "member_id": item["member_id"],
                    "due_item": item["due_item"],
                    "priority": item["priority"],
                })

        print(f"Generated {len(sorted_items)} visit-list rows.")
        print(f"Saved to: {output_path}")

    return sorted_items


if __name__ == "__main__":
    generate()

"""دفتر 43 — سجل موقف كل ضابط يوم بيوم.

الشكل الورقي: صف لكل ضابط، وعمود لكل يوم في الشهر، والخانة رمز الحالة
اللي كان عليها اليوم ده، وتحت الجدول مفتاح الرموز. الدفتر ده بيتستخدم
كإثبات رسمي لتواجد الفرد من عدمه في يوم معيّن، فكل خانة هنا **محسوبة من
تكليفات اليوم نفسها** — مش مدخلة بإيد تانية — وبتقدر تفتحها وتشوف الخدمة
اللي وراها.

الرموز في REGISTER_CODES تحت — مكان واحد لتعديلها كلها.
"""
import calendar
import logging
from datetime import date

from .courses import by_id as courses_by_id
from .duty import officer_row, summarise
from .people import officers_on

logger = logging.getLogger(__name__)

# أنواع الراحة المرتبة مسبقًا حسب نظام راحة الضابط (أسبوعية/نصف شهرية/
# شهرية) — هي بس اللي بتاخد رمز «ر». أي نوع تاني (إجازة مصيف، مجمعة،
# راحة حرة...) إجازة مش راحة مرتبة، فبتاخد «ج».
SCHEDULED_REST_TYPES = {"أسبوعية", "نصف شهرية", "شهرية"}

# (المجموعة، الخانة) -> رمز الدفتر + تصنيف عائلته + وصف تفصيلي (للتلميح
# عند فتح الخانة بس — مش هو اللي بيتعرض في مفتاح الرموز، ده في LEGEND
# تحت لأن أنواع كتير بقت بترمز لنفس الحرف).
#
# كل شكل شغل (حراسة/خدمة/داخلية/طبية وهو موجود/صافي) بقى رمز واحد «أ» —
# دفتر 43 بيثبت التواجد بس، مش نوع الخدمة (ده موجود أصلًا في يومية
# التشغيل). ضابط العيادة تحديدًا كان بياخد «ط» كل يوم حتى لو شغال عادي،
# فده كان بيغطي حقيقة إنه موجود زي أي حد — دلوقتي بياخد نفس رمز الجميع.
#
# ("خوارج"|"طبية", "راحة") مش هنا لأنهم مش رمز ثابت — بيتحددوا في
# cell_for() من نوع الإجازة نفسه (مرتبة = ر، غير كده = ج).
REGISTER_CODES = {
    ("حراسات", None):      {"code": "أ",   "label": "حراسات",            "family": "عمل"},
    ("خارجية", "صباحية"):  {"code": "أ",   "label": "خدمة صباحية",       "family": "عمل"},
    ("خارجية", "ليلية"):   {"code": "أ",   "label": "خدمة ليلية",        "family": "عمل"},
    ("خارجية", "بحث"):     {"code": "أ",   "label": "تشغيل إدارة البحث", "family": "عمل"},
    ("داخلية", "صباحية"):  {"code": "أ",   "label": "داخلية صباحية",     "family": "عمل"},
    ("داخلية", "ليلية"):   {"code": "أ",   "label": "داخلية ليلية",      "family": "عمل"},
    ("طبية", "موجود"):     {"code": "أ",   "label": "طبية",              "family": "عمل"},
    ("صافي", None):        {"code": "أ",   "label": "عمل بالإدارة",      "family": "عمل"},
    ("خوارج", "تقصيرة"):   {"code": "أ ت", "label": "تقصيرة",            "family": "عمل"},
    ("خوارج", "طارئة"):    {"code": "ج",   "label": "إجازة طارئة",       "family": "إجازة"},
    ("خوارج", "مرضي"):     {"code": "م",   "label": "مرضي",              "family": "خارج"},
    ("خوارج", "غياب"):     {"code": "غ",   "label": "غياب",              "family": "خارج"},
    ("خوارج", "انتداب"):   {"code": "ن",   "label": "انتداب",            "family": "خارج"},
    ("خوارج", "مأمورية"):  {"code": "مأ",  "label": "مأمورية",           "family": "خارج"},
    ("خوارج", "فرقة"):     {"code": "ف",   "label": "فرقة",              "family": "خارج"},
    # «راحة فرقة» اتلغت؛ صفوف الأرشيف المكتوب فيها بتتقري كفرقة
    ("خوارج", "راحة فرقة"):{"code": "ف",   "label": "فرقة",              "family": "خارج"},
}
# الضابط مكانش على القوة يومها (انضم بعده أو خرج قبله)
OFF_FORCE = {"code": "—", "label": "ليس على القوة", "family": "خارج القوة"}
# اليوم نفسه مالوش يومية مسجّلة أصلًا. لازم يبقى رمز مستقل: الدفتر ده
# بيتستخدم كإثبات تواجد، وخانة فاضية معناها «مفيش سجل» — مش معناها إن
# الضابط كان بيشتغل بالإدارة، ولا إنه كان غايب.
NO_RECORD = {"code": "·", "label": "لا توجد يومية مسجّلة", "family": "بدون سجل"}

FAMILIES = ["عمل", "راحة", "إجازة", "خارج"]

# مفتاح الرموز المعروض تحت الدفتر — منفصل عن REGISTER_CODES لأن أنواع
# كتير بقت بترمز لنفس الحرف («أ» لوحده بيغطي 8 حالات)، فمفيش فايدة إن
# المفتاح يكرر نفس الرمز 8 مرات بتفاصيل مختلفة زي الأول.
LEGEND = [
    {"code": "أ",   "label": "عمل / موجود",         "family": "عمل"},
    {"code": "أ ت", "label": "تقصيرة (عمل ثم غادر مبكرًا)", "family": "عمل"},
    {"code": "ر",   "label": "راحة (مرتبة مسبقًا)",  "family": "راحة"},
    {"code": "ج",   "label": "إجازة",                "family": "إجازة"},
    {"code": "م",   "label": "مرضي",                 "family": "خارج"},
    {"code": "غ",   "label": "غياب",                 "family": "خارج"},
    {"code": "ن",   "label": "انتداب",                "family": "خارج"},
    {"code": "مأ",  "label": "مأمورية",               "family": "خارج"},
    {"code": "ف",   "label": "فرقة",                  "family": "خارج"},
    {"code": "ر*",  "label": "حالة خاصة باسم راحة",  "family": "خارج"},
]


def legend():
    """مفتاح الرموز — بيتعرض تحت الدفتر زي الورق."""
    return [dict(i) for i in LEGEND] + [dict(OFF_FORCE), dict(NO_RECORD)]


def recorded_days(data, days):
    """الأيام اللي فيها يومية فعلًا — الباقي «بدون سجل» مش «صافي»."""
    assignments = data.get("day_assignments") or {}
    states = data.get("day_officers") or {}
    return {d for d in days if assignments.get(d) or states.get(d)}


def cell_for(row):
    """رمز الدفتر لصف ضابط من يومية اليوم."""
    group, bucket = row["group"], row["bucket"]
    if group == "طبية" and bucket == "راحة":
        # ضابط العيادة مالوش غير حالتين بس: شغال (أ) أو مرتاح (ر) —
        # مفيش تفرقة راحة/إجازة بالنسبة له زي باقي الضباط.
        return {"code": "ر", "label": "طبية — راحة", "family": "راحة"}

    if bucket == "راحة":
        # حالة خوارج خاصة اسمها «راحة» ليست راحة من سجل الراحات؛ لا يجوز
        # ضمّها لإجمالي الراحة أو الإجازة لمجرد تشابه الاسم.
        if group == "خوارج" and row.get("status"):
            return {"code": "ر*", "label": row["status"], "family": "خارج"}
        # "خوارج"/"راحة" (اللي مش ليه بكت مستقل: طارئة/مرضي/فرقة كل واحدة
        # ليها بكت صريح فوق) — الفرق بين راحة مرتبة وإجازة بيتحدد من نوع
        # الإجازة نفسه.
        leave_type = (row.get("leave") or {}).get("type", "")
        if leave_type in SCHEDULED_REST_TYPES:
            return {"code": "ر", "label": leave_type or "راحة", "family": "راحة"}
        return {"code": "ج", "label": leave_type or "إجازة", "family": "إجازة"}

    info = REGISTER_CODES.get((group, bucket))
    if info is None:
        # تصنيف خوارج حر: أول حرف منه رمز واضح، ويظل محسوبًا «خارج».
        if group == "خوارج" and bucket:
            info = {"code": bucket[0], "label": bucket, "family": "خارج"}
        else:
            # خانة بنيوية جديدة غير الخوارج ما زالت تحتاج تعريف رمز صريح.
            logger.warning("لا يوجد رمز دفتر 43 لـ (%r, %r) — تم استخدام رمز بديل تلقائي.",
                           row["group"], row["bucket"])
            label = f'{row["group"]}{" · " + row["bucket"] if row["bucket"] else ""}'
            info = {"code": row["group"][0], "label": label, "family": "عمل"}
    return info


def month_days(year, month):
    last = calendar.monthrange(year, month)[1]
    return [date(year, month, d).isoformat() for d in range(1, last + 1)]


def _cell(row, day):
    info = cell_for(row)
    return {
        "day": day,
        "code": info["code"],
        "label": info["label"],
        "family": info["family"],
        "group": row["group"],
        "bucket": row["bucket"],
        # الخدمة اللي ورا الخانة — دي اللي بتظهر عند الضغط عليها
        "services": [{"name": s["name"], "shift": s["shift"], "kind": s["kind"]}
                     for s in row["services"]],
        "note": row["note"],
        "taqseera": row["taqseera"],
        "leave": row["leave"],
    }


def _tally(cells):
    """حصر: أيام لكل رمز، وأيام لكل عائلة، وعدد الخدمات بالاسم."""
    by_code, by_family, by_service = {}, {f: 0 for f in FAMILIES}, {}
    for cell in cells:
        by_code[cell["code"]] = by_code.get(cell["code"], 0) + 1
        if cell["family"] in by_family:
            by_family[cell["family"]] += 1
        for svc in cell["services"]:
            key = svc["name"]
            by_service[key] = by_service.get(key, 0) + 1
    return {
        "by_code": by_code,
        "by_family": by_family,
        "services": sorted(({"name": n, "count": c} for n, c in by_service.items()),
                            key=lambda x: (-x["count"], x["name"])),
        "days": len(cells),
    }


def _day_rows(data, days):
    """{اليوم: {officer_id: صف}} — نداء واحد لكل يوم بيغطي كل الضباط."""
    out = {}
    for day in days:
        out[day] = {r["id"]: r for r in summarise(data, day)["rows"]}
    return out


def month_register(data, year, month):
    """دفتر الشهر: صف لكل ضابط، عمود لكل يوم."""
    days = month_days(year, month)
    recorded = recorded_days(data, days)
    # الأيام اللي مالهاش يومية بتتحسب برضو: الراحة والفرقة سجلات بمدى
    # تواريخ، فبنعرف موقف الضابط فيها حتى من غير يومية. اللي مانعرفش عنه
    # حاجة (صافي) هو اللي بيفضل «مفيش سجل».
    per_day = _day_rows(data, days)

    # الضباط اللي كانوا على القوة في أي يوم من الشهر، بترتيب الرتبة
    seen, officers = set(), []
    for day in days:
        for officer in officers_on(data, day):
            if officer["id"] in seen:
                continue
            seen.add(officer["id"])
            officers.append(officer)

    def _flat(info, day):
        return {**info, "day": day, "services": [], "note": "",
                "group": None, "bucket": None, "taqseera": False, "leave": None}

    rows = []
    last_recorded = max(recorded) if recorded else None
    from .day_status import today_iso
    today = today_iso()
    for officer in officers:
        cells = []
        for day in days:
            row = per_day[day].get(officer["id"])
            if not row:
                cells.append(_flat(OFF_FORCE, day))
                continue
            # في يوم من غير يومية، «صافي» معناها إننا مانعرفش حاجة عنه —
            # مش إنه كان بالإدارة. أما الراحة والفرقة فسجلات بمدى تواريخ
            # وبتفضل صحيحة سواء اتعملت يومية أو لأ.
            # ولا يوم لسه ما جاش: خانة مسجّلة مقدّمًا (صف أو اتنين) ما تخليش كل الضباط «عمل بالإدارة»
            if (day not in recorded or day > today) and row["group"] == "صافي":
                cells.append(_flat(NO_RECORD, day))
                continue
            cells.append(_cell(row, day))
        counted = [c for c in cells if c["family"] in FAMILIES]
        last = per_day.get(last_recorded, {}).get(officer["id"]) or {}
        rows.append({
            "id": officer["id"],
            "name": officer.get("name", ""),
            "role": last.get("role") or officer.get("role", ""),
            "post": last.get("post") or officer.get("post", ""),
            "cells": cells,
            "tally": _tally(counted),
        })

    # إجمالي كل يوم: القوة والموجود والخارج — ده اللي الدفتر بيتسأل عنه
    totals = []
    for i, day in enumerate(days):
        column = [r["cells"][i] for r in rows]
        on_force = [c for c in column if c["family"] in FAMILIES]
        totals.append({
            "day": day,
            "recorded": day in recorded,
            "force": len(on_force),
            "working": sum(1 for c in on_force if c["family"] == "عمل"),
            "resting": sum(1 for c in on_force if c["family"] == "راحة"),
            "on_leave": sum(1 for c in on_force if c["family"] == "إجازة"),
            "away": sum(1 for c in on_force if c["family"] == "خارج"),
        })

    return {"year": year, "month": month, "days": days, "rows": rows,
            "totals": totals, "legend": legend(),
            "recorded_days": sorted(recorded)}


def officer_register(data, officer_id, days=None):
    """صفحة ضابط واحد: كل يوم مسجّل في الأرشيف + الحصر الكامل."""
    if days is None:
        from .store import recorded_days
        days = recorded_days(data)
    else:
        days = sorted(days)

    # صف الضابط ده بس في كل يوم — مش يومية القوة كلها. الأيام اللي مش
    # متحمّلة (المسار بيحمّل الأيام المذكور فيها الضابط بس، من فهرس الأيام)
    # مافيهاش تكليف ولا حالة ليه، فبتتقري فاضية بدل حراسة النطاق؛ والراحة
    # والفرقة والقيادة من core.json زي ما هي.
    from .repo import PeopleRepo
    view = {**data,
            "day_assignments": dict(dict.items(data.get("day_assignments") or {})),
            "day_officers": dict(dict.items(data.get("day_officers") or {}))}
    officer = next((o for o in PeopleRepo(data).raw_all("officers")
                    if o.get("id") == officer_id), None)
    catalog = courses_by_id(data)

    from .day_status import today_iso
    today = today_iso()
    person = None
    cells = []
    for day in days:
        if officer is None or (officer.get("join_date") or "") > day or (
                (officer.get("leave_date") or "") and day > officer["leave_date"]):
            continue                      # مكانش على القوة — مالوش سطر في دفتره
        row = officer_row(view, day, officer, catalog)
        person = row
        if day > today and row["group"] == "صافي":
            continue                      # يوم لسه ما جاش ومالوش فيه خدمة — مش «عمل بالإدارة»
        cells.append(_cell(row, day))

    months = {}
    for cell in cells:
        key = cell["day"][:7]
        months.setdefault(key, []).append(cell)

    return {
        "officer": {"id": officer_id,
                    "name": (person or {}).get("name", ""),
                    "role": (person or {}).get("role", ""),
                    "post": (person or {}).get("post", ""),
                    "section": (person or {}).get("section", "")},
        "cells": cells,
        "tally": _tally(cells),
        "months": [{"month": m, "tally": _tally(c), "cells": c}
                   for m, c in sorted(months.items())],
        "legend": legend(),
    }

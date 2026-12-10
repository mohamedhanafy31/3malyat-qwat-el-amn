"""تحميل البيانات — كل صفحة بتطلب شريحتها بس، مش الداتا كلها.

قبل كده كان في نداء واحد `/api/data` بيرجّع 225 كيلوبايت (كل الضباط
والأفراد والراحات) في كل تحميل صفحة وكل ريفرش — حتى لو الصفحة محتاجة
حاجة صغيرة منهم. دلوقتي كل صفحة ليها bootstrap مخصوص.
"""
from datetime import date, timedelta

from flask import Blueprint, jsonify

from .. import changes as changes_lib, clock, confirm as confirm_lib, day_status, rest_suspension
from ..assignments import officer_statuses
from ..board import BOARD_ORDER
from ..constants import (
    COMMAND_ROLES, GROUP_ROLES, LEAVE_FORM_TYPES, OFFICER_SECTIONS, REST_DURATIONS,
    REST_SYSTEMS, SERVICE_DOCUMENTS, SERVICE_KINDS, SERVICE_SECTIONS, SHIFTS,
    TAQSEERA_NOTICE_DAYS, WEEKDAYS,
)
from ..leaves import history_rows, monthly_roster, weekly_roster
from ..rest_status import officer_status, taqseera_alerts
from ..repo import Repos
from ..store import ALL_DAYS, load_data
from ..status_periods import duration as status_duration
from ..weekly_rest import log_window, virtual_rows
from ..upcoming import build as build_upcoming
from ..auth import can

from .system_settings import public_settings

bp = Blueprint("meta", __name__)


def _meta(data):
    return {
        "service_kinds": SERVICE_KINDS,
        "shifts": SHIFTS,
        "rest_systems": REST_SYSTEMS,
        "weekdays": WEEKDAYS,
        "leave_types": LEAVE_FORM_TYPES,
        "rest_durations": REST_DURATIONS,
        "taqseera_notice_days": TAQSEERA_NOTICE_DAYS,
        "board_sections": BOARD_ORDER,
        "service_sections": SERVICE_SECTIONS,
        "service_documents": SERVICE_DOCUMENTS,
        "officer_statuses": officer_statuses(data),
        "officer_sections": _officer_sections(data),
        "command_roles": COMMAND_ROLES,
        "command": Repos(data).config.command(),
        "group_roles": GROUP_ROLES,
        "command_groups": Repos(data).config.groups(),
        "rest_suspension": rest_suspension.summary(data),
        "today": date.today().isoformat(),
        "settings": public_settings(),
    }


def _slim(people, rest=False):
    """أقل حاجة لازمة لعرض اسم شخص أو اختياره من قايمة. rest=True بتضيف
    نظام الراحة كمان — نموذج تسجيل الراحة بيستخدمه عشان يملا اليوم
    والمدة القياسية تلقائيًا."""
    out = []
    for p in people:
        slim = {"id": p.id, "name": p.name, "role": p.role}
        if rest:
            slim["rest_system"] = getattr(p, "rest_system", "")
            slim["rest_day"] = getattr(p, "rest_day", "")
        out.append(slim)
    return out


def _officers_with_status(data, today):
    from ..departments import compose_post, derived_roles

    rows = []
    # `today` هنا date؛ دوال الأقسام والقيادة بتقارن بنصوص ISO
    today_iso = today.isoformat() if hasattr(today, "isoformat") else str(today)
    for o in Repos(data).people.active("officers"):
        item = o.as_dict()
        roles = derived_roles(data, item["id"], today_iso)
        rows.append({
            **item,
            "status_today": officer_status(data, item, today),
            "structural_roles": roles,
            # العمل المسند كما يظهر النهاردة: أدوار الأقسام التلقائية + النص الحر
            "post_display": compose_post(data, item["id"], item.get("post", ""), today_iso),
        })
    return rows


def _officer_sections(data):
    """الأقسام الرسمية بالإضافة لأي قسم حر سبق استخدامه."""
    seen = list(OFFICER_SECTIONS)
    for person_obj in Repos(data).people.all("officers"):
        person = person_obj.as_dict()
        values = [person.get("section", "")]
        values += [h.get("section", "") for h in (person.get("history") or [])]
        for value in values:
            value = str(value or "").strip()
            if value and value not in seen:
                seen.append(value)
    return seen


def _counts(data):
    repos = Repos(data)
    return {
        "officers": len(repos.people.bucket("officers", "active")),
        "personnel": len(repos.people.bucket("personnel", "active")),
        "leaves": repos.leaves.count(),
        "courses": repos.courses.count(),
    }


def _days_payload(data, meta):
    """أساس مشترك لصفحات التشغيل اليومي: الأيام المتاحة + الأعداد بس —
    بلا مؤشر ضباط/أفراد ولا كتالوج خدمات لو الصفحة مش فعلًا محتاجاهم."""
    return {"meta": meta, "days": Repos(data).days.assignment_dates(),
            "counts": _counts(data)}


@bp.get("/api/bootstrap/<page>")
def bootstrap(page):
    """بيرجّع بالظبط اللي الصفحة دي محتاجاه، ولا حاجة زيادة."""
    today = date.today()
    # الرئيسية وصفحة الضباط بيقروا حالة النهاردة وبكرة (التنبيهات، القادم،
    # تأكيد اليومية)؛ باقي الصفحات القوة + قايمة الأيام (من الفهرس) بس.
    scope = ()
    if page in ("dashboard", "officers"):
        scope = {today.isoformat(), (today + timedelta(days=1)).isoformat(),
                 day_status.today_iso()}
    elif page == "leaves":
        # أعلام الفتح/القفل والتسجيل التلقائي لأيام النافذة القادمة
        scope = set(log_window(day_status.today_iso()))
    elif page == "outsiders":
        scope = ALL_DAYS
    data = load_data(scope)
    meta = _meta(data)

    if page == "dashboard":
        officers = Repos(data).people.active("officers")
        on_rest = sum(1 for o in officers
                      if officer_status(data, o.as_dict(), today)["state"] == "resting")
        alerts = taqseera_alerts(data, today)
        # «مهام اليوم» في الرئيسية: حالة تأكيد اليومية وآخر التغييرات — نفس
        # المصادر اللي صفحتي اليومية وسجل التغييرات بيقروا منها
        payload = {"meta": meta, "alerts": alerts, "upcoming": build_upcoming(data, today),
                        "clock_warning": clock.check(today),
                        "confirm": confirm_lib.state_of(data, today.isoformat()),
                        "counts": {
                            **_counts(data),
                            "on_rest": on_rest,
                            "taqseera": len(alerts),
                        }}
        payload["recent_changes"] = changes_lib.recent(data, limit=5)
        return jsonify(payload)

    if page == "officers":
        return jsonify({
            "meta": meta,
            "officers": {"active": _officers_with_status(data, today),
                          "archive": Repos(data).people.bucket("officers", "archive")},
            "command": Repos(data).config.command(),
            "command_groups": Repos(data).config.groups(),
            "alerts": taqseera_alerts(data, today),
            "counts": _counts(data),
        })

    if page == "personnel":
        repos = Repos(data)
        return jsonify({"meta": meta,
                        "personnel": {
                            "active": repos.people.bucket("personnel", "active"),
                            "archive": repos.people.bucket("personnel", "archive")},
                        "counts": _counts(data)})

    if page in ("target_commanders", "departments"):
        # الكشف نفسه مؤرخ ويأتي من API مستقل؛ bootstrap للقائمة فقط.
        return jsonify({"meta": meta, "counts": _counts(data)})

    if page in ("duty", "register"):
        # الاتنين محتاجين قايمة الأيام بس (لتحديد آخر يوم افتراضي) — لا
        # كتالوج خدمات ولا مؤشر ضباط/أفراد، بيوصلهم كل حاجة جاهزة من
        # /api/duty و/api/register نفسهم.
        return jsonify(_days_payload(data, meta))

    if page == "courses":
        payload = _days_payload(data, meta)
        # كل اللي كانوا على القوة في أي وقت — عشان الضابط المتأرشف يبان
        # في قايمة الالتحاق لو ليه فرقة مسجّلة قبل كده
        payload["officer_index"] = _slim(Repos(data).people.all("officers"))
        return jsonify(payload)

    if page == "board":
        # مفيش officer_index/personnel_index هنا — مين ينفع يتكلّف في خانة
        # بيتحدد **لليوم المفتوح بالظبط**، فقايمة الاختيار بتيجي من
        # `build_board()` نفسها (`roster`) مش من بيانات ثابتة هنا.
        return jsonify(_days_payload(data, meta))

    if page == "counts":
        return jsonify(_days_payload(data, meta))

    if page == "afraad":
        return jsonify(_days_payload(data, meta))

    if page == "changes":
        return jsonify({"meta": meta, "counts": _counts(data)})

    if page == "missions":
        return jsonify(_days_payload(data, meta))

    if page in ("vehicles", "drivers"):
        return jsonify({"meta": meta, "counts": _counts(data)})

    if page == "campaign":
        return jsonify(_days_payload(data, meta))

    if page == "leaves":
        today_str = day_status.today_iso()
        repos = Repos(data)
        people = _slim(repos.people.active("officers")
                       + repos.people.active("personnel"), rest=True)
        known = {p["id"] for p in people}
        # أي شخص متأرشف لسه ليه سجل راحة لازم اسمه يبان في القايمة
        people += _slim([p for cat in ("officers", "personnel")
                         for p in repos.people.archived(cat)
                         if p.id not in known and repos.leaves.of_person(p.id)])
        # الضباط المتأرشفين لازم يكونوا في القايمة دي: 73 من الـ280 راحة
        # بتاعة ضباط خرجوا من القوة، وفلتر «ضباط/أفراد» في الصفحة بيتقاس
        # عليها — من غيرهم كانوا بيتحسبوا أفراد وهم ضباط.
        officer_ids = [o.id for o in repos.people.all("officers")]
        # الراحة الأسبوعية الثابتة بتتسجّل أول ما اليوم يتفتح، فالجاية لسه
        # ماتسجّلتش وهي ظاهرة في اليوميات — نضيفها هنا للعرض بس.
        leaves = repos.leaves.rows_with_names() + virtual_rows(data, today_str)
        return jsonify({"meta": meta, "leaves": leaves, "people": people,
                        "leave_history": history_rows(data),
                        "officer_ids": officer_ids,
                        "counts": _counts(data)})

    if page == "outsiders":
        repos = Repos(data)
        people = {person.id: person.as_dict() for category in ("officers", "personnel")
                  for person in repos.people.all(category)}
        officer_ids = {person.id for person in repos.people.all("officers")}
        status_period_rows = repos.status_periods.all_rows()
        rows = []
        for period in status_period_rows:
            person = people.get(period.get("officer_id"), {})
            period_duration = status_duration(period, day_status.today_iso())
            if period_duration is None and period.get("start"):
                try:
                    last = period.get("end") or day_status.today_iso()
                    days = max(0, (date.fromisoformat(last)
                                   - date.fromisoformat(period["start"])).days + 1)
                    period_duration = {"text": f"{days} يوم", "days": days,
                                       "hours": 0, "minutes": 0, "precision": "days"}
                except ValueError:
                    period_duration = None
            rows.append({**period, "person_id": period.get("officer_id"),
                         "name": person.get("name", ""), "role": person.get("role", ""),
                         "category": "ضابط", "record_kind": "status",
                         "open_ended": not bool(period.get("end")),
                         "duration": period_duration})
        # Preserve historical statuses written directly into day files. Merge
        # consecutive day-only records into a single date span; no time is
        # inferred for these legacy rows.
        daily = {}
        for day in repos.days.dates():
            for person_id, state_model in repos.days.officer_states(day).items():
                state = state_model.as_dict()
                status = str(state.get("status") or "")
                if status not in ("غياب", "مرضي"):
                    continue
                if any(period.get("officer_id") == person_id and period.get("status") == status
                       and period.get("start", "") <= day
                       and (not period.get("end") or day <= period["end"])
                       for period in status_period_rows):
                    continue
                daily.setdefault((person_id, status), []).append((day, state))
        for (person_id, status), entries in daily.items():
            person = people.get(person_id, {})
            entries.sort(key=lambda item: item[0])
            groups = []
            for day, state in entries:
                if groups and (date.fromisoformat(day) - date.fromisoformat(groups[-1]["end"])).days == 1:
                    groups[-1]["end"] = day
                    if state.get("note"):
                        groups[-1]["note"] = state["note"]
                else:
                    groups.append({"start": day, "end": day, "note": state.get("note", "")})
            for group in groups:
                days = (date.fromisoformat(group["end"]) - date.fromisoformat(group["start"])).days + 1
                rows.append({**group, "id": f"day:{person_id}:{status}:{group['start']}",
                             "person_id": person_id, "name": person.get("name", ""),
                             "role": person.get("role", ""), "category": "ضابط",
                             "status": status, "record_kind": "daily_status", "open_ended": False,
                             "duration": {"text": f"{days} يوم (التوقيت غير مسجل)",
                                          "days": days, "hours": 0, "minutes": 0,
                                          "precision": "days"}})
        for leave in repos.leaves.rows_with_names():
            try:
                days = (date.fromisoformat(leave["end"]) - date.fromisoformat(leave["start"])).days + 1
            except (KeyError, ValueError):
                days = 0
            person = people.get(leave.get("person_id"), {})
            rows.append({**leave, "status": leave.get("type", "راحة"),
                         "name": leave.get("name") or person.get("name", ""),
                         "role": person.get("role", ""), "category": "ضابط" if leave.get("person_id") in officer_ids else "فرد",
                         "record_kind": "leave", "open_ended": False,
                         "duration": {"text": f"{days} يوم", "days": days, "hours": 0,
                                      "minutes": 0, "precision": "days"}})
        course_catalog = {course.id: course.as_dict() for course in repos.courses.all()}
        for term_model in repos.terms.all():
            term = term_model.as_dict()
            course = course_catalog.get(term.get("course_id"), {})
            person = people.get(term.get("officer_id"), {})
            start, end = term.get("start", ""), term.get("end", "")
            try:
                days = ((date.fromisoformat(end) - date.fromisoformat(start)).days + 1
                        if start and end else 0)
            except ValueError:
                days = 0
            detail_parts = [course.get("place"), term.get("note")]
            rows.append({**term, "person_id": term.get("officer_id"),
                         "name": person.get("name", ""), "role": person.get("role", ""),
                         "category": "ضابط", "status": "فرقة",
                         "title": course.get("name", ""),
                         "details": " — ".join(part for part in detail_parts if part),
                         "record_kind": "course", "open_ended": False,
                         "duration": {"text": f"{days} يوم" if days else "غير محددة",
                                      "days": days, "hours": 0, "minutes": 0,
                                      "precision": "days" if days else "unknown"}})
        return jsonify({"meta": meta, "outsiders": sorted(rows,
                        key=lambda row: (row.get("start", ""), row.get("name", "")), reverse=True),
                        "counts": _counts(data)})

    if page == "leaves_stats":
        # صفحة الإحصائيات محتاجة meta + counts فقط — الداتا بتيجي من /api/leaves/stats
        return jsonify({"meta": meta, "counts": _counts(data)})

    if page in ("duty_stats", "activity_stats"):
        # صفحات الإحصاء دي محتاجة meta + counts فقط؛ بيانات الرسم من API مستقل.
        return jsonify({"meta": meta, "counts": _counts(data)})

    if page == "service_catalog":
        # زي leaves_stats بالظبط — الداتا بتيجي من /api/service-catalog
        return jsonify({"meta": meta, "counts": _counts(data)})

    if page == "officer_log":
        # قايمة الضباط لاختيار مين تعرض سجله — الضباط الحاليين بس (على
        # عكس courses/missions اللي محتاجين المتأرشفين كمان لسجل قديم
        # ليهم)، عشان القايمة ما تتزحلقش بأسماء خرجوا من القوة من زمان.
        payload = {"meta": meta, "counts": _counts(data)}
        payload["officer_index"] = _slim(Repos(data).people.active("officers"))
        return jsonify(payload)

    if page == "daily_print":
        return jsonify({"meta": meta, "counts": _counts(data)})

    if page == "rest_suspension":
        # الأوامر نفسها بتيجي من /api/rest-suspensions — هنا meta بس
        return jsonify({"meta": meta, "counts": _counts(data)})

    if page == "leaves_monthly":
        # الاسم "roster" مقصود مش "officers" — core.js's paintNavCounts()
        # بتفترض إن أي مفتاح "officers" شكله {active, archive} زي صفحة
        # الضباط، ومش قايمة مسطّحة زي الكشف ده.
        weekly_today = date.fromisoformat(day_status.today_iso())
        return jsonify({"meta": meta, "roster": monthly_roster(data, today),
                        "weekly_roster": weekly_roster(data, weekly_today),
                        "counts": _counts(data)})

    return jsonify({"error": "صفحة غير معروفة."}), 404



@bp.get("/api/data")
def get_data():
    """النداء الشامل القديم — متسيب للتوافق وللسكربتات، والصفحات بقت
    بتستخدم /api/bootstrap/<page> بدله.

    تصدير شامل صريح: الأقسام اليومية غير التكليفات/الحالات بترجع لكل
    الأيام، فالنداء ده بيقرا الأرشيف كله (`ALL_DAYS`) عن قصد."""
    data = load_data(ALL_DAYS)
    repos = Repos(data)
    # نسخة جديدة بدل ما يعدّل اللقطة المحمّلة في مكانها. اليوميات بتتشال
    # وبيتحط مكانها قايمة التواريخ بس — ده كان الغرض من النداء ده أصلًا.
    excluded = ["day_assignments", "day_officers"]
    payload = repos.snapshot(exclude=tuple(excluded))
    payload["days"] = repos.days.assignment_dates()
    # القوة بترجع بالشكل المتداخل القديم (`{active, archive}`) رغم إنها
    # بقت متخزّنة قايمة واحدة. ده **مش** تناقض: النداء ده متسيب صراحةً
    # للتوافق مع السكربتات، وعقد الواجهة مالوش علاقة بشكل التخزين.
    for cat in ("officers", "personnel"):
        payload[cat] = {"active": repos.people.bucket(cat, "active"),
                        "archive": repos.people.bucket(cat, "archive")}
    payload["meta"] = _meta(data)
    return jsonify(payload)

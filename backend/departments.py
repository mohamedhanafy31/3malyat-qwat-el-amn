"""إدارة الأقسام والمناصب التنظيمية المؤرَّخة.

الأقسام وتعييناتها (رئيس قسم + أعضاء) تسري من تاريخ محدد دون المساس
بتصنيف «القسم» الديناميكي للضابط (القوة/الحراسات المشددة/الخوارج) ودون
تعديل بيانات الضباط السابقة.
"""
import re
from datetime import date, timedelta

from . import changes
from .constants import COMMAND_ROLES, SECTION_FORCE
from .dated import (
    active_departments_on, command_on, departments_on, dept_role_labels, groups_on,
    record_departments_change,
)
from .people import effective, record_change
from .text import norm
from .repo import PeopleRepo
from .store import revision

_POST_TYPOS = {
    "الانشاءات": "الإنشاءات",
    "الاسلحه والذخيره": "الأسلحة والذخيرة",
    "الأسلحة و الذخيرة": "الأسلحة والذخيرة",
    "السلاح و االعهدة": "السلاح والعهدة",
    "العمليات وشئون ضباط": "العمليات وشئون الضباط",
    "العمليات وشئون الضباط بالإدارة": "العمليات وشئون الضباط",
    "الامـن والتحريات": "الأمن والتحريات",
    "الامن والتحريات": "الأمن والتحريات",
}


def _norm_dept_name(name):
    text = re.sub(r"\s+", " ", str(name or "").strip())
    if text.startswith("قسم "):
        body = text[4:].strip()
        body = _POST_TYPOS.get(body, body)
        return f"قسم {body}" if body else ""
    return _POST_TYPOS.get(text, text)


def _dept_key(name):
    return re.sub(r"\s+", " ", str(name or "").strip()).replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه")


def _officer_label(data, officer_id):
    for person in data.get("officers") or []:
        if isinstance(person, dict) and person.get("id") == officer_id:
            return person.get("name") or officer_id
    return officer_id


def _off_force_reason(data, officer_id, day):
    """سبب عدم وجود الضابط على القوة في اليوم — يتكتب في رسالة الخطأ للتشخيص."""
    person = next((p for p in data.get("officers") or []
                   if isinstance(p, dict) and p.get("id") == officer_id), None)
    if person is None:
        return f"المعرّف {officer_id} غير موجود في بيانات الضباط"
    join, leave = person.get("join_date") or "", person.get("leave_date") or ""
    if join and join > day:
        return f"تاريخ انضمامه {join} بعد تاريخ السريان"
    if leave and day > leave:
        return f"تاريخ خروجه {leave} قبل تاريخ السريان"
    return f"المعرّف {officer_id}"


def derived_roles(data, officer_id, day):
    """المناصب الهيكلية المستنتجة للضابط في يوم محدد (قيادة + أقسام)."""
    roles = []
    cmd = command_on(data, day)
    for role in COMMAND_ROLES:
        if cmd.get(role) == officer_id:
            roles.append(role)
    for dept in active_departments_on(data, day):
        head_label, member_label = dept_role_labels(dept["name"])
        if dept.get("head_id") == officer_id:
            roles.append(head_label)
        elif officer_id in (dept.get("member_ids") or []):
            roles.append(member_label)
    return roles


# ---------------------------------------------------------------------------
# «العمل المسند» = أدوار هيكلية تلقائية (قيادة/أقسام) + نص حر يكتبه المشغّل.
# الأدوار التلقائية تتحدّث وحدها لما الأقسام أو القيادة تتغيّر، والنص الحر
# (وأي «قائد هدف ...») بيفضل زي ما هو. كل الكود اللي بيقرا `post` (التصدير،
# التوقيعات، اليومية التفصيلية) بيشوف النص المركّب نفسه.
# ---------------------------------------------------------------------------

_ROLE_PART = re.compile(r"^(رئيس|ضابط)\s+(?:ب)?(قسم\s+.+)$")


def _key(text):
    """مفتاح مقارنة للمنصب: يوحّد الهمزات والتاء وأخطاء الإملاء المعروفة في
    أسماء الأقسام («العمليات وشئون ضباط» = «العمليات وشئون الضباط»)."""
    text = re.sub(r"\s+", " ", str(text or "").strip())
    match = _ROLE_PART.match(text)
    if match:
        prefix = "رئيس " if match.group(1) == "رئيس" else "ضابط ب"
        text = prefix + _norm_dept_name(match.group(2))
    return norm(text).replace(" ", "")


def split_post(post):
    return [part.strip() for part in re.split(r"\s*\+\s*", str(post or "")) if part.strip()]


# «رئيس قسم الحراسات المشددة» هو منصب مشرف الأهداف (قائد الهدف الأول) وبتتحكم
# فيه صفحة إدارة الأهداف. الأهداف والحراسات المشددة مالهمش علاقة بالأقسام،
# فصفحة الأقسام ما بتلمسش النص ده ولا بتمسحه من أي ضابط.
_TARGETS_SUPERVISOR_POST = "رئيس قسم الحراسات المشددة"


def _structural_keys(data):
    """كل صيغ المناصب الهيكلية المعروفة (أي قسم ظهر يومًا + القيادة)."""
    keys = {_key(role) for role in COMMAND_ROLES}
    for entry in data.get("department_history") or []:
        if not isinstance(entry, dict):
            continue
        for item in entry.get("departments") or []:
            name = str((item or {}).get("name") or "").strip() if isinstance(item, dict) else ""
            if name:
                keys.update(_key(label) for label in dept_role_labels(name))
    keys.discard(_key(_TARGETS_SUPERVISOR_POST))
    return keys


def free_post_parts(data, post):
    """أجزاء المنصب غير الهيكلية: النص الحر + قيادة الأهداف."""
    structural = _structural_keys(data)
    return [part for part in split_post(post) if _key(part) not in structural]


def compose_post(data, officer_id, post, day):
    """الأدوار الهيكلية للضابط في اليوم ثم النص الحر (من غير تكرار)."""
    out, seen = [], set()
    for part in [*derived_roles(data, officer_id, day), *free_post_parts(data, post)]:
        key = _key(part)
        if key not in seen:
            seen.add(key)
            out.append(part)
    return " + ".join(out)


def sync_posts(data, from_day):
    """يكتب «العمل المسند» المركّب في بيانات الضباط من `from_day` فصاعدًا.

    بيتنادى بعد حفظ الأقسام أو تغيير القيادة. بيمشي على تاريخ السريان نفسه
    وعلى أي تسجيل أقسام/قيادة لاحق له، فالأيام المجدولة مقدّمًا تفضل متسقة.
    بيرجّع قايمة التغييرات للسجل.
    """
    days = {from_day}
    days.update(e.get("from") for e in data.get("department_history") or []
                if isinstance(e, dict) and (e.get("from") or "") > from_day)
    days.update(e.get("from") for e in data.get("command_history") or []
                if isinstance(e, dict) and (e.get("from") or "") > from_day)
    repo = PeopleRepo(data)
    changed = []
    for day in sorted(d for d in days if d):
        for person in repo.raw_on_force(day, "officers"):
            current = effective(person, day).get("post", "")
            wanted = compose_post(data, person["id"], current, day)
            if wanted != current:
                record_change(person, day, {"post": wanted})
                changed.append({"id": person["id"], "name": person.get("name", ""),
                                "day": day, "before": current, "after": wanted})
    return changed


def _officer_brief(person, day):
    state = effective(person, day)
    return {
        "id": person["id"],
        "name": person.get("name", ""),
        "short_name": person.get("short_name", ""),
        "role": state.get("role", ""),
        "post": state.get("post", ""),
        "section": state.get("section", "") or SECTION_FORCE,
    }


def proposed_departments(data, day):
    """مقترح مبدئي غير محفوظ من مسميات العمل الحالية للضباط على القوة."""
    repo = PeopleRepo(data)
    by_key = {}
    order = []
    for person in repo.raw_on_force(day, "officers"):
        post = effective(person, day).get("post", "")
        if not post:
            continue
        for raw_part in str(post).split("+"):
            part = re.sub(r"\s+", " ", raw_part).strip()
            if not part:
                continue
            head_match = re.match(r"^رئيس\s+(قسم\s+.+)$", part)
            member_match = re.match(r"^ضابط\s+(?:ب)?(قسم\s+.+)$", part)
            if not head_match and not member_match:
                continue
            raw_dept = (head_match or member_match).group(1)
            dept_name = _norm_dept_name(raw_dept)
            if not dept_name:
                continue
            key = _dept_key(dept_name)
            entry = by_key.get(key)
            if entry is None:
                entry = {
                    "id": "",
                    "name": dept_name,
                    "head_id": None,
                    "member_ids": [],
                    "retired": False,
                    "proposed": True,
                }
                by_key[key] = entry
                order.append(key)
            if head_match and not entry["head_id"]:
                entry["head_id"] = person["id"]
            elif member_match and person["id"] != entry["head_id"] and person["id"] not in entry["member_ids"]:
                entry["member_ids"].append(person["id"])
    return [by_key[k] for k in order]


def _next_dept_id(data, existing_ids):
    seen = set(existing_ids)
    for entry in data.get("department_history") or []:
        for item in (entry.get("departments") or []) if isinstance(entry, dict) else []:
            if isinstance(item, dict) and item.get("id"):
                seen.add(str(item["id"]))
    max_num = 0
    for dept_id in seen:
        m = re.match(r"^DEPT-(\d+)$", str(dept_id))
        if m:
            max_num = max(max_num, int(m.group(1)))
    seq = data.setdefault("id_seq", {})
    next_num = max(max_num, int(seq.get("departments") or 0)) + 1
    seq["departments"] = next_num
    return f"DEPT-{next_num:03d}"


def _enrich_departments(items, by_id, day):
    enriched = []
    for item in items:
        head_id = item.get("head_id")
        member_ids = [mid for mid in (item.get("member_ids") or []) if mid in by_id]
        head = _officer_brief(by_id[head_id], day) if head_id and head_id in by_id else None
        members = [_officer_brief(by_id[mid], day) for mid in member_ids]
        enriched.append({
            **item,
            "head": head,
            "members": members,
        })
    return enriched


def _department_births(data):
    first_seen = {}
    for entry in sorted((e for e in data.get("department_history") or [] if isinstance(e, dict)),
                        key=lambda e: e.get("from") or ""):
        for item in entry.get("departments") or []:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            birth = item.get("created_on") or (entry.get("from") if not item.get("retired") else "")
            if birth:
                first_seen.setdefault(str(item["id"]), birth)
    return first_seen


def view(data, day):
    """عرض دليل الأقسام والمناصب القيادية في تاريخ السريان."""
    repo = PeopleRepo(data)
    raw_officers = repo.raw_on_force(day, "officers")
    by_id = {person["id"]: person for person in repo.raw_all("officers")}
    officers = [_officer_brief(person, day) for person in raw_officers]
    saved = departments_on(data, day)
    first_seen = _department_births(data)
    has_history = bool(data.get("department_history"))
    proposals = [] if has_history else _enrich_departments(proposed_departments(data, day), by_id, day)
    return {
        "day": day,
        "departments": [{**item, "created_on": first_seen.get(item["id"], "")}
                        for item in _enrich_departments(saved, by_id, day)],
        "proposals": proposals,
        "has_saved_catalog": has_history,
        "officers": officers,
        "command": command_on(data, day),
        "command_groups": groups_on(data, day),
        "revision": revision(data, ()),
    }


def apply(data, day, raw_departments):
    """يحفظ دليل الأقسام وتعييناتها بتاريخ سريان؛ يرجع (payload, error)."""
    if not isinstance(raw_departments, list):
        return None, "بيانات الأقسام غير صحيحة."

    repo = PeopleRepo(data)
    officers = repo.raw_on_force(day, "officers")
    by_id = {person["id"]: person for person in officers}

    before = departments_on(data, day)
    before_by_id = {item["id"]: item for item in before}
    birth_by_id = _department_births(data)
    before_ids = {item["id"] for item in before if item.get("id")}
    known_ids = {
        str(item.get("id"))
        for entry in (data.get("department_history") or [])
        if isinstance(entry, dict)
        for item in (entry.get("departments") or [])
        if isinstance(item, dict) and item.get("id")
    }
    used_ids = set(known_ids)
    submitted_existing_ids = set()
    seen_active_names = set()
    normalized = []

    for raw in raw_departments:
        if not isinstance(raw, dict):
            return None, "صيغة أحد الأقسام غير صحيحة."
        name = re.sub(r"\s+", " ", str(raw.get("name") or "").strip())
        if not name:
            return None, "اسم القسم مطلوب."
        if len(name) > 80:
            return None, f"اسم القسم «{name[:20]}…» أطول من الحد المسموح (80 حرفًا)."
        retired = bool(raw.get("retired"))
        if not retired:
            name_key = _dept_key(name)
            if name_key in seen_active_names:
                return None, f"اسم القسم «{name}» مكرر بين الأقسام النشطة."
            seen_active_names.add(name_key)

        raw_id = raw.get("id")
        if raw_id is not None and not isinstance(raw_id, str):
            return None, "صيغة معرّف القسم غير صحيحة."
        dept_id = str(raw_id or "").strip()
        if dept_id:
            if dept_id in submitted_existing_ids:
                return None, f"معرّف القسم «{dept_id}» مكرر."
            if dept_id not in known_ids:
                return None, f"معرّف القسم «{dept_id}» غير معروف."
            submitted_existing_ids.add(dept_id)
        else:
            if retired:
                return None, "لا يمكن إضافة قسم جديد إلى الأرشيف مباشرة."
            dept_id = _next_dept_id(data, used_ids | {d["id"] for d in normalized})
        used_ids.add(dept_id)

        if retired:
            previous = before_by_id.get(dept_id)
            if previous is None:
                return None, "القسم المطلوب أرشفته غير موجود في الكشف الحالي."
            normalized.append({**previous, "retired": True,
                               "created_on": birth_by_id.get(dept_id, day)})
            continue

        head_id = str(raw.get("head_id") or "").strip() or None
        if head_id and head_id not in by_id:
            return None, (f"رئيس «{name}» ({_officer_label(data, head_id)}) ليس على القوة "
                          f"في تاريخ السريان {day} — {_off_force_reason(data, head_id, day)}؛ "
                          "اختر تاريخًا يكون فيه على القوة.")

        raw_members = raw.get("member_ids")
        if raw_members is None:
            raw_members = []
        if not isinstance(raw_members, list):
            return None, f"قائمة أعضاء «{name}» غير صحيحة."
        member_ids = []
        for raw_mid in raw_members:
            mid = str(raw_mid or "").strip()
            if not mid or mid in member_ids:
                continue
            if mid not in by_id:
                return None, (f"عضو «{name}» ({_officer_label(data, mid)}) ليس على القوة "
                              f"في تاريخ السريان {day} — {_off_force_reason(data, mid, day)}؛ "
                              "اختر تاريخًا يكون فيه على القوة.")
            if mid == head_id:
                return None, f"لا يمكن أن يكون الضابط رئيسًا وعضوًا في «{name}» معًا."
            member_ids.append(mid)

        normalized.append({
            "id": dept_id,
            "name": name,
            "head_id": head_id,
            "member_ids": member_ids,
            "retired": retired,
            "created_on": birth_by_id.get(dept_id, day),
        })

    if before_ids - submitted_existing_ids:
        return None, "لا يمكن حذف سجل القسم من الأرشيف؛ احذفه من الأقسام الحالية ليبقى تاريخه محفوظًا."

    record_departments_change(data, day, normalized)
    synced = sync_posts(data, day)
    after = departments_on(data, day)
    changed = before != after or bool(synced)
    if changed:
        changes.record(
            data, "departments", day, "update", before=before, after=after, day=day,
            text=f"تحديث الأقسام والمناصب الساري من {day} ({len([d for d in after if not d.get('retired')])} قسم نشط)"
                 f" — تحديث العمل المسند لـ {len({c['id'] for c in synced})} ضابط.",
        )
    payload = view(data, day)
    payload["changed"] = changed
    return payload, None


def leadership_report(data, dept_id, from_day, to_day):
    """تشغيل رئاسة قسم واحد لكل يوم في الفترة، بما فيها أيام غياب التغطية."""
    from .board import department_rows_for_day

    first = _department_births(data).get(dept_id)
    if not first:
        return None

    start = max(date.fromisoformat(from_day), date.fromisoformat(first))
    end = date.fromisoformat(to_day)
    rows = []
    current = start
    while current <= end:
        day = current.isoformat()
        row = next((r for r in department_rows_for_day(data, day) if r["id"] == dept_id), None)
        if row:
            rows.append({"day": day, **row})
        current += timedelta(days=1)
    return {"department_id": dept_id, "created_on": first, "from": from_day,
            "to": to_day, "rows": rows}

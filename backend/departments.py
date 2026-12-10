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
    active_departments_on, command_on, departments_on, groups_on,
    record_departments_change,
)
from .people import effective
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


def derived_roles(data, officer_id, day):
    """المناصب الهيكلية المستنتجة للضابط في يوم محدد (قيادة + أقسام)."""
    roles = []
    cmd = command_on(data, day)
    for role in COMMAND_ROLES:
        if cmd.get(role) == officer_id:
            roles.append(role)
    for dept in active_departments_on(data, day):
        name = dept["name"]
        if dept.get("head_id") == officer_id:
            roles.append(name if name.startswith("رئيس ") else f"رئيس {name}")
        elif officer_id in (dept.get("member_ids") or []):
            roles.append(f"ضابط ب{name}" if name.startswith("قسم") else f"ضابط بقسم {name}")
    return roles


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
            return None, "رئيس القسم المختار ليس على القوة في تاريخ السريان."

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
                return None, "أحد الأعضاء المختارين ليس على القوة في تاريخ السريان."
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
    after = departments_on(data, day)
    changed = before != after
    if changed:
        changes.record(
            data, "departments", day, "update", before=before, after=after, day=day,
            text=f"تحديث الأقسام والمناصب الساري من {day} ({len([d for d in after if not d.get('retired')])} قسم نشط).",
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

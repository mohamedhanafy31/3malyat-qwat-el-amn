"""اليومية التفصيلية (اللوحة) — **عرض محسوب** على نفس تكليفات اليوم.

التقسيمة الأصلية مأخوذة من الوورد بعد فحص 101 لوحة، وأُضيف لها قسم
«الصافي» ليفصل الضباط غير المسكّنين عن «عمل بالإدارة».

    1. الخدمات أساسية      خدمات   — الفترة بتتكتب جوّه الاسم («تدخل سريع صبح»)
    2. الخدمات الطارئة     خدمات   — أغلبها بدون ضابط: قوام أفراد ومجندين
    3. عمل بالإدارة        محسوب   — المدير/الوكيل + من يحدده المشغّل
    4. الصافي              محسوب   — ضباط القوة غير المسكّنين
    5. الأهداف             قايمة مغلقة — مشرف الأهداف + سبعة أهداف ثابتة، كل
                            واحد بقائده (من منصب الضابط) والمعيّن فيه فعليًا
    6. الراحات             محسوب
    7. التقصيرات           توافقي فقط؛ تظهر كعلامة + ت بجوار الضابط
    8. الخوارج             محسوب
    9. ضابط عظيم وأمن المعسكر الفرعي   كتلة ثابتة: صف صباحية + صف ليلية
   10. ضابط عظيم الإدارة               كتلة ثابتة
   11. ضابط الأمن بالإدارة             كتلة ثابتة

الكتل الثابتة (9-11) بتظهر بصفّيها دايمًا حتى لو شاغرة — الوورد بيطبع
الصفين في كل يوم، والخانة الفاضية معناها «محتاجة تكليف» مش «مش موجودة».
"""
from datetime import date

from . import day_status
from .assignments import (
    clean_periods, command_required, command_vacant, forget_seq_if_day_empty, label,
    officer_states, peek_day, period_label, set_periods, valid_periods,
)
from .checks import day_warnings
from .confirm import state_of as confirm_state
from .constants import (
    BOARD_ROTATIONS, ROLE_DIRECTOR, ROLE_DEPUTY, SECTION_ADMIN_WORK, SECTION_BASIC, SECTION_GREAT,
    SECTION_NET,
    SECTION_OCCASIONAL, SECTION_OUTSIDERS, SECTION_PRISON, SECTION_RESTS, SECTION_SECURITY,
    SECTION_SUBCAMP, SECTION_TAQSEERA, SECTION_TARGETS, SHIFTS, SUBCAMP_SERVICES,
    TARGET_NAMES, TARGETS_FIRST, ROLE_MEDICAL, ROLE_SEARCH, canonical_section_name,
)
from .duty import service_line, summarise
from .dated import active_departments_on, dept_role_labels, groups_on, targets_on
from .people import effective
from .rest_status import taqseera_alerts
from .text import norm

# ترتيب API القديم محفوظ للتوافق؛ ترتيب العرض الجديد موجود في layout_columns.
BOARD_ORDER = [
    SECTION_BASIC, SECTION_OCCASIONAL, SECTION_ADMIN_WORK, SECTION_NET, SECTION_TARGETS,
    SECTION_RESTS, SECTION_TAQSEERA, SECTION_OUTSIDERS,
    SECTION_SUBCAMP, SECTION_GREAT, SECTION_SECURITY,
]

# الأقسام اللي فيها خدمات مخزّنة (الباقي محسوب من حالة الضباط)
ASSIGNMENT_SECTIONS = [SECTION_BASIC, SECTION_OCCASIONAL, SECTION_TARGETS,
                       SECTION_PRISON, SECTION_SUBCAMP, SECTION_GREAT, SECTION_SECURITY]

# الكتل اللي ليها صفّان ثابتان (صباحية/ليلية) بيتطبعوا حتى لو فاضيين
FIXED_SLOT_SECTIONS = [SECTION_SUBCAMP, SECTION_GREAT, SECTION_SECURITY]

# الأقسام الحرة اللي المشغّل يضيف جواها خدمات من مودال الخانة العام. الأهداف
# والكتل الثابتة ليهم واجهاتهم المقفولة، والأقسام المحسوبة مالهاش صفوف خدمات
# محفوظة أصلًا؛ عشان كده ماينفعش يظهروا كاقتراح لإضافة خانة حرة.
FREE_SERVICE_SECTIONS = [SECTION_BASIC, SECTION_OCCASIONAL, SECTION_PRISON]
NON_FREE_SECTIONS = {
    SECTION_TARGETS, *FIXED_SLOT_SECTIONS,
    SECTION_ADMIN_WORK, SECTION_NET, SECTION_RESTS, SECTION_TAQSEERA, SECTION_OUTSIDERS,
}

# تعريف الخدمة اللي يتنقل بين الأيام. القائمون بها مستبعدين عمدًا: الأشخاص
# تكليف يومي، إنما الحقول دي هي قالب الخدمة نفسه.
SECTION_COPY_FIELDS = (
    "name", "kind", "section", "shift", "weapon", "time",
    "party", "conscripts", "conscript_count", "note", "counts_in_summary",
    "mission_transport", "officer_command_required", "personnel_command_required",
)
_SECTION_COPY_DEFAULTS = {
    "name": "", "kind": "", "section": "", "shift": "",
    "weapon": "", "time": "", "party": "", "conscripts": [], "conscript_count": 0,
    "note": "", "counts_in_summary": True, "mission_transport": False,
    "officer_command_required": False, "personnel_command_required": False,
}


def section_names(data):
    """اقتراحات أقسام الخدمات من كل الأيام المسجّلة.

    الرسمية الحرة ثابتة في الأول، وبعدها المخصّصة حسب أحدث يوم استُخدمت
    فيه. الأيام المحمّلة بتتقرا من ``day_assignments``، والباقي من فهرس
    أقسام اللوحة في المخزن — من غير تحميل الأرشيف.
    """
    from .store import board_section_days

    latest = {}
    first_seen = {}
    seen_seq = 0
    prison_seen = False
    for day, names in board_section_days(data):
        for raw_name in names:
            name = canonical_section_name(raw_name)
            if name == SECTION_PRISON and day >= "2026-09-26":
                prison_seen = True
            if not name or name in FREE_SERVICE_SECTIONS or name in NON_FREE_SECTIONS:
                continue
            if name not in first_seen:
                first_seen[name] = seen_seq
                seen_seq += 1
            if day > latest.get(name, ""):
                latest[name] = day

    custom = sorted(latest, key=lambda name: (latest[name], -first_seen[name]), reverse=True)
    # The prison block became an official suggestion only with the Word
    # template introduced on 26 Sep 2026; do not leak it into older boards.
    official = [SECTION_BASIC, SECTION_OCCASIONAL]
    if prison_seen:
        official.append(SECTION_PRISON)
    return [*official, *custom]


def _copyable_row(row):
    """نسخة JSON مستقلة من تعريف الخدمة، من غير أي شخص مكلّف عليها."""
    out = {"id": row.get("id")}
    for key in SECTION_COPY_FIELDS:
        value = row.get(key, _SECTION_COPY_DEFAULTS[key])
        if value is None:
            value = _SECTION_COPY_DEFAULTS[key]
        if key == "conscripts":
            value = [dict(item) for item in (value or []) if isinstance(item, dict)]
        out[key] = value
    return out


def section_source(board_sections, day, section):
    """يوم المصدر لقسم من [(يوم, أسماء أقسامه)]: الأسبق أولًا، وإلا أحدث يوم آخر."""
    section = str(section or "").strip()
    if not section or section in NON_FREE_SECTIONS:
        return None
    earlier_day = None
    other_day = None
    for candidate_day, names in board_sections:
        names = [canonical_section_name(value) for value in names]
        if candidate_day == day or section not in names:
            continue
        if candidate_day < day and (earlier_day is None or candidate_day > earlier_day):
            earlier_day = candidate_day
        if other_day is None or candidate_day > other_day:
            other_day = candidate_day
    return earlier_day or other_day


def section_history(data, day, section):
    """آخر يوم آخر فيه صفوف للقسم: الأسبق أولًا، وإلا أحدث يوم آخر."""
    from .store import board_section_days

    section = str(section or "").strip()
    if not section or section in NON_FREE_SECTIONS:
        return {"section": section, "source_day": None, "rows": []}

    source_day = section_source(board_section_days(data), day, section)
    by_day = data.get("day_assignments") or {}
    rows = [] if not source_day else [
        _copyable_row(row) for row in by_day[source_day]
        if str(row.get("section") or SECTION_OCCASIONAL).strip() == section
    ]
    return {"section": section, "source_day": source_day, "rows": rows}


def copy_section_rows(data, day, section, source_day, ids):
    """ينسخ تعريفات خدمات مختارة إلى يوم جديد، ويرجع (النتيجة، الخطأ، الحالة)."""
    from .assignments import blank, for_day, new_id

    section = str(section or "").strip()
    if not section:
        return None, "اسم القسم مطلوب.", 400
    if section in NON_FREE_SECTIONS:
        return None, f"لـ«{section}» واجهة مخصّصة، وليس قسم خدمات حرًا.", 400
    if source_day == day:
        return None, "يجب أن يختلف يوم المصدر عن يوم اللوحة.", 400
    if not isinstance(ids, list) or not ids:
        return None, "اختر خدمة واحدة على الأقل للنسخ.", 400
    if any(not isinstance(item, str) or not item.strip() for item in ids):
        return None, "معرّفات الخدمات غير صحيحة.", 400

    by_day = data.get("day_assignments") or {}
    if source_day not in by_day:
        return None, "يوم المصدر غير موجود.", 404

    wanted = list(dict.fromkeys(item.strip() for item in ids))
    source_rows = [row for row in by_day[source_day]
                   if str(row.get("section") or SECTION_OCCASIONAL).strip() == section
                   and row.get("id") in wanted]
    found = {row.get("id") for row in source_rows}
    missing = [item for item in wanted if item not in found]
    if missing:
        return None, "خدمة مختارة غير موجودة في يوم المصدر والقسم المحددين.", 404

    entries = for_day(data, day)
    existing = {
        (norm(row.get("name", "")), row.get("shift") or "")
        for row in entries if str(row.get("section") or SECTION_OCCASIONAL).strip() == section
    }
    added = []
    skipped = 0
    for source in source_rows:
        duplicate_key = (norm(source.get("name", "")), source.get("shift") or "")
        if duplicate_key in existing:
            skipped += 1
            continue
        row = blank(new_id(data, day, entries), source.get("name", ""), section)
        copied = _copyable_row(source)
        for key in SECTION_COPY_FIELDS:
            row[key] = copied[key]
        row["section"] = section
        entries.append(row)
        added.append(row)
        existing.add(duplicate_key)

    return {"added": len(added), "skipped": skipped, "rows": added}, None, None


def target_row_names(data=None, day=None):
    """كل أسماء صفوف الأهداف بترتيبها الثابت — «مشرف الأهداف» أولًا."""
    return targets_on(data, day) if data is not None and day else [TARGETS_FIRST, *TARGET_NAMES]


def _people_index(data):
    from .repo import PeopleRepo

    people = PeopleRepo(data)
    return {p["id"]: p for cat in ("officers", "personnel")
            for p in people.raw_all(cat)}


def _person(people, person_id, day, taqseera_ids=()):
    p = people.get(person_id)
    if not p:
        return {"id": person_id, "name": "", "role": "", "category": "", "missing": True}
    eff = effective(p, day)
    category = "personnel" if person_id.startswith("IND-") else "officers"
    return {"id": person_id, "name": p.get("name", ""), "role": eff["role"],
            "short_name": p.get("short_name", "") if category == "officers" else "",
            "category": category,
            "taqseera": category == "officers" and person_id in taqseera_ids}


def _roster(data, day):
    """الضباط والأفراد اللي كانوا على القوة في اليوم ده — نفس القيد اللي
    الحفظ بيفرضه على الضباط بالظبط (`assignments.clean_people` بينده
    `officers_on`)، عشان قايمة الاختيار في مودال الخانة تطابق اللي
    هيتقبل فعلًا. ضابط اتأرشف بعد اليوم ده بيفضل ظاهر — كان على القوة
    وقتها، وده اللي بيخلّي تعديل يوم قديم يشتغل.

    قبل كده مودال الخانة كان بيعرض **كل** ضابط اتسجّل في السيستم يومًا
    (بيانات ثابتة من `bootstrap`، مش محسوبة لليوم)، فأي ضابط خرج من
    القوة كان لسه ظاهر في قايمة الاختيار لأي يوم — حتى النهاردة.

    اللي عنده راحة/إجازة مسجّلة تغطي اليوم ده مش معروض هنا — مايتعيّنش
    خدمة جديدة وهو في الخوارج. لو كان معيّن فعلًا على خدمة قبل ما راحته
    تتسجّل، بيفضل ظاهر في مودال التعديل بتاعه بس (`withCurrent` في
    board.js)، مش في نتيجة البحث لتعيين جديد.
    """
    from .leaves import leave_on
    from .repo import PeopleRepo, Repos

    repo = PeopleRepo(data)
    groups = groups_on(data, day)
    hidden_ids = (set(groups.get(ROLE_MEDICAL) or [])
                  | set(groups.get(ROLE_SEARCH) or []))

    def slim(person):
        role = person.effective(day)["role"] if hasattr(person, "effective") else person.role
        category = "personnel" if person.id.startswith("IND-") else "officers"
        return {"id": person.id, "name": person.name, "role": role,
                "short_name": getattr(person, "short_name", "") if category == "officers" else "",
                "category": category}

    def not_on_leave(person):
        return not leave_on(data, person.id, day)

    return {"officers": [slim(o) for o in repo.on_force(day, "officers")
                         if o.id not in hidden_ids and not_on_leave(o)],
            "personnel": [slim(p) for p in repo.on_force(day, "personnel") if not_on_leave(p)]}


def _row(assignment, people, day, taqseera_ids=()):
    """صف واحد على اللوحة. الخانة الشاغرة (بلا ضباط) صف مشروع مش نقص —
    1,034 صف خدمات طارئة في الأرشيف قوامها أفراد ومجندين من غير ضابط."""
    officers = [_person(people, oid, day, taqseera_ids)
                for oid in assignment.get("officer_ids") or []]
    # هدف متغطي بضابطين بتقسيم زمني أو نصي: كل ضابط بيشيل وصف فترته
    # بترتيب الفترات، والباقي بيفضل زي ما هو.
    periods = valid_periods(assignment)
    if periods:
        by_id = {o["id"]: o for o in officers}
        officers = [{**by_id[p["officer_id"]], **{k: p[k] for k in ("until", "from", "label") if k in p},
                     "period_label": period_label(p)} for p in periods]
    personnel = [_person(people, pid, day, taqseera_ids)
                 for pid in assignment.get("personnel_ids") or []]
    return {
        "id": assignment["id"],
        "name": assignment.get("name", ""),
        "kind": assignment.get("kind", ""),
        "section": canonical_section_name(assignment.get("section", "")),
        "label": assignment.get("source_label") or label(
            assignment, with_shift=assignment.get("section") == SECTION_BASIC),
        "source_manning": assignment.get("source_manning", ""),
        "shift": assignment.get("shift", ""),
        "officers": officers,
        "periods": periods,
        "personnel": personnel,
        "conscripts": assignment.get("conscripts") or [],
        "conscript_count": int(assignment.get("conscript_count") or 0),
        "weapon": assignment.get("weapon", ""),
        "time": assignment.get("time", ""),
        "party": assignment.get("party", ""),
        "mission_transport": bool(assignment.get("mission_transport")),
        "note": assignment.get("note", ""),
        "pos": assignment.get("pos") if isinstance(assignment.get("pos"), int)
        and not isinstance(assignment.get("pos"), bool) else None,
        "vacant": not officers and not personnel,
        # رئاسة ضابط/فرد مطلوبة (صريحة، أو مستنتجة من الصفوف القديمة) وهل هي شاغرة
        "officer_command_required": command_required(assignment, "officer"),
        "personnel_command_required": command_required(assignment, "personnel"),
        "officer_command_vacant": command_vacant(assignment, "officer"),
        "personnel_command_vacant": command_vacant(assignment, "personnel"),
    }


def _hide_officers(row, hidden_ids):
    """نسخة عرض من الصف من غير ضباط البحث، مع إبقاء التكليف المخزّن زي ما هو."""
    if not hidden_ids:
        return row
    row["officers"] = [p for p in row.get("officers") or [] if p.get("id") not in hidden_ids]
    row["vacant"] = not row["officers"] and not row.get("personnel")
    row["officer_command_vacant"] = bool(row.get("officer_command_required")) and not row["officers"]
    return row


# البادئة اللي منصب قائد الهدف الثابت بيتكتب بيها دايمًا («قائد هدف سوميد»)
_COMMANDER_PREFIX = "قائد هدف"

# «مشرف الأهداف» صف مختلف عن باقي السبعة: مالوش منصب «قائد هدف مشرف
# الأهداف» أصلًا — المسئول عنه هو رئيس قسم الحراسات المشددة نفسه (كل
# الأهداف تبع الحراسات المشددة أصلًا)، فمنصبه مكتوب كامل من غير بادئة
# «قائد هدف».
_TARGETS_SUPERVISOR_POST = "رئيس قسم الحراسات المشددة"


def target_commander_post(name):
    """المنصب الرسمي الذي يجعل الضابط قائدًا لهذا الهدف."""
    return (_TARGETS_SUPERVISOR_POST if name == TARGETS_FIRST
            else f"{_COMMANDER_PREFIX} {str(name or '').strip()}")


def is_target_commander_post(value):
    """هل المنصب من مناصب قيادة الأهداف؟

    نقبل أي هدف تاريخي يبدأ بنفس البادئة، حتى يستطيع الحفظ إخلاء
    منصب هدف حُذف من القائمة المرجعية بدل أن يظل معلّقًا على الضابط.
    """
    post = norm(value)
    prefix = norm(_COMMANDER_PREFIX)
    return post == norm(_TARGETS_SUPERVISOR_POST) or post.startswith(prefix + " ")


def _officers_on_force(data, day):
    """الضباط اللي كانوا فعلًا على القوة في اليوم ده — مش أي ضابط اتسجّل
    يومًا في السيستم. قادة الأهداف بتتاخد من الضباط الحاليين بس، عشان
    ضابط اتأرشف زمان ومنصبه القديم لسه متسجّل بالصدفة زي «قائد هدف
    سوميد» ما يظهرش قائد لهدف هو مالوش أي علاقة بيه فعليًا النهاردة."""
    from .repo import PeopleRepo

    return PeopleRepo(data).raw_on_force(day, "officers")


def _target_commanders(officers, name, day):
    """قائد الهدف العام — خانة ثابتة، مش تكليف يومي. بتتحدد من منصب
    الضابط **الفعّال في اليوم ده** (`effective`) لا الحالي، عشان لوحة
    قديمة تفضل تطبع القائد اللي كان وقتها لو المنصب اتغيّر بعد كده.

    القائد ممكن يكون **مختلف** عن الضابط المعيّن بالهدف فعليًا النهاردة —
    الأرشيف فيه أيام كتير حد بيغطي هدف مش قائده الأصلي (يوم 2/6: هدف
    «أنابيب البترول» غطّاه قائد هدف «هلة المحجر»). الخانتين مقصود يتعرضوا
    منفصلين مش مدموجين.

    `officers` هنا الضباط اللي على القوة في اليوم ده بس (`_officers_on_force`)
    — مش كل ضابط اتسجّل في السيستم يومًا، عشان ضابط متأرشف قبل كده بكتير
    ما يظهرش قائد لهدف من غير علاقة فعلية باليوم ده.

    بترجّع قايمة — ممكن تطلع أكتر من واحد لو المنصب اتكرر بالغلط على
    ضابطين (الأرشيف فيه حالة كده لهدف «عيون موسي» ولرئيس قسم الحراسات
    المشددة نفسه)، وده بيتعرض زي ما هو بدل ما نختار واحد عشوائي ونخبي الغلط.
    """
    if name == TARGETS_FIRST:
        needle, prefix = norm(_TARGETS_SUPERVISOR_POST), ""
    else:
        needle, prefix = norm(name), norm(_COMMANDER_PREFIX)

    out = []
    for p in officers:
        post = norm(effective(p, day).get("post", ""))
        if post.startswith(prefix) and post[len(prefix):].strip() == needle:
            out.append({"id": p["id"], "name": p.get("name", ""),
                        "role": effective(p, day)["role"], "short_name": p.get("short_name", ""),
                        "category": "officers"})
    return out


def target_commanders_for_day(data, day):
    """قائمة الأهداف وقادتها الثابتين في يوم، بلا تكليفات اليوم."""
    officers = _officers_on_force(data, day)
    return [{"name": name, "post": target_commander_post(name),
             "commanders": _target_commanders(officers, name, day)}
            for name in target_row_names(data, day)]


def _blank_target(name, day, officers):
    """صف هدف من غير أي حد معيّن فيه — القائد بيفضل محسوب حتى لو مفيش
    تكليف مسجّل خالص، عشان القايمة الثابتة تبان كاملة من أول يوم."""
    return {
        "id": None, "name": name, "kind": "حراسات", "section": SECTION_TARGETS,
        "label": name, "shift": "",
        "officers": [], "periods": [], "personnel": [], "conscripts": [], "conscript_count": 0,
        "weapon": "", "time": "", "party": "", "note": "",
        "commander": _target_commanders(officers, name, day),
        "vacant": True, "placeholder": True,
    }


def _target_slots(rows, officers, day, data=None):
    """صف ثابت لكل هدف من الثمانية (مشرف الأهداف + سبعة أهداف)، بترتيب
    ثابت، بيظهر كل يوم حتى لو محدش لسه عيّن حد فيه — عكس باقي الأقسام،
    الأهداف قايمة مغلقة مالهاش «+ إضافة» حر.
    """
    by_name = {}
    for r in rows:
        if r["name"] in by_name:
            # صفين بنفس اسم الهدف في نفس اليوم (بيانات مش متوقعة) — بيتجمّعوا
            # في صف واحد بدل ما واحد منهم يضيع بصمت من الـdict comprehension.
            prev = by_name[r["name"]]
            prev["officers"] = prev["officers"] + r["officers"]
            prev["personnel"] = prev["personnel"] + r["personnel"]
            prev["vacant"] = prev["vacant"] and r["vacant"]
        else:
            by_name[r["name"]] = r
    out = []
    for name in target_row_names(data, day):
        row = by_name.pop(name, None)
        if row:
            row["commander"] = _target_commanders(officers, name, day)
            out.append(row)
        else:
            out.append(_blank_target(name, day, officers))
    # هدف اتكتب قبل كده برّه القايمة المغلقة (ملوش وجود في الأرشيف، بس
    # القاعدة العامة هنا هي «مفيش بيانات بتختفي بصمت») بيتعرض في الآخر
    for row in by_name.values():
        row["commander"] = _target_commanders(officers, row["name"], day)
        out.append(row)
    return out


def target_rows_for_day(data, day):
    """صفوف الأهداف الثمانية ليوم واحد بس — نفس مخرجات قسم الأهداف على
    اللوحة، بس من غير باقي التسعة أقسام. `build_board()` مكلّف زيادة عن
    اللزوم لما محتاج الأهداف بس (زي إحصائيات التشغيل اللي بتلفّ على
    عشرات الأيام)."""
    people = _people_index(data)
    states = officer_states(data, day)
    taqseera_ids = {officer_id for officer_id, state in states.items()
                    if state.get("taqseera")}
    rows = [_row(a, people, day, taqseera_ids) for a in peek_day(data, day)
            if a.get("section") == SECTION_TARGETS]
    return _target_slots(rows, _officers_on_force(data, day), day, data)


def set_target_officers(data, day, name, officer_ids, periods=None):
    """بيعيّن (أو يشيل) الضابط المعيّن بهدف من الأهداف الثابتة الثمانية.

    القائد خانة ثابتة محسوبة من منصب الضابط (`_target_commanders`) —
    بيتغيّر من صفحة بيانات الضابط مش من هنا. اللي بيتحدد هنا هو مين
    شغّال في الهدف فعليًا النهاردة بس.

    التعيين الفاضي بيشيل الصف بالكامل من `day_assignments` بدل ما يسيبه
    فاضي بلا فايدة — هدف من غير حد معيّن أصلًا بيتعرض كخانة شاغرة من
    القايمة الثابتة، مش محتاج سجل مخزّن.

    `periods` (اختياري): تقسيم التغطية بالوقت [{officer_id, until},
    {officer_id, from}] — الضابطين بيتحطوا في `officer_ids` بترتيب الفترات
    فكل القراء القدام يفضلوا شايفينهم. None = من غير تقسيم جديد (وأي تقسيم
    قديم بيتشال لو الضباط المبعوتين اتغيّروا)، [] = إلغاء التقسيم صراحةً.

    بترجّع (row, error, status).
    """
    from .assignments import blank, clean_people, for_day, new_id

    if name not in target_row_names(data, day):
        return None, f"«{name}» ليس من الأهداف الثابتة — قائمة الأهداف مغلقة.", 400

    if periods:
        periods, ids, err, status = clean_periods(data, day, periods)
        if err:
            return None, err, status
        if officer_ids is not None and set(clean_people(data, day, officer_ids, "officers")[0] or []) != set(ids):
            return None, "الضباط المختارون لا يطابقون فترات الهدف.", 400
    else:
        ids, err, status = clean_people(data, day, officer_ids, "officers")
        if err:
            return None, err, status

    entries = for_day(data, day)
    row = next((r for r in entries if r.get("section") == SECTION_TARGETS
               and r.get("name") == name), None)

    if not ids:
        if row:
            entries.remove(row)
            forget_seq_if_day_empty(data, day)
        return None, None, None

    if not row:
        row = blank(new_id(data, day, entries), name, SECTION_TARGETS, kind="حراسات")
        entries.append(row)
    row["officer_ids"] = ids
    if periods or periods == []:
        set_periods(row, periods)
    elif row.get("periods") and not valid_periods(row):
        set_periods(row, [])
    return row, None, None


# الاسم الثابت لكل قسم من الكتل التلاتة — مش اسم حر زي باقي الخدمات،
# نفس مبدأ الأهداف بالظبط بس هنا اسم واحد لكل قسم مش قايمة. مستخرج من
# الأرشيف: `SUBCAMP_SERVICES[0]`/`BOARD_ROTATIONS` هما الاسمين اللي
# فعليًا اتكتبوا على صفوف الكتل دي في كل الأيام المفحوصة.
FIXED_SLOT_NAMES = {
    SECTION_SUBCAMP: SUBCAMP_SERVICES[0],
    SECTION_GREAT: BOARD_ROTATIONS[0],
    SECTION_SECURITY: BOARD_ROTATIONS[1],
}


def set_slot_officers(data, day, section, shift, officer_ids, periods=None):
    """بيعيّن (أو يشيل) الضابط في خانة فترة معيّنة من كتلة ثابتة (ضابط
    عظيم الإدارة/الأمن/المعسكر الفرعي) — نفس فكرة `set_target_officers`
    بالظبط، بس المفتاح هنا (قسم، فترة) مش اسم، لأن كل قسم من التلاتة
    اسمه واحد ثابت (`FIXED_SLOT_NAMES`) بيتكرر على صفّين (صباحية/ليلية).

    التعيين الفاضي بيشيل الصف بالكامل بدل ما يسيبه فاضي بلا فايدة —
    الخانة الشاغرة بتتعرض من `_fixed_slots` تلقائيًا زي أي فترة فاضية.

    بترجّع (row, error, status).
    """
    from .assignments import blank, clean_people, for_day, new_id

    name = FIXED_SLOT_NAMES.get(section)
    if not name:
        return None, f"«{section}» ليس من الأقسام الثابتة.", 400
    if shift not in SHIFTS:
        return None, "الفترة غير صحيحة.", 400

    # تقسيم الفترة بين ضابطين بالوقت («حتى 4م» / «من 4م») زي الأهداف —
    # للمعسكر الفرعي بس.
    if periods and section != SECTION_SUBCAMP:
        return None, "التقسيم بالوقت خاص بالأهداف والمعسكر الفرعي فقط.", 400
    if periods:
        periods, ids, err, status = clean_periods(data, day, periods)
        if err:
            return None, err, status
        if officer_ids is not None and set(clean_people(data, day, officer_ids, "officers")[0] or []) != set(ids):
            return None, "الضباط المختارون لا يطابقون فترات الخانة.", 400
    else:
        ids, err, status = clean_people(data, day, officer_ids, "officers")
        if err:
            return None, err, status

    entries = for_day(data, day)
    row = next((r for r in entries
               if r.get("section") == section and r.get("shift") == shift), None)

    if not ids:
        if row:
            entries.remove(row)
            forget_seq_if_day_empty(data, day)
        return None, None, None

    if not row:
        # المعسكر الفرعي مالوش خانة في جدول الإجمالي (README) — الضابط
        # بيفضل في الصافي حتى وهو نوبتجي، عكس الاتنين التانيين.
        row = blank(new_id(data, day, entries), name, section, shift=shift, kind="داخلية",
                    counts_in_summary=(section != SECTION_SUBCAMP))
        entries.append(row)
    row["officer_ids"] = ids
    if periods or periods == []:
        set_periods(row, periods)
    elif row.get("periods") and not valid_periods(row):
        set_periods(row, [])
    return row, None, None


def _fixed_slots(rows, canonical_name):
    """الكتلة الثابتة: صف لكل فترة بالاسم الثابت (`slot: True` — ده اللي
    زرار «تعيين» السريع بيتحكم فيه)، بالصف الموجود أو خانة شاغرة.

    القسم **مش** قايمة مقفولة زي الأهداف — لو المشغّل ضاف دور تاني في
    نفس القسم بإيده من «＋ إضافة» (زي منصب فرعي تاني للمعسكر الفرعي)،
    الصف ده بيتحط بعد الصفّين الثابتين (`slot: False`) وبيتعرض بجدول
    خدمات عادي تحتهم — عشان الدور ده يفضل **جوّه** قسمه الصح، مش يضطر
    المشغّل يكتبه في قسم تاني (زي «الخدمات الطارئة») علشان مفيش مكان
    يضيفه فيه هنا.
    """
    out = []
    primary_objects = set()
    for shift in SHIFTS:
        match = [r for r in rows if r["shift"] == shift]
        primary = next((r for r in match if r.get("name") == canonical_name), None)
        if primary:
            out.append({**primary, "slot": True})
            primary_objects.add(id(primary))
        else:
            out.append({"id": None, "name": "", "kind": "", "label": "", "shift": shift,
                        "officers": [], "personnel": [], "conscripts": [], "conscript_count": 0,
                        "weapon": "", "time": "", "party": "", "note": "",
                        "vacant": True, "placeholder": True, "slot": True})
    # الأدوار الإضافية بتتعرض كقايمة خدمات واحدة بعد الصفّين الثابتين؛
    # ترتيبها المحفوظ للعرض لازم يغلب تجميعها حسب الفترة، وإلا نقل خدمة
    # ليل قبل خدمة صباح مستحيل حتى لو `pos` اتغيّر صح.
    out.extend({**r, "slot": False} for r in rows if id(r) not in primary_objects)
    return out


def _display_key(row, source_order):
    """ترتيب اللوحة فقط؛ عدم وجود `pos` يرجّع ترتيب التخزين الأصلي."""
    pos = row.get("pos")
    if not isinstance(pos, int) or isinstance(pos, bool):
        pos = source_order
    return pos, source_order


def _visible_list_ids(data, day, stored):
    """معرّفات القايمة اللي الصف بيتعرض جواها فعلًا على اللوحة."""
    board = build_board(data, day)
    section_name = canonical_section_name(stored.get("section") or SECTION_OCCASIONAL)
    section = next((item for item in board["sections"] if item["name"] == section_name), None)
    if not section or section["type"] not in ("services", "slots"):
        return None

    if section["type"] == "slots":
        shown = [row for row in section["rows"] if not row.get("slot")]
    else:
        shown = section["rows"]
    return [row.get("id") for row in shown]


def _renumber_display_positions(entries, ids):
    """يثبّت ترتيب قايمة ظاهرة في `pos` من غير تحريك قايمة التخزين."""
    by_id = {row.get("id"): row for row in entries}
    for pos, row_id in enumerate(ids):
        by_id[row_id]["pos"] = pos


def place_assignment_after(data, day, assignment_id, after_id):
    """يحط الصف بعد صف مرجعي لو الاتنين في نفس القايمة الظاهرة.

    المرجع الغلط أو الموجود في قسم تاني بيتساب من غير خطأ؛ الصف
    الجديد يفضل في آخر قائمته زي الإضافة العادية.
    """
    entries = peek_day(data, day)
    stored = next((row for row in entries if row.get("id") == assignment_id), None)
    if not stored or not after_id or after_id == assignment_id:
        return
    ids = _visible_list_ids(data, day, stored)
    if not ids or assignment_id not in ids or after_id not in ids:
        return

    ids.remove(assignment_id)
    ids.insert(ids.index(after_id) + 1, assignment_id)
    _renumber_display_positions(entries, ids)


def move_assignment(data, day, assignment_id, direction):
    """ينقل خدمة خطوة داخل القايمة اللي بتظهر فيها، من غير تحريك التخزين.

    `day_assignments` نفسها ليها معنى تشغيلي في يومية الضباط: أول خدمة
    اتحط عليها الضابط هي خانته في الإجمالي. عشان كده بنبدّل `pos` للعرض
    فقط، وما بنعملش `remove/insert` في القايمة الأصلية أبدًا.
    """
    entries = peek_day(data, day)
    stored = next((row for row in entries if row.get("id") == assignment_id), None)
    if not stored:
        return "التكليف غير موجود.", 404

    ids = _visible_list_ids(data, day, stored)
    if ids is None:
        return "ترتيب هذه الخدمة ثابت ولا يتغير.", 400
    if assignment_id not in ids:
        return "هذه الخدمة ليست ضمن قائمة قابلة للترتيب.", 400
    index = ids.index(assignment_id)
    neighbour = index - 1 if direction == "up" else index + 1
    if neighbour < 0 or neighbour >= len(ids):
        return None, None

    # بنطبّع مواضع القايمة الظاهرة قبل التبديل؛ كده الصفوف القديمة اللي
    # مالهاش `pos` والصفوف الجديدة تفضل قابلة للحركة من غير تعادل مبهم.
    _renumber_display_positions(entries, ids)
    by_id = {row.get("id"): row for row in entries}
    by_id[ids[index]]["pos"], by_id[ids[neighbour]]["pos"] = neighbour, index
    return None, None


def _rests_tomorrow(data, day, rows, hidden_ids=()):
    """الضباط اللي راحتهم أو إجازتهم (أي نوع: شهرية، نصف شهرية، أسبوعية، إجازة…)
    بتبدأ بكرة، مع عملهم النهاردة — عشان يتكلّف بديل. مبني على نفس حساب
    «تنبيه تقصيرة» بس بالنسبة لليوم المعروض مش النهاردة الفعلي."""
    by_id = {row["id"]: row for row in rows}
    out = []
    for alert in taqseera_alerts(data, date.fromisoformat(day)):
        if alert.get("taqseera_date") != day or alert["id"] in hidden_ids:
            continue
        row = by_id.get(alert["id"]) or {}
        out.append({"id": alert["id"], "name": alert.get("name", ""), "role": alert.get("role", ""),
                    "type": alert.get("type", ""), "rest_start": alert.get("rest_start"),
                    "service": row.get("text") or ""})
    out.sort(key=lambda item: (item["type"], item["name"]))
    return out


def build_board(data, day):
    from .repo import Repos

    people = _people_index(data)
    states = officer_states(data, day)
    taqseera_ids = {officer_id for officer_id, state in states.items()
                    if state.get("taqseera")}
    groups = groups_on(data, day)
    medical_ids = set(groups.get(ROLE_MEDICAL) or [])
    search_ids = set(groups.get(ROLE_SEARCH) or [])

    by_section = {name: [] for name in ASSIGNMENT_SECTIONS}
    for source_order, a in enumerate(peek_day(data, day)):
        section = canonical_section_name(a.get("section") or SECTION_OCCASIONAL)
        row = _hide_officers(_row(a, people, day, taqseera_ids), search_ids)
        row["_source_order"] = source_order
        by_section.setdefault(section, []).append(row)
    # الفرز هنا على نسخة العرض فقط. `_source_order` متغير داخلي بيتشال
    # قبل بناء الاستجابة، وقايمة التكليفات الأصلية ما بتتلمسش.
    for rows in by_section.values():
        rows.sort(key=lambda row: _display_key(row, row["_source_order"]))
        for row in rows:
            row.pop("_source_order", None)
    # الأهداف قايمة مغلقة بترتيب ثابت — عكس باقي الأقسام، بتظهر بصفوفها
    # الثمانية كل يوم حتى لو محدش لسه عيّن حد فيها، ومعاها قائد كل هدف
    # (خانة ثابتة محسوبة من منصب الضابط، منفصلة عن `officers` على نفس
    # الصف اللي هو الضابط المعيّن بالهدف فعليًا النهاردة)
    target_commanders = [o for o in _officers_on_force(data, day)
                         if o["id"] not in medical_ids | search_ids]
    by_section[SECTION_TARGETS] = _target_slots(
        by_section[SECTION_TARGETS], target_commanders, day, data)

    full = summarise(data, day)
    dept_rows = department_rows_for_day(data, day, full_rows=full["rows"], people=people)
    coverage_roles = {}
    dedicated_ids = set()
    follow_ups, _missing = department_follow_ups(dept_rows)
    for officer, labels in follow_ups:
        if officer.get("id"):
            coverage_roles[officer["id"]] = labels
    for dept in dept_rows:
        for item in dept.get("coverings") or []:
            oid = (item.get("officer") or {}).get("id")
            if oid and item.get("available") and item.get("dedicated"):
                dedicated_ids.add(oid)
    rests, outsiders, admin_work, net = [], [], [], []
    for r in full["rows"]:
        # ضباط العيادة ليهم عرضهم وحسابهم في يومية الضباط، إنما اليومية
        # التفصيلية ما بتسردهمش في أقسام الضباط المحسوبة حتى لو حالة مكتوبة
        # نقلتهم من «طبية» إلى «الخوارج». صف خدمة محفوظ يفضل ظاهر فوق عادي.
        if r["id"] in medical_ids | search_ids:
            continue
        who = {"id": r["id"], "name": r["name"], "role": r["role"],
               "short_name": people.get(r["id"], {}).get("short_name", ""),
               "taqseera": bool(r["taqseera"])}
        # النص اليدوي = `note` المستورد + التشغيل الإضافي (الخدمة التلقائية
        # مش جواه — الأقسام دي بتوصف الحالة نفسها مش الخدمة)
        manual = r["manual"]
        is_taqseera = r["group"] == "خوارج" and r["bucket"] == "تقصيرة"
        is_outside = r["group"] == "خوارج" and not is_taqseera
        if is_outside:
            # حالة خاصة اسمها «راحة» (مش راحة من سجل الراحات) بتتصنّف خوارج/راحة بالاسم بس؛ لازم تفضل صف
            # حالة بنصها وفترتها مش صف راحة فاضي («راحة») زي ما كان بيحصل لأحمد فوزي.
            if r["bucket"] == "راحة" and not (r.get("status") or r.get("status_source")):
                lv = r["leave"] or {}
                rests.append({**who, "type": (r["leave"] or {}).get("type", "راحة"),
                              "start": lv.get("start"), "end": lv.get("end"),
                              "return_date": lv.get("return_date"), "note": manual})
            else:
                # الحالة المسجلة أقوى من الراحة المتداخلة؛ لا نمرر تواريخ
                # الراحة لصف الحالة حتى لا يطبع التصدير نص الراحة بدلها.
                lv = (r["leave"] or {}) if not r.get("status") else {}
                outsiders.append({**who, "reason": r["bucket"], "note": manual,
                                  "leave_type": lv.get("type"), "start": lv.get("start"),
                                  "end": lv.get("end"), "return_date": lv.get("return_date"),
                                  # تفاصيل الفرقة من الالتحاق المسجّل، والحالة
                                  # الممتدة (مرضي/غياب/انتداب/طارئة) بمداها
                                  "course": r["course"] if r["bucket"] == "فرقة" else None,
                                  "status_period": r["persistent_status"]
                                  if r["status_source"] == "period" else None})
            continue

        # مدير ووكيل الإدارة هما الوحيدان اللذان يظهران تلقائيًا في عمل
        # بالإدارة، بنص المنصب التنظيمي نفسه. أي ضابط آخر يحتاج العلامة
        # الصريحة من يومية الضباط أو نص «عمل بالإدارة» الحر. الخوارج
        # الحقيقية استُبعدت فوق.
        # النص الحر (`admin_work_text`) لو اتكتب هو النص بالظبط — بيغلب
        # نص المنصب التلقائي والنص التشغيلي المركّب، فمفيش تكرار بين
        # الخدمة/الملاحظة/الإضافي وبينه، وبيكفي لوحده من غير العلامة.
        free_text = r.get("admin_work_text") or ""
        # أعضاء القسم العاديين مابيظهروش في اليومية (بيظهروا في جدول القسم
        # بس)؛ اللي بيظهر رئيس القسم أو اللي بيغطيه بعبارة «متابعة اعمال».
        member_roles = []
        base_parts = []
        automatic = False
        added = False
        is_free = False
        if r.get("command_role") in (ROLE_DIRECTOR, ROLE_DEPUTY):
            base_parts.append(free_text or r["command_role"])
            automatic = True
            is_free = bool(free_text)
        elif free_text:
            base_parts.append(free_text)
            added = True
            is_free = True
        elif r["admin_work"]:
            # اتعلّم من يومية الضباط «إضافة للعمل بالإدارة»: نصه التشغيلي الكامل
            # (خدمته + اليدوي) بيظهر هنا كمان، وهو فاضل في مكان خدمته زي ما هو
            base_parts.append(r["text"] or manual or r["post"])
            added = True

        department_roles = coverage_roles.get(r["id"], [])
        if department_roles and (r["services"] or r["id"] in dedicated_ids):
            # اللي عنده خدمة أو متفرّغ للقسم بيظهر في عمل بالإدارة بخدمته +
            # «متابعة اعمال القسم»؛ غيره بيفضل في الصافي لحد ما يتفرّغ.
            if r["services"]:
                base_parts.extend(service_line(service) for service in r["services"])
            # لو الضابط كاتب «متابعة اعمال ...» بنفسه، نصّه هو اللي بيتعرض
            if not has_follow_up([*base_parts, manual or "", r.get("text") or ""]):
                base_parts.extend(department_roles)
        if base_parts or member_roles:
            merged_parts = []
            seen_parts = set()
            for part in [*base_parts, *member_roles]:
                for piece in str(part or "").split(" + "):
                    clean = piece.strip()
                    if clean and clean not in seen_parts:
                        seen_parts.add(clean)
                        merged_parts.append(clean)
            row_item = {**who, "text": " + ".join(merged_parts)}
            if automatic:
                row_item["automatic"] = True
            if added:
                row_item["added"] = True
            if is_free:
                row_item["free_text"] = True
            admin_work.append(row_item)
        if not r["services"] and r["id"] not in dedicated_ids and not (base_parts or member_roles):
            # «الصافي» = على القوة، ليس خارجًا، ولم يُسكّن على أي خدمة.
            # خدمة المعسكر الفرعي لا تدخل إجمالي الإدارة، لكنها تظل تسكينًا
            # فعليًا ولذلك لا تتكرر هنا.
            net.append(who)

    computed = {
        SECTION_ADMIN_WORK: admin_work,
        SECTION_NET: net,
        SECTION_RESTS: rests,
        # متروك فارغًا للتوافق مع مستهلك قديم للاسم؛ التقصيرة أصبحت علامة
        # على الضابط في خدمته/الصافي/عمل الإدارة وليست قسمًا مستقلًا.
        SECTION_TAQSEERA: [],
        SECTION_OUTSIDERS: outsiders,
    }

    sections = []
    for name in BOARD_ORDER:
        if name in computed:
            sec = {"name": name, "type": "officers", "rows": computed[name]}
            if name == SECTION_ADMIN_WORK and dept_rows:
                sec["departments"] = dept_rows
            sections.append(sec)
            continue
        rows = by_section.get(name, [])
        if name == SECTION_TARGETS:
            # قايمة مغلقة بترتيب ثابت — بلا «+ إضافة» حر
            from .target_defaults import untouched_seed

            seeded = untouched_seed(data, day)
            section = {"name": name, "type": "targets", "rows": rows}
            if seeded:
                section["seeded_from"] = seeded["source_day"]
            sections.append(section)
            continue
        if name in FIXED_SLOT_SECTIONS:
            sections.append({"name": name, "type": "slots",
                             "rows": _fixed_slots(rows, FIXED_SLOT_NAMES.get(name))})
            continue
        sections.append({"name": name, "type": "services", "rows": rows})

    # أي قسم اتكتب بالإيد ومش من الأقسام الرسمية بيتعرض في الآخر بدل ما يختفي —
    # زي «خدمات مباراة المصري» ليوم فيه مباراة، لليوم ده بس من غير أي
    # تسجيل مسبق لاسم القسم في أي مكان.
    extra = [n for n in by_section if n not in BOARD_ORDER and by_section[n]]
    for name in extra:
        sections.append({"name": name, "type": "services", "rows": by_section[name]})

    layout_version = "word-2026-09-26" if day >= "2026-09-26" else "word-legacy"
    warnings = [warning for warning in day_warnings(data, day, full["rows"])
                if warning.get("officer_id") not in search_ids]
    return {"date": day, "layout_version": layout_version,
            "rests_tomorrow": _rests_tomorrow(data, day, full["rows"], search_ids),
            "layout_columns": {
                "right": [SECTION_BASIC, SECTION_TARGETS, SECTION_SUBCAMP, SECTION_GREAT,
                          SECTION_SECURITY, SECTION_ADMIN_WORK, SECTION_NET],
                "left": [SECTION_OCCASIONAL, SECTION_PRISON, SECTION_OUTSIDERS],
            }, "sections": sections,
            "confirm": confirm_state(data, day),
            "roster": _roster(data, day),
            # الرسمية الحرة الأول، وبعدها كل اسم مخصّص ظهر في أي يوم حسب
            # أحدث استعمال — عشان القسم اللي اتعمل امبارح يفضل متاح النهاردة.
            "section_names": section_names(data),
            "warnings": warnings,
            "board_notes": list((data.get("day_board_notes") or {}).get(day) or []),
            "board_notes_editable": not day_status.status_of(data, day)["closed"]}


_ABSENT_BUCKETS = frozenset({
    "راحة", "انتداب", "إجازة", "اجازة", "فرقة", "مرضي", "مأمورية", "طارئة", "غياب", "تقصيرة",
})


def _officer_absent_reason(row):
    """سبب عدم تواجد الضابط في اليومية مهما كان تصنيف مجموعته (طبية/بحث/خوارج)."""
    if not row:
        return "غير موجود بالقوة"
    if row.get("medical_state") in ("راحة", "انتداب"):
        return row["medical_state"]
    if row.get("leave"):
        return (row["leave"] or {}).get("type") or "راحة"
    if row.get("status") or row.get("manual_status") or row.get("status_source") or row.get("persistent_status"):
        return row.get("status") or row.get("manual_status") or row.get("bucket") or "خارج"
    if row.get("group") == "خوارج":
        return row.get("bucket") or "خارج"
    if row.get("bucket") in _ABSENT_BUCKETS:
        return row["bucket"]
    return ""


def _is_officer_available(row):
    return bool(row) and not _officer_absent_reason(row)


def follow_up_label(dept_names, period=""):
    """«متابعة اعمال الماليات والحملة حتى 4م» — نفس صيغة اليوميات الورقية:
    بلا كلمة «قسم»، وأقسام الضابط الواحد في عبارة واحدة موصولة بـ«و»."""
    names = [n[4:].strip() if str(n).startswith("قسم ") else str(n).strip()
             for n in dept_names if str(n).strip()]
    label = "متابعة اعمال " + " و".join(names)
    return f"{label} {period}".strip() if period else label


def has_follow_up(parts):
    """هل نص الضابط فيه أصلًا عبارة «متابعة اعمال ...» مكتوبة بالإيد؟"""
    return any(norm(str(piece)).startswith("متابعه اعمال")
               for part in parts for piece in str(part or "").split("+"))


def _missing_label(dept):
    reason = dept.get("head_absent_reason") or ""
    return f"بدون تغطية ({reason})" if reason else "بدون تغطية"


def department_follow_ups(depts):
    """متابعة أعمال الأقسام لكل ضابط: ([(ضابط, [عبارات])], [(قسم، سبب بدون تغطية)]).

    ضابط واحد بيمسك أكتر من قسم في نفس الفترة بياخد عبارة واحدة مدموجة،
    زي ما كانت بتتكتب في اليوميات قبل صفحة الأقسام."""
    groups, order, missing = {}, [], []

    def add(officer, period, name):
        oid = officer.get("id") or id(officer)
        if oid not in groups:
            groups[oid] = {"officer": officer, "periods": {}}
            order.append(oid)
        groups[oid]["periods"].setdefault(period, []).append(name)

    for dept in depts:
        name = dept.get("name") or "—"
        if dept.get("coverage_source") == "split":
            for item in dept.get("coverings") or []:
                officer = item.get("officer") if item.get("available") else None
                period = item.get("period_label") or ""
                if officer:
                    add(officer, period, name)
                else:
                    missing.append((name, ("بدون تغطية " + period).strip()))
            continue
        covering = dept.get("covering")
        if covering:
            add(covering, "", name)
        else:
            missing.append((name, _missing_label(dept)))
    result = [(groups[oid]["officer"],
               [follow_up_label(names, period)
                for period, names in groups[oid]["periods"].items()])
              for oid in order]
    return result, missing


def department_rows_for_day(data, day, full_rows=None, people=None):
    """حالة تغطية الأقسام النشطة في يوم محدد (رئيس القسم / البديل / بدون تغطية)."""
    depts = active_departments_on(data, day)
    if not depts:
        return []
    people = people if people is not None else _people_index(data)
    rows = full_rows if full_rows is not None else summarise(data, day)["rows"]
    row_by_id = {r["id"]: r for r in rows}
    deputies = (data.get("day_department_deputies") or {}).get(day) or {}
    taqseera_ids = {r["id"] for r in rows if r.get("taqseera")}

    def who(oid):
        if not oid or oid not in people:
            return None
        p = people[oid]
        state = effective(p, day)
        return {
            "id": oid,
            "name": p.get("name", ""),
            "role": state.get("role", ""),
            "short_name": p.get("short_name", ""),
            "taqseera": oid in taqseera_ids,
        }

    out = []
    for dept in depts:
        head_id = dept.get("head_id")
        head = who(head_id)
        head_row = row_by_id.get(head_id) if head_id else None
        head_available = bool(head) and _is_officer_available(head_row)
        head_absent_reason = "" if head_available else (_officer_absent_reason(head_row) if head else "شاغر")

        saved = deputies.get(dept["id"])
        coverage = saved if isinstance(saved, dict) else None
        mode = coverage.get("mode") if coverage else "default"
        saved_ids = list(coverage.get("officer_ids") or []) if coverage else []
        saved_periods = list(coverage.get("periods") or []) if coverage else []
        dedicated_saved = set(coverage.get("dedicated_ids") or []) if coverage else set()
        deputy_id = (saved_ids[0] if mode == "deputy" and saved_ids else
                     str(saved or "").strip() if not coverage else None)
        deputy = who(deputy_id)
        deputy_row = row_by_id.get(deputy_id) if deputy_id else None
        deputy_available = bool(deputy) and _is_officer_available(deputy_row)
        deputy_absent_reason = "" if (not deputy or deputy_available) else _officer_absent_reason(deputy_row)

        if mode == "split":
            assigned_ids = saved_ids
            coverage_source = "split"
        elif mode == "deputy":
            assigned_ids = saved_ids
            coverage_source = "deputy"
        elif head_available:
            assigned_ids = [head_id]
            coverage_source = "head"
        elif deputy_id:
            assigned_ids = [deputy_id]
            coverage_source = "deputy"
        else:
            assigned_ids = []
            coverage_source = "missing"
        coverings = []
        for index, oid in enumerate(assigned_ids):
            officer = who(oid)
            row = row_by_id.get(oid)
            available = bool(officer) and _is_officer_available(row)
            period = saved_periods[index] if mode == "split" and index < len(saved_periods) else {}
            coverings.append({"officer": officer, "available": available,
                              "period_label": period_label(period) if period else "",
                              "dedicated": bool(available and not row.get("services")
                                                and oid in dedicated_saved),
                              "has_service": bool(row and row.get("services")),
                              "services": [s.get("name", "") for s in (row or {}).get("services") or []]})
        if mode == "split":
            covering = None
            missing = not coverings or any(not item["available"] for item in coverings)
        elif mode == "deputy":
            covering = coverings[0]["officer"] if coverings and coverings[0]["available"] else None
            missing = covering is None
        elif head_available:
            covering = head
            missing = False
        elif deputy:
            if deputy_available:
                covering = deputy
                coverage_source = "deputy"
                missing = False
            else:
                covering = None
                coverage_source = "missing"
                missing = True
        else:
            covering = None
            coverage_source = "missing"
            missing = True
        members = [m for m in (who(mid) for mid in (dept.get("member_ids") or [])) if m]
        out.append({
            "id": dept["id"],
            "name": dept["name"],
            "head": head,
            "head_available": head_available,
            "head_absent_reason": head_absent_reason,
            "deputy": deputy,
            "deputy_available": deputy_available if deputy else None,
            "deputy_absent_reason": deputy_absent_reason,
            "covering": covering,
            "coverage_source": coverage_source,
            "missing_coverage": missing,
            "mode": mode,
            "coverings": coverings,
            "periods": saved_periods if mode == "split" else [],
            "members": members,
        })
    return out


def set_department_coverage(data, day, dept_id, mode, officer_ids=None, periods=None):
    """قرار تشغيل يومي مستقل عن منصب رئيس القسم الدائم وعن الخدمة."""
    from . import changes
    from .assignments import clean_people

    dept = next((d for d in active_departments_on(data, day) if d["id"] == dept_id), None)
    if not dept:
        return None, "القسم غير موجود أو غير نشط في هذا اليوم.", 404
    if mode not in ("default", "deputy", "split"):
        return None, "اختر رئيس القسم أو بديلًا أو تقسيمًا.", 400
    if mode == "split":
        clean, ids, err, status = clean_periods(data, day, periods)
        if err:
            return None, err, status
        if not clean:
            return None, "اختر ضابطين وفترتي تغطية القسم.", 400
        if officer_ids is not None:
            selected, err, status = clean_people(data, day, officer_ids, "officers")
            if err:
                return None, err, status
            if set(selected) != set(ids):
                return None, "الضباط المختارون لا يطابقون فترتي القسم.", 400
    elif mode == "deputy":
        ids, err, status = clean_people(data, day, officer_ids, "officers")
        if err:
            return None, err, status
        if len(ids) != 1 or ids[0] == dept.get("head_id"):
            return None, "اختر ضابطًا واحدًا غير رئيس القسم للنيابة.", 400
        clean = []
    else:
        ids, clean = [], []
    if mode != "default":
        rows = {r["id"]: r for r in summarise(data, day)["rows"]}
        if any(not _is_officer_available(rows.get(oid)) for oid in ids):
            return None, "أحد الضباط المختارين غير متواجد في هذا اليوم.", 400
    day_map = data.setdefault("day_department_deputies", {}).setdefault(day, {})
    before = day_map.get(dept_id)
    if mode == "default":
        day_map.pop(dept_id, None)
    else:
        old_dedicated = (before.get("dedicated_ids") or []) if isinstance(before, dict) else []
        day_map[dept_id] = {"mode": mode, "officer_ids": ids, "periods": clean,
                            "dedicated_ids": [oid for oid in old_dedicated if oid in ids]}
    if not day_map:
        data["day_department_deputies"].pop(day, None)
    after = (data.get("day_department_deputies") or {}).get(day, {}).get(dept_id)
    if before != after:
        changes.record(data, "department_coverage", f"{day}:{dept_id}", "update",
                       before=before, after=after, day=day,
                       text=f"تحديث تشغيل {dept['name']} ليوم {day}.")
    return dept, None, None


def set_department_dedicated(data, day, dept_id, officer_id, dedicated):
    """تفرغ الضابط المكلّف فعليًا بالقسم؛ لا يُتاح مع وجود خدمة."""
    from . import changes
    dept = next((d for d in active_departments_on(data, day) if d["id"] == dept_id), None)
    if not dept:
        return None, "القسم غير موجود أو غير نشط في هذا اليوم.", 404
    row = next((r for r in department_rows_for_day(data, day) if r["id"] == dept_id), None)
    active_ids = {item["officer"]["id"] for item in row["coverings"]
                  if item.get("officer") and item.get("available")}
    if officer_id not in active_ids:
        return None, "اختر الضابط الذي يتولى القسم اليوم.", 400
    officer_row = next((r for r in summarise(data, day)["rows"] if r["id"] == officer_id), None)
    if officer_row and officer_row["services"]:
        return None, "الضابط معيّن لخدمة؛ التفرغ للقسم غير متاح.", 400
    day_map = data.setdefault("day_department_deputies", {}).setdefault(day, {})
    before = day_map.get(dept_id)
    if isinstance(before, dict):
        entry = dict(before)
    elif before and row["coverage_source"] == "deputy":
        entry = {"mode": "deputy", "officer_ids": [before], "periods": [],
                 "dedicated_ids": [], "legacy_deputy": before}
    else:
        entry = {"mode": "head", "officer_ids": [], "periods": [],
                 "dedicated_ids": [], "legacy_deputy": before if isinstance(before, str) else None}
    selected = set(entry.get("dedicated_ids") or [])
    if dedicated:
        selected.add(officer_id)
    else:
        selected.discard(officer_id)
    entry["dedicated_ids"] = sorted(selected)
    if entry["mode"] == "head" and not selected:
        if entry.get("legacy_deputy"):
            day_map[dept_id] = entry["legacy_deputy"]
        else:
            day_map.pop(dept_id, None)
    else:
        day_map[dept_id] = entry
    if not day_map:
        data["day_department_deputies"].pop(day, None)
    after = (data.get("day_department_deputies") or {}).get(day, {}).get(dept_id)
    if before != after:
        changes.record(data, "department_dedicated", f"{day}:{dept_id}:{officer_id}", "update",
                       before=before, after=after, day=day,
                       text=f"تحديث تفرغ الضابط في {dept['name']} ليوم {day}.")
    return dept, None, None


def missing_department_coverage(data, day):
    """أسماء الأقسام النشطة التي بلا تغطية متاحة في يوم محدد."""
    return [row["name"] for row in department_rows_for_day(data, day)
            if row.get("missing_coverage")]


def set_department_deputy(data, day, dept_id, officer_ids):
    """تعيين أو مسح بديل رئيس قسم ليوم محدد؛ يرجع (dept, error, status)."""
    from . import changes
    from .assignments import clean_people

    dept = next((d for d in active_departments_on(data, day) if d["id"] == dept_id), None)
    if not dept:
        return None, "القسم غير موجود أو غير نشط في هذا اليوم.", 404

    ids, err, status = clean_people(data, day, officer_ids, "officers")
    if err:
        return None, err, status
    if len(ids) > 1:
        return None, "اختر ضابطًا واحدًا فقط كبديل للقسم.", 400
    if ids:
        chosen = ids[0]
        if chosen == dept.get("head_id"):
            return None, "لا يمكن اختيار رئيس القسم نفسه كبديل لنفسه.", 400
        row_by_id = {r["id"]: r for r in summarise(data, day)["rows"]}
        if not _is_officer_available(row_by_id.get(chosen)):
            return None, "الضابط المختار غير متواجد في هذا اليوم ولا يصلح بديلًا.", 400

    all_days = data.setdefault("day_department_deputies", {})
    day_map = all_days.setdefault(day, {})
    before_id = day_map.get(dept_id)
    after_id = ids[0] if ids else None
    if not ids:
        day_map.pop(dept_id, None)
        if not day_map:
            all_days.pop(day, None)
    else:
        day_map[dept_id] = after_id

    if before_id != after_id:
        changes.record(
            data, "department_deputy", f"{day}:{dept_id}", "update",
            before=before_id, after=after_id, day=day,
            text=f"تحديث بديل {dept['name']} ليوم {day}.",
        )
    return dept, None, None

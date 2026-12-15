"""اليومية التفصيلية (اللوحة) وتكليفات اليوم.

نقطة واحدة للتعديل: `/api/assignments/<day>` — واللوحة ويومية الضباط
الاتنين عرضين على نفس البيانات، فمفيش مزامنة ولا احتمال اختلاف بينهم.

اسم الخدمة حر بيكتبه المشغّل على الخانة نفسها — مفيش كتالوج منفصل
يتحقق منه الاسم أو يفرض تصنيفها.

الحفظ هنا **مابيسجّلش** في سجل التغييرات — التسجيل بيحصل وقت تأكيد
اليومية بس (`backend/confirm.py`)، عشان السجل يبقى فيه القرارات
المعتمدة مش المسوّدات.
"""
from copy import deepcopy
from datetime import datetime
from uuid import uuid4
from flask import Blueprint, jsonify, request, send_file

from .. import changes
from .. import confirm as confirm_lib
from .. import day_status
from .. import target_defaults
from ..assignments import (
    apply_assignment, blank, for_day, guard_duplicate, new_id, peek_day, vacant_twin,
)
from ..auth import current_actor
from ..board import (
    ASSIGNMENT_SECTIONS, build_board, canonical_section_name, copy_section_rows,
    missing_department_coverage, move_assignment, place_assignment_after,
    section_history, section_source, set_department_coverage, set_department_dedicated,
    set_department_deputy, set_slot_officers,
    set_target_officers,
)
from ..board_export import build_docx, clinic_search_ids
from ..constants import SECTION_OCCASIONAL, SERVICE_KINDS
from ..duty import summarise
from ..daily_view import build as build_daily_view
from ..day_open import needs_prepare, prepare
from ..repo import Repos
from ..store import ALL_DAYS, AbortRequest, load_data, revision, stale_revision, with_data
from ..utils import around, canonical_day, command_priority_map, json_payload, too_long

bp = Blueprint("board", __name__)


@bp.get("/api/board/<day>")
def get_board(day):
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400

    scope = around(day, -1, 0)
    data = load_data(scope)
    current_revision = revision(data, [day])
    pending = needs_prepare(data, day, include_inspections=True)
    preview = deepcopy(data)
    if pending:
        prepare(preview, day, include_inspections=True)
    payload = build_board(preview, day)
    payload.update(revision=current_revision, preparation_pending=pending)
    return jsonify(payload)


@bp.get("/api/board/<day>/section-history")
def get_section_history(day):
    """آخر تعريفات خدمات لقسم حر في يوم آخر، من غير الأشخاص المكلّفين."""
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    section = canonical_section_name(request.args.get("section", "").strip())
    if not section:
        return jsonify({"error": "اسم القسم مطلوب."}), 400
    length_error = too_long({"section": section}, "section")
    if length_error:
        return jsonify({"error": length_error}), 400
    # اليوم ده + يوم المصدر اللي فهرس أقسام اللوحة بيشاور عليه
    def scope(view):
        return [day, *filter(None, [section_source(view.index.board_sections(), day, section)])]

    return jsonify(section_history(load_data(scope), day, section))


@bp.post("/api/board/<day>/section-copy")
def copy_section(day):
    """ينسخ قوالب خدمات مختارة للقسم نفسه، ويترك التسكين البشري فاضيًا."""
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    payload = json_payload()
    section = canonical_section_name(payload.get("section", "").strip())
    source_day = canonical_day(payload.get("source_day"))
    if not source_day:
        return jsonify({"error": "تاريخ يوم المصدر غير صحيح."}), 400
    length_error = too_long({"section": section}, "section")
    if length_error:
        return jsonify({"error": length_error}), 400

    def mutate(data):
        prepare(data, day, include_inspections=True)
        stale = stale_revision(data, payload.get("revision"), [day])
        if stale:
            raise AbortRequest((jsonify({"code": "stale_revision", "revision": stale,
                                         "error": "البيانات تغيّرت؛ أعد تحميل اليوم."}), 409))
        ok, err = day_status.check_open(data, day)
        if not ok:
            raise AbortRequest((jsonify({"error": err}), 409))
        result, error, status = copy_section_rows(
            data, day, section, source_day, payload.get("ids"))
        if error:
            raise AbortRequest((jsonify({"error": error}), status))
        return jsonify(result), 201

    return with_data(mutate, [day, source_day])


@bp.get("/api/board/<day>/export.docx")
def export_board_docx(day):
    """اليومية التفصيلية كملف Word حقيقي — نفس البيانات اللي `/api/board`
    بيرجّعها، مبنية بنفس شكل الورقة الرسمية (`backend/board_export.py`)
    بدل الاعتماد على طباعة المتصفح."""
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    data = load_data(around(day, -1, 0))
    preview = deepcopy(data)
    if needs_prepare(data, day, include_inspections=True):
        prepare(preview, day, include_inspections=True)
    board = build_board(preview, day)
    buf = build_docx(board, clinic_search_ids(preview, day), command_priority_map(preview, day))
    return send_file(buf, as_attachment=True, download_name=f"اليومية التفصيلية {day}.docx",
                     mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def _board_note_text(payload):
    text = payload.get("text")
    if not isinstance(text, str):
        raise AbortRequest((jsonify({"error": "اكتب نص الملاحظة."}), 400))
    text = text.replace("\r\n", "\n").strip()
    if not text or "\x00" in text:
        raise AbortRequest((jsonify({"error": "اكتب نص ملاحظة صالحًا."}), 400))
    if len(text) > 500:
        raise AbortRequest((jsonify({"error": "الملاحظة أطول من 500 حرف."}), 400))
    return text


def _check_board_note_write(data, day, payload):
    stale = stale_revision(data, payload.get("revision"), [day])
    if stale:
        raise AbortRequest((jsonify({"code": "stale_revision", "revision": stale,
                                     "error": "البيانات تغيّرت؛ أعد تحميل اليوم."}), 409))
    ok, error = day_status.check_open(data, day)
    if not ok:
        raise AbortRequest((jsonify({"error": error}), 409))


def _board_notes_result(data, day):
    return jsonify({"notes": (data.get("day_board_notes") or {}).get(day) or []})


@bp.post("/api/board/<day>/notes")
def add_board_note(day):
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    payload = json_payload()

    def mutate(data):
        _check_board_note_write(data, day, payload)
        text = _board_note_text(payload)
        notes = data.setdefault("day_board_notes", {}).setdefault(day, [])
        if len(notes) >= 100:
            raise AbortRequest((jsonify({"error": "وصلت ملاحظات اليوم إلى الحد الأقصى (100)."}), 409))
        notes.append({"id": uuid4().hex, "text": text,
                      "by": current_actor()["display_name"],
                      "at": datetime.now().isoformat(timespec="seconds")})
        return _board_notes_result(data, day), 201

    return with_data(mutate, [day])


@bp.patch("/api/board/<day>/notes/<note_id>")
def edit_board_note(day, note_id):
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    payload = json_payload()

    def mutate(data):
        _check_board_note_write(data, day, payload)
        notes = (data.get("day_board_notes") or {}).get(day) or []
        note = next((item for item in notes if item.get("id") == note_id), None)
        if note is None:
            raise AbortRequest((jsonify({"error": "الملاحظة غير موجودة."}), 404))
        note["text"] = _board_note_text(payload)
        note["edited_at"] = datetime.now().isoformat(timespec="seconds")
        return _board_notes_result(data, day)

    return with_data(mutate, [day])


@bp.delete("/api/board/<day>/notes/<note_id>")
def delete_board_note(day, note_id):
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    payload = json_payload()

    def mutate(data):
        _check_board_note_write(data, day, payload)
        notes = (data.get("day_board_notes") or {}).get(day) or []
        note = next((item for item in notes if item.get("id") == note_id), None)
        if note is None:
            raise AbortRequest((jsonify({"error": "الملاحظة غير موجودة."}), 404))
        notes.remove(note)
        if not notes:
            data.get("day_board_notes", {}).pop(day, None)
        return _board_notes_result(data, day)

    return with_data(mutate, [day])


@bp.post("/api/assignments/<day>")
def add_assignment(day):
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    payload = json_payload()
    name = str(payload.get("name", "")).strip()
    if not name:
        return jsonify({"error": "اسم الخدمة مطلوب."}), 400
    kind = str(payload.get("kind", "")).strip()
    if kind not in SERVICE_KINDS:
        return jsonify({"error": "تصنيف الخدمة غير صحيح."}), 400

    def mutate(data):
        stale = stale_revision(data, payload.get("revision"), [day])
        if stale:
            raise AbortRequest((jsonify({"code": "stale_revision", "revision": stale,
                                         "error": "البيانات تغيّرت؛ أعد تحميل اليوم."}), 409))
        prepare(data, day, include_inspections=True)
        ok, err = day_status.check_open(data, day)
        if not ok:
            raise AbortRequest((jsonify({"error": err}), 409))
        entries = for_day(data, day)
        section = canonical_section_name(payload.get("section", "").strip()) or SECTION_OCCASIONAL
        row = blank(new_id(data, day, entries), name, section, kind=kind)
        row, err, status = apply_assignment(data, day, row, payload)
        if err:
            raise AbortRequest((jsonify({"error": err}), status))
        clash = guard_duplicate(data, day, row, ignore_id=None)
        if clash:
            raise AbortRequest((jsonify({"error": clash}), 409))
        twin = None if payload.get("allow_duplicate") is True else vacant_twin(data, day, row)
        if twin:
            raise AbortRequest((jsonify({
                "error": "توجد خانة شاغرة بنفس الاسم والقسم والتصنيف والفترة في هذا اليوم.",
                "code": "possible_duplicate", "existing_id": twin}), 409))
        entries.append(row)
        place_assignment_after(data, day, row["id"], payload.get("after_id"))
        result = dict(row)
        result["daily"] = build_daily_view(data, day)
        result["revision"] = result["daily"]["revision"]
        return jsonify(result), 201

    return with_data(mutate, around(day, -1, 0))


@bp.patch("/api/assignments/<day>/<assignment_id>")
def edit_assignment(day, assignment_id):
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    payload = json_payload()

    def mutate(data):
        prepare(data, day, include_inspections=True)
        stale = stale_revision(data, payload.get("revision"), [day])
        if stale:
            raise AbortRequest((jsonify({"code": "stale_revision", "revision": stale,
                                         "error": "البيانات تغيّرت؛ أعد تحميل اليوم."}), 409))
        ok, lock_err = day_status.check_open(data, day)
        if not ok:
            raise AbortRequest((jsonify({"error": lock_err}), 409))
        entries = for_day(data, day)
        row = next((e for e in entries if e["id"] == assignment_id), None)
        if not row:
            raise AbortRequest((jsonify({"error": "التكليف غير موجود."}), 404))
        row, err, status = apply_assignment(data, day, row, payload)
        if err:
            raise AbortRequest((jsonify({"error": err}), status))
        clash = guard_duplicate(data, day, row, ignore_id=row["id"])
        if clash:
            raise AbortRequest((jsonify({"error": clash}), 409))
        result = dict(row)
        result["daily"] = build_daily_view(data, day)
        result["revision"] = result["daily"]["revision"]
        return jsonify(result)

    return with_data(mutate, [day])


@bp.delete("/api/assignments/<day>/<assignment_id>")
def delete_assignment(day, assignment_id):
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400

    def mutate(data):
        ok, lock_err = day_status.check_open(data, day)
        if not ok:
            raise AbortRequest((jsonify({"error": lock_err}), 409))
        if not Repos(data).days.remove_assignment(day, assignment_id):
            raise AbortRequest((jsonify({"error": "التكليف غير موجود."}), 404))
        result = {"ok": True, "daily": build_daily_view(data, day)}
        result["revision"] = result["daily"]["revision"]
        return jsonify(result)

    return with_data(mutate, [day])


@bp.post("/api/assignments/<day>/<assignment_id>/move")
def move_assignment_row(day, assignment_id):
    """يغيّر ترتيب العرض فقط؛ ترتيب سجل التكليفات التشغيلي يفضل ثابت."""
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    direction = str(json_payload().get("direction", "")).strip()
    if direction not in ("up", "down"):
        return jsonify({"error": "يجب أن يكون اتجاه النقل إلى أعلى أو إلى أسفل."}), 400

    def mutate(data):
        ok, lock_err = day_status.check_open(data, day)
        if not ok:
            raise AbortRequest((jsonify({"error": lock_err}), 409))
        error, status = move_assignment(data, day, assignment_id, direction)
        if error:
            raise AbortRequest((jsonify({"error": error}), status))
        return jsonify(build_board(data, day))

    return with_data(mutate, around(day, -1, 0))


@bp.get("/api/assignments/<day>")
def list_assignments(day):
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    data = load_data([day])
    return jsonify({"date": day, "assignments": peek_day(data, day),
                    "sections": ASSIGNMENT_SECTIONS,
                    "summary": summarise(data, day)["summary"]})


@bp.put("/api/board/<day>/target/<name>")
def set_target(day, name):
    """تعيين (أو شيل) الضابط المعيّن بهدف من الأهداف الثابتة الثمانية.

    الأهداف قايمة مغلقة (`board.target_row_names`) — الاسم والتصنيف
    ثابتين، فمفيش داعي لمودال الخانة العام هنا. قائد الهدف خانة محسوبة
    من منصب الضابط، بتتغيّر من صفحة بيانات الضابط مش من هنا.
    """
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    payload = json_payload()

    def mutate(data):
        ok, err = day_status.check_open(data, day)
        if not ok:
            raise AbortRequest((jsonify({"error": err}), 409))
        _row, error, status = set_target_officers(
            data, day, name, payload.get("officer_ids"),
            periods=payload["periods"] if "periods" in payload else None)
        if error:
            raise AbortRequest((jsonify({"error": error}), status))
        return jsonify(build_board(data, day))

    return with_data(mutate, around(day, -1, 0))


@bp.put("/api/board/<day>/slot/<section>/<shift>")
def set_slot(day, section, shift):
    """تعيين (أو شيل) الضابط في فترة من كتلة ثابتة (ضابط عظيم الإدارة/
    الأمن/المعسكر الفرعي) — نفس فكرة `set_target` بالظبط، بس المفتاح
    (قسم، فترة) مش اسم لأن اسم الكتلة ثابت وواحد على صفّيها الاتنين.
    """
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    payload = json_payload()

    def mutate(data):
        ok, err = day_status.check_open(data, day)
        if not ok:
            raise AbortRequest((jsonify({"error": err}), 409))
        _row, error, status = set_slot_officers(
            data, day, section, shift, payload.get("officer_ids"),
            periods=payload["periods"] if "periods" in payload else None)
        if error:
            raise AbortRequest((jsonify({"error": error}), status))
        return jsonify(build_board(data, day))

    return with_data(mutate, around(day, -1, 0))


@bp.put("/api/board/<day>/department/<dept_id>")
def set_department_deputy_route(day, dept_id):
    """تعيين (أو إزالة) بديل رئيس قسم ليوم محدد من اليومية التفصيلية."""
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    payload = json_payload()
    officer_ids = payload.get("officer_ids")
    if officer_ids is None and "officer_id" in payload:
        oid = str(payload.get("officer_id") or "").strip()
        officer_ids = [oid] if oid else []

    def mutate(data):
        ok, err = day_status.check_open(data, day)
        if not ok:
            raise AbortRequest((jsonify({"error": err}), 409))
        _dept, error, status = set_department_deputy(data, day, dept_id, officer_ids)
        if error:
            raise AbortRequest((jsonify({"error": error}), status))
        return jsonify(build_board(data, day))

    return with_data(mutate, around(day, -1, 0))


@bp.put("/api/board/<day>/department/<dept_id>/coverage")
def set_department_coverage_route(day, dept_id):
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    payload = json_payload()

    def mutate(data):
        ok, err = day_status.check_open(data, day)
        if not ok:
            raise AbortRequest((jsonify({"error": err}), 409))
        _dept, error, status = set_department_coverage(
            data, day, dept_id, payload.get("mode"), payload.get("officer_ids"),
            payload.get("periods"))
        if error:
            raise AbortRequest((jsonify({"error": error}), status))
        return jsonify(build_board(data, day))

    return with_data(mutate, around(day, -1, 0))


@bp.patch("/api/board/<day>/department/<dept_id>/dedicated")
def set_department_dedicated_route(day, dept_id):
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    payload = json_payload()
    if not isinstance(payload.get("dedicated"), bool):
        return jsonify({"error": "حدد التفرغ بنعم أو لا."}), 400
    officer_id = str(payload.get("officer_id") or "").strip()

    def mutate(data):
        ok, err = day_status.check_open(data, day)
        if not ok:
            raise AbortRequest((jsonify({"error": err}), 409))
        _dept, error, status = set_department_dedicated(
            data, day, dept_id, officer_id, payload["dedicated"])
        if error:
            raise AbortRequest((jsonify({"error": error}), status))
        return jsonify(build_board(data, day))

    return with_data(mutate, around(day, -1, 0))


@bp.get("/api/board/<day>/confirm")
def get_confirm(day):
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    return jsonify(confirm_lib.state_of(load_data([day]), day))


@bp.get("/api/board/unconfirmed")
def unconfirmed_days():
    """List recorded daily rosters that have not been confirmed yet."""
    data = load_data(ALL_DAYS)
    days = []
    for day in Repos(data).days.assignment_dates():
        state = confirm_lib.state_of(data, day)
        if not state.get("confirmed") or state.get("pending"):
            days.append({"day": day, **state})
    return jsonify({"days": days, "count": len(days)})


@bp.post("/api/board/confirm-unconfirmed")
def confirm_unconfirmed_days():
    """Confirm every requested recorded roster that is still unconfirmed.

    This explicit archive operation may include historical days that are
    auto-closed; confirmation records an audit snapshot without changing the
    roster itself.
    """
    payload = json_payload()
    # اسم المؤكّد من الجلسة فقط؛ أي حقل قديم في الجسم بيتتجاهل تمامًا.
    by = current_actor()["display_name"]
    requested = payload.get("days")
    if requested is not None and not isinstance(requested, list):
        return jsonify({"error": "قائمة الأيام يجب أن تكون قائمة."}), 400

    def mutate(data):
        available = set(Repos(data).days.assignment_dates())
        candidates = sorted(available if requested is None else
                            {str(day).strip() for day in requested if str(day).strip()})
        to_confirm = []
        for day in candidates:
            if day not in available:
                continue
            state = confirm_lib.state_of(data, day)
            if state.get("confirmed") and not state.get("pending"):
                continue
            to_confirm.append(day)

        uncovered = []
        for day in to_confirm:
            missing = missing_department_coverage(data, day)
            if missing:
                uncovered.append((day, missing))
        if uncovered:
            details = "؛ ".join(f"{d}: {'، '.join(names)}" for d, names in uncovered)
            raise AbortRequest((jsonify({
                "error": f"لا يمكن التأكيد الجماعي لوجود أقسام بدون تغطية — {details}.",
                "uncovered": [{"day": d, "departments": names} for d, names in uncovered],
            }), 409))

        summaries = []
        for day in to_confirm:
            summary, events = confirm_lib.confirm_day(data, day, by)
            target_defaults.refresh_after_confirmation(data, day)
            for ev in events:
                changes.record(data, ev["entity"], ev["entity_id"], ev["action"],
                               before=ev["before"], after=ev["after"], text=ev["text"],
                               day=day, ts=summary["at"])
            changes.record(data, "day_confirm", day, "confirm", after=dict(summary),
                           text=f"تأكيد جماعي ليومية {day}", day=day, ts=summary["at"])
            summaries.append(summary)
        return jsonify({"confirmed": summaries, "count": len(summaries)})

    return with_data(mutate, ALL_DAYS)


@bp.post("/api/board/<day>/confirm")
def confirm_day(day):
    """تأكيد اليومية — بيعتمد الحالي وبيسجّل الفرق عن آخر تأكيد.

    مسموح يتعمل أكتر من مرة في اليوم؛ التأكيد اللي مالوش فرق بيتسجّل
    كـ«إعادة تأكيد» عشان يفضل واضح إن حد راجع اليومية الساعة دي.
    """
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    # اسم المؤكّد من الجلسة فقط؛ العميل مايقدرش ينتحل اسم حد تاني.
    by = current_actor()["display_name"]

    def mutate(data):
        ok, err = day_status.check_open(data, day)
        if not ok:
            raise AbortRequest((jsonify({"error": err}), 409))
        missing = missing_department_coverage(data, day)
        if missing:
            raise AbortRequest((jsonify({
                "error": f"لا يمكن تأكيد اليومية لعدم وجود تغطية للأقسام التالية: {'، '.join(missing)}.",
                "missing_departments": missing,
            }), 409))
        summary, events = confirm_lib.confirm_day(data, day, by)
        # البذر والتحديث التلقائي مسودة صامتة؛ سجل التغييرات يفضل خاص
        # باليومية التي أكدها المشغّل فقط.
        target_defaults.refresh_after_confirmation(data, day)
        for ev in events:
            changes.record(data, ev["entity"], ev["entity_id"], ev["action"],
                           before=ev["before"], after=ev["after"], text=ev["text"],
                           day=day, ts=summary["at"])
        if summary["first"]:
            note = f"تأكيد أول ليومية {day} — عدد الخدمات: {summary['count']}"
        elif not summary["changes"]:
            note = f"إعادة تأكيد ليومية {day} — بلا أي تغيير"
        else:
            note = f"تأكيد يومية {day} — عدد التغييرات: {summary['changes']}"
        changes.record(data, "day_confirm", day, "confirm", after=dict(summary),
                       text=note, day=day, ts=summary["at"])
        return jsonify(summary), 201

    # اليوم، واليوم التالي (بذر أهدافه من التأكيد ده)، واللقطات القديمة
    # اللي هتتشال من `day_confirm`
    def scope(view):
        return [*around(day, 1), *confirm_lib.snapshot_scope(view.index, day)]

    return with_data(mutate, scope)


@bp.delete("/api/assignments/<day>")
def clear_day(day):
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    clear_states = request.args.get("clear_states") == "1"

    def mutate(data):
        ok, lock_err = day_status.check_open(data, day)
        if not ok:
            raise AbortRequest((jsonify({"error": lock_err}), 409))
        days = Repos(data).days
        loaded = days.get(day)
        count = len(loaded.assignments)
        loaded.assignments = []
        if clear_states:
            loaded.officer_states = {}
        days.save(loaded)
        if clear_states:
            # الحالات الممتدة اللي اتسجّلت بداية من اليوم ده جزء من حالاته
            from ..status_periods import drop_starting_on
            drop_starting_on(data, day)
        return jsonify({"ok": True, "deleted": count, "states_cleared": clear_states})

    return with_data(mutate, [day])

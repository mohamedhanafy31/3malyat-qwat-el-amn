from datetime import date, timedelta
from io import BytesIO
import json

from flask import Blueprint, jsonify, request, send_file

from .. import day_status
from .. import departments as lib
from ..register_export import build_register_docx, register_file_name
from ..store import AbortRequest, load_data, stale_revision, with_data
from ..utils import canonical_day, json_payload

bp = Blueprint("departments", __name__)


@bp.get("/api/departments/<dept_id>/leadership-report")
def department_leadership_report(dept_id):
    from_day = canonical_day(request.args.get("from", ""))
    to_day = canonical_day(request.args.get("to", ""))
    if not from_day or not to_day or from_day > to_day:
        return jsonify({"error": "حدد فترة أيام صحيحة لعرض تشغيل رئاسة القسم."}), 400
    if to_day > day_status.today_iso():
        return jsonify({"error": "لا يمكن عرض تشغيل أيام مستقبلية."}), 400
    start, end = date.fromisoformat(from_day), date.fromisoformat(to_day)
    span = (end - start).days
    if span > 3660:
        return jsonify({"error": "الحد الأقصى للفترة عشر سنوات؛ اختر فترة أقصر."}), 400
    days = [(start + timedelta(days=offset)).isoformat() for offset in range(span + 1)]
    result = lib.leadership_report(load_data(days), dept_id, from_day, to_day)
    if result is None:
        return jsonify({"error": "القسم غير موجود في السجل."}), 404
    return jsonify(result)


@bp.get("/api/departments/<day>")
def get_departments(day):
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    return jsonify(lib.view(load_data(()), day))


@bp.get("/api/departments/export.docx")
def export_departments():
    day = canonical_day(request.args.get("day", ""))
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    payload = lib.view(load_data(()), day)
    officers = {p["id"]: p for p in payload["officers"]}

    def officer_label(oid, fallback=None):
        p = officers.get(oid) or fallback
        if not p:
            return ""
        return f"{p.get('role', '')}/ {p.get('name', '')}" if p.get("role") else p.get("name", "")

    rows = []
    for dept in payload["departments"]:
        head_label = officer_label(dept.get("head_id"), dept.get("head")) or "شاغر"
        archived_members = {m["id"]: m for m in dept.get("members") or []}
        members_label = "، ".join(filter(None, (officer_label(mid, archived_members.get(mid))
                                               for mid in dept.get("member_ids") or []))) or "—"
        state = "في الأرشيف" if dept.get("retired") else "حالي"
        rows.append([dept.get("name", ""), head_label, members_label, state])

    d = date.fromisoformat(day)
    months = ("", "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
              "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")
    content = build_register_docx(
        "الأقسام والمناصب",
        [("القسم", 1.8), ("رئيس القسم", 2.0), ("أعضاء القسم", 2.4), ("الحالة", 0.9)],
        rows,
        subtitle=f"تاريخ السريان: {d.day} {months[d.month]} {d.year}",
    )
    return send_file(
        BytesIO(content),
        as_attachment=True,
        download_name=register_file_name("الأقسام والمناصب", day),
        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


@bp.put("/api/departments/<day>")
def put_departments(day):
    day = canonical_day(day)
    if not day:
        return jsonify({"error": "تاريخ غير صحيح."}), 400
    if day < day_status.today_iso():
        return jsonify({"error": "لا يمكن تعديل الأقسام بتاريخ سابق. يمكنك عرضه فقط."}), 409
    body = json_payload()

    def mutate(data):
        stale = stale_revision(data, body.get("revision"), ())
        if stale:
            raise AbortRequest((jsonify({
                "code": "stale_revision",
                "revision": stale,
                "error": "تغيّرت بيانات الأقسام أو الضباط؛ أعد تحميل الكشف قبل الحفظ.",
            }), 409))
        payload, error = lib.apply(data, day, body.get("departments"))
        if error:
            raise AbortRequest((jsonify({"error": error}), 400))
        return jsonify(payload)

    response = with_data(mutate, ())
    if isinstance(response, tuple):
        return response
    if response.status_code != 200:
        return response
    # _write may normalize the stored core after the mutation; return a token
    # calculated from the committed state so the next save is not falsely stale.
    fresh = lib.view(load_data(()), day)
    fresh["changed"] = response.get_json().get("changed", False)
    return jsonify(fresh)

"""اختبارات إدارة الأقسام والمناصب والتغطية اليومية في اللوحة وتصدير Word."""
from datetime import date
from io import BytesIO
from docx import Document

from backend import day_status
from backend.board import build_board
from backend.board_export import build_docx
from backend.constants import SECTION_ADMIN_WORK
from backend.store import load_data


DAY = "2026-04-10"
PREV_DAY = "2026-04-09"
NEXT_DAY = "2026-04-15"


def _add_officer(client, *, name, role="نقيب", code="10", post=""):
    r = client.post("/api/person", json={
        "type": "officer",
        "name": name,
        "role": role,
        "code": code,
        "phone": "0102",
        "join_date": "2020-01-01",
        "post": post,
    })
    assert r.status_code == 201
    return r.get_json()["id"]


def _snapshot(client, day=DAY):
    r = client.get(f"/api/departments/{day}")
    assert r.status_code == 200
    return r.get_json()


def _save(client, payload, departments, day=DAY):
    return client.put(f"/api/departments/{day}", json={
        "revision": payload["revision"],
        "departments": departments,
    })


def test_departments_page_nav_and_officers_command_relocation(client, anon_client):
    assert anon_client.get(f"/api/departments/{DAY}").status_code == 401
    assert anon_client.put(f"/api/board/{DAY}/department/DEPT-001", json={"officer_ids": []}).status_code == 401

    html = client.get("/departments").get_data(as_text=True)
    assert 'data-page="departments"' in html
    assert 'href="/departments"' in html
    assert 'id="leadershipSlots"' in html
    assert client.get("/api/bootstrap/departments").status_code == 200

    officers_html = client.get("/officers").get_data(as_text=True)
    assert 'id="commandBar"' not in officers_html


def test_empty_catalog_compatibility_and_non_persisted_proposals(client):
    _add_officer(client, name="ضابط عمليات", code="11", post="رئيس قسم العمليات")
    _add_officer(client, name="ضابط تعيينات", code="12", post="ضابط بقسم التعيينات")

    snap = _snapshot(client, DAY)
    assert snap["departments"] == []
    assert snap["has_saved_catalog"] is False
    assert any(p["name"] == "قسم العمليات" and p["proposed"] for p in snap["proposals"])

    # المقترح لا يُحفظ تلقائيًا ولا يغيّر اللوحة
    data = load_data(())
    assert not data.get("department_history")
    board = build_board(data, DAY)
    admin_sec = next(s for s in board["sections"] if s["name"] == SECTION_ADMIN_WORK)
    assert "departments" not in admin_sec


def test_dated_add_rename_retire_multi_membership_and_validation(client):
    off3 = _add_officer(client, name="سعيد حسن", code="13", post="عمل حر")
    snap = _snapshot(client, DAY)

    # رفض التكرار أو تعيين الرئيس عضوًا في نفس القسم أو ضابط غير موجود
    assert _save(client, snap, [
        {"name": "قسم التعيينات", "head_id": "OFF-001", "member_ids": ["OFF-001"]},
    ]).status_code == 400
    assert _save(client, snap, [
        {"name": "قسم التعيينات", "head_id": "OFF-001", "member_ids": []},
        {"name": "قسم التعيينات", "head_id": "OFF-002", "member_ids": []},
    ]).status_code == 400
    assert _save(client, snap, [
        {"name": "قسم التعيينات", "head_id": "OFF-999", "member_ids": []},
    ]).status_code == 400

    # حفظ قسمين مع عضوية متعددة (OFF-001 رئيس قسمين، OFF-002 عضو منفصل)
    r = _save(client, snap, [
        {"name": "قسم التعيينات", "head_id": "OFF-001", "member_ids": ["OFF-002"]},
        {"name": "قسم العلاقات", "head_id": "OFF-001", "member_ids": [off3]},
    ])
    assert r.status_code == 200
    saved = r.get_json()
    assert len(saved["departments"]) == 2
    dept1_id = saved["departments"][0]["id"]
    dept2_id = saved["departments"][1]["id"]

    # رفض revision قديم
    assert _save(client, snap, [
        {"id": dept1_id, "name": "قسم التعيينات", "head_id": "OFF-001", "member_ids": ["OFF-002"]},
        {"id": dept2_id, "name": "قسم العلاقات", "head_id": "OFF-001", "member_ids": [off3]},
    ]).status_code == 409

    # رفض إسقاط قسم محفوظ أو إرسال معرّف مكرر أو غير معروف
    snap_current = _snapshot(client, DAY)
    assert _save(client, snap_current, [
        {"id": dept1_id, "name": "قسم التعيينات", "head_id": "OFF-001", "member_ids": ["OFF-002"]},
    ]).status_code == 400
    assert _save(client, snap_current, [
        {"id": dept1_id, "name": "قسم التعيينات", "head_id": "OFF-001", "member_ids": ["OFF-002"]},
        {"id": dept1_id, "name": "قسم العلاقات", "head_id": "OFF-001", "member_ids": [off3]},
    ]).status_code == 400
    assert _save(client, snap_current, [
        {"id": dept1_id, "name": "قسم التعيينات", "head_id": "OFF-001", "member_ids": ["OFF-002"]},
        {"id": dept2_id, "name": "قسم العلاقات", "head_id": "OFF-001", "member_ids": [off3]},
        {"id": "DEPT-UNKNOWN", "name": "قسم جديد", "head_id": None, "member_ids": []},
    ]).status_code == 400

    # اليوم السابق لبداية التسجيل يظل فارغًا
    assert _snapshot(client, PREV_DAY)["departments"] == []

    # إعادة تسمية وإيقاف من تاريخ لاحق مع حفظ التاريخ القديم
    snap2 = _snapshot(client, NEXT_DAY)
    r2 = _save(client, snap2, [
        {"id": dept1_id, "name": "قسم التعيينات والشئون", "head_id": "OFF-001", "member_ids": ["OFF-002"]},
        {"id": dept2_id, "name": "قسم العلاقات", "head_id": "OFF-001", "member_ids": [off3], "retired": True},
    ], day=NEXT_DAY)
    assert r2.status_code == 200
    assert _snapshot(client, DAY)["departments"][0]["name"] == "قسم التعيينات"
    assert _snapshot(client, NEXT_DAY)["departments"][0]["name"] == "قسم التعيينات والشئون"
    assert _snapshot(client, NEXT_DAY)["departments"][1]["retired"] is True


def test_board_coverage_absent_head_explicit_deputy_and_word_export(client, monkeypatch):
    off3 = _add_officer(client, name="طارق محمود", code="14")
    # OFF-001 لديه راحة في 2026-01-10 في FIXTURE_DATA؛ نجعل يومنا 2026-01-10
    test_day = "2026-01-10"
    snap = _snapshot(client, test_day)
    r = _save(client, snap, [
        {"name": "قسم التعيينات", "head_id": "OFF-001", "member_ids": ["OFF-002"]},
        {"name": "قسم التدريب", "head_id": off3, "member_ids": []},
    ], day=test_day)
    assert r.status_code == 200
    depts = r.get_json()["departments"]
    assign_dept_id = depts[0]["id"]

    # 1) بدون بديل: OFF-001 في راحة -> بدون تغطية ولا يُختار OFF-002 تلقائيًا؛ off3 متواجد -> يغطي التدريب
    board = client.get(f"/api/board/{test_day}").get_json()
    admin = next(s for s in board["sections"] if s["name"] == SECTION_ADMIN_WORK)
    d_assign = next(d for d in admin["departments"] if d["id"] == assign_dept_id)
    d_train = next(d for d in admin["departments"] if d["name"] == "قسم التدريب")
    assert d_assign["head_available"] is False
    assert d_assign["covering"] is None
    assert d_assign["missing_coverage"] is True
    assert d_assign["members"][0]["id"] == "OFF-002"
    assert d_train["head_available"] is True
    assert d_train["covering"]["id"] == off3
    assert d_train["missing_coverage"] is False

    # 2) تعيين أكثر من ضابط كبديل مرفوض
    assert client.put(f"/api/board/{test_day}/department/{assign_dept_id}",
                      json={"officer_ids": ["OFF-002", off3]}).status_code == 400

    # 3) تعيين بديل صريح (OFF-002)
    r_dep = client.put(f"/api/board/{test_day}/department/{assign_dept_id}",
                       json={"officer_ids": ["OFF-002"]})
    assert r_dep.status_code == 200
    admin2 = next(s for s in r_dep.get_json()["sections"] if s["name"] == SECTION_ADMIN_WORK)
    d_assign2 = next(d for d in admin2["departments"] if d["id"] == assign_dept_id)
    assert d_assign2["covering"]["id"] == "OFF-002"
    assert d_assign2["coverage_source"] == "deputy"
    assert d_assign2["missing_coverage"] is False
    monkeypatch.setattr(day_status, "today_iso", lambda: test_day)
    report = client.get(f"/api/departments/{assign_dept_id}/leadership-report?from={test_day}&to={test_day}")
    assert report.status_code == 200
    assert report.get_json()["rows"][0]["coverage_source"] == "deputy"
    assert report.get_json()["rows"][0]["covering"]["id"] == "OFF-002"

    # 4) تصدير Word يعرض التغطية بدون تكرار صف الضابط عند تعدد المسئوليات
    client.patch("/api/command", json={"مدير الإدارة": off3})
    data = load_data((test_day,))
    doc = Document(build_docx(build_board(data, test_day)))
    all_text = "\n".join(cell.text for tbl in doc.tables for row in tbl.rows for cell in row.cells)
    assert "طارق محمود" in all_text
    assert all_text.count("طارق محمود") == 1
    assert "مدير الإدارة" in all_text
    # صيغة اليوميات القديمة: «متابعة اعمال X» من غير كلمة «قسم»
    assert "متابعة اعمال التدريب" in all_text
    assert "متابعة اعمال التعيينات" in all_text
    assert "رئيس قسم التدريب" not in all_text

    # 5) مسح البديل يعيد حالة بدون تغطية، ويُرفض على يوم مغلق
    assert client.put(f"/api/board/{test_day}/department/{assign_dept_id}",
                      json={"officer_ids": []}).status_code == 200
    assert client.post(f"/api/day-status/{test_day}/close", json={}).status_code == 201
    assert client.put(f"/api/board/{test_day}/department/{assign_dept_id}",
                      json={"officer_ids": ["OFF-002"]}).status_code == 409


def test_structural_post_protection_and_free_text_preserved_for_nonmembers(client, monkeypatch):
    monkeypatch.setattr(day_status, "today_iso", lambda: DAY)
    free_off = _add_officer(client, name="ضابط غير منتمي", code="15", post="عمل خاص")
    snap = _snapshot(client, DAY)
    assert _save(client, snap, [
        {"name": "قسم التعيينات", "head_id": "OFF-001", "member_ids": ["OFF-002"]},
    ], day=DAY).status_code == 200

    # الضابط المعيّن هيكليًا: الدور التلقائي يفضل، والنص الحر بيتضاف عليه
    r = client.patch("/api/person/OFF-001", json={"post": "تعديل عشوائي"})
    assert r.status_code == 200
    assert r.get_json()["post"] == "رئيس قسم التعيينات + تعديل عشوائي"
    # محاولة كتابة الدور الهيكلي بالإيد ما بتكرّرهوش ولا بتغيّره
    r = client.patch("/api/person/OFF-002", json={"post": "رئيس قسم التعيينات"})
    assert r.get_json()["post"] == "ضابط بقسم التعيينات"
    assert client.patch("/api/person/OFF-001", json={"phone": "010999"}).status_code == 200

    # غير المنتمي يحتفظ بحرية تعديل post
    r = client.patch(f"/api/person/{free_off}", json={"post": "مهمة خاصة"})
    assert r.status_code == 200
    assert r.get_json()["post"] == "مهمة خاصة"

    # تعديل بتاريخ سابق مرفوض
    assert _save(client, _snapshot(client, DAY), [], day=PREV_DAY).status_code == 409


def test_medical_and_research_head_rest_deputy_validation_and_audit(client):
    med_head = _add_officer(client, name="طبيب رئيس", code="21")
    res_head = _add_officer(client, name="بحث رئيس", code="22")
    deputy_off = _add_officer(client, name="بديل متاح", code="23")
    test_day = "2026-02-10"

    assert client.patch("/api/command-groups", json={"طبي": [med_head], "بحث": [res_head]}).status_code == 200
    snap = _snapshot(client, test_day)
    r = _save(client, snap, [
        {"name": "قسم العيادة", "head_id": med_head, "member_ids": []},
        {"name": "قسم التحريات", "head_id": res_head, "member_ids": []},
    ], day=test_day)
    assert r.status_code == 200
    depts = r.get_json()["departments"]
    clinic_id, res_id = depts[0]["id"], depts[1]["id"]

    # راحة طبية للرئيس الطبي + راحة فعلية للرئيس البحثي
    assert client.put(f"/api/duty/{test_day}/{med_head}", json={"medical_state": "راحة"}).status_code == 200
    assert client.post("/api/leaves", json={
        "person_id": res_head, "type": "أسبوعية", "start": test_day, "end": test_day,
    }).status_code == 201

    board = client.get(f"/api/board/{test_day}").get_json()
    admin = next(s for s in board["sections"] if s["name"] == SECTION_ADMIN_WORK)
    d_clinic = next(d for d in admin["departments"] if d["id"] == clinic_id)
    d_res = next(d for d in admin["departments"] if d["id"] == res_id)
    assert d_clinic["head_available"] is False
    assert d_clinic["missing_coverage"] is True
    assert d_res["head_available"] is False
    assert d_res["missing_coverage"] is True

    # رفض اختيار الرئيس نفسه أو ضابط غائب كبديل، ولا يُسجل في change_log
    before_logs = len([e for e in load_data(())["change_log"] if e.get("entity") == "department_deputy"])
    assert client.put(f"/api/board/{test_day}/department/{clinic_id}", json={"officer_ids": [med_head]}).status_code == 400
    assert client.put(f"/api/board/{test_day}/department/{clinic_id}", json={"officer_ids": [res_head]}).status_code == 400
    assert len([e for e in load_data(())["change_log"] if e.get("entity") == "department_deputy"]) == before_logs

    # تعيين بديل متاح يسجل في change_log
    assert client.put(f"/api/board/{test_day}/department/{clinic_id}", json={"officer_ids": [deputy_off]}).status_code == 200
    after_logs = [e for e in load_data(())["change_log"] if e.get("entity") == "department_deputy"]
    assert len(after_logs) == before_logs + 1
    assert after_logs[-1]["after"] == deputy_off

    # إذا أصبح البديل غائبًا لاحقًا: لا يُعرض قائمًا بالعمل وتظهر missing_coverage دون حذف اختياره
    assert client.post("/api/leaves", json={
        "person_id": deputy_off, "type": "أسبوعية", "start": test_day, "end": test_day,
    }).status_code == 201
    board2 = client.get(f"/api/board/{test_day}").get_json()
    admin2 = next(s for s in board2["sections"] if s["name"] == SECTION_ADMIN_WORK)
    d_clinic2 = next(d for d in admin2["departments"] if d["id"] == clinic_id)
    assert d_clinic2["deputy"]["id"] == deputy_off
    assert d_clinic2["deputy_available"] is False
    assert d_clinic2["covering"] is None
    assert d_clinic2["missing_coverage"] is True


def test_member_daily_admin_work_merging_and_absent_exclusion(client):
    head = _add_officer(client, name="رئيس متواجد", code="31")
    mem_avail = _add_officer(client, name="عضو متواجد", code="32")
    mem_absent = _add_officer(client, name="عضو غائب", code="33")
    test_day = "2026-03-10"

    assert client.patch("/api/command", json={"وكيل الإدارة": mem_avail}).status_code == 200
    assert client.post("/api/leaves", json={
        "person_id": mem_absent, "type": "أسبوعية", "start": test_day, "end": test_day,
    }).status_code == 201

    snap = _snapshot(client, test_day)
    assert _save(client, snap, [
        {"name": "قسم التعيينات", "head_id": head, "member_ids": [mem_avail, mem_absent]},
        {"name": "قسم العلاقات", "head_id": head, "member_ids": [mem_avail]},
    ], day=test_day).status_code == 200

    board = client.get(f"/api/board/{test_day}").get_json()
    admin = next(s for s in board["sections"] if s["name"] == SECTION_ADMIN_WORK)
    avail_rows = [r for r in admin["rows"] if r["id"] == mem_avail]
    absent_rows = [r for r in admin["rows"] if r["id"] == mem_absent]
    assert len(avail_rows) == 1
    assert "وكيل الإدارة" in avail_rows[0]["text"]
    # العضو العادي ما بيتحطش في اليومية بصفته عضو؛ اللي بيظهر رئيس القسم
    assert "ضابط بقسم" not in avail_rows[0]["text"]
    assert absent_rows == []

    doc = Document(build_docx(build_board(load_data((test_day,)), test_day)))
    all_text = "\n".join(cell.text for tbl in doc.tables for row in tbl.rows for cell in row.cells)
    assert "ضابط بقسم" not in all_text
    assert "متابعة اعمال التعيينات والعلاقات" in all_text
    assert "عضو غائب" not in [r["name"] for r in admin["rows"]]


def test_dated_command_and_groups_on_departments_page(client, monkeypatch):
    monkeypatch.setattr(day_status, "today_iso", lambda: DAY)
    off3 = _add_officer(client, name="قائد مستقبلي", code="41")
    snap_today = _snapshot(client, DAY)

    assert client.patch("/api/command", json={"مدير الإدارة": "OFF-001"}).status_code == 200
    snap_today = _snapshot(client, DAY)
    assert client.patch("/api/command", json={"مدير الإدارة": off3, "day": NEXT_DAY, "revision": snap_today["revision"]}).status_code == 200
    assert client.patch("/api/command-groups", json={"طبي": ["OFF-002"], "day": NEXT_DAY}).status_code == 200

    # اليوم الحالي يظل على القائد السابق؛ المستقبل يرى التغيير؛ الماضي مرفوض
    assert _snapshot(client, DAY)["command"]["مدير الإدارة"] == "OFF-001"
    assert _snapshot(client, NEXT_DAY)["command"]["مدير الإدارة"] == off3
    assert _snapshot(client, DAY)["command_groups"]["طبي"] == []
    assert _snapshot(client, NEXT_DAY)["command_groups"]["طبي"] == ["OFF-002"]
    assert client.patch("/api/command", json={"مدير الإدارة": off3, "day": PREV_DAY}).status_code == 409
    assert client.patch("/api/command", json={"مدير الإدارة": off3, "day": NEXT_DAY, "revision": "stale"}).status_code == 409


def test_confirmation_allows_uncovered_departments_single_and_bulk(client):
    head_absent = _add_officer(client, name="رئيس غائب", code="51")
    head_present = _add_officer(client, name="رئيس متواجد", code="52")
    deputy_off = _add_officer(client, name="بديل مؤقت", code="53")
    day1 = "2026-05-10"
    day2 = "2026-05-11"

    # يوم بلا دليل أقسام محفوظ يؤكد بشكل طبيعي
    assert client.post("/api/assignments/2026-05-09", json={"section": "الخدمات أساسية", "name": "بوابة", "kind": "داخلية"}).status_code == 201
    assert client.post("/api/board/2026-05-09/confirm", json={}).status_code == 201

    # حفظ قسمين من day1؛ كل يوم فيه رئيس قسم مختلف غائب، ولا يوجد بديل.
    assert client.post("/api/leaves", json={
        "person_id": head_absent, "type": "أسبوعية", "start": day1, "end": day1,
    }).status_code == 201
    assert client.post("/api/leaves", json={
        "person_id": head_present, "type": "أسبوعية", "start": day2, "end": day2,
    }).status_code == 201
    snap = _snapshot(client, day1)
    r = _save(client, snap, [
        {"name": "قسم التعيينات", "head_id": head_absent, "member_ids": []},
        {"name": "قسم التدريب", "head_id": head_present, "member_ids": []},
    ], day=day1)
    assert r.status_code == 200
    dept_assign_id = r.get_json()["departments"][0]["id"]

    # تسجيل خدمة في day1 و day2 حتى يظهرا في التأكيد الجماعي
    assert client.post(f"/api/assignments/{day1}", json={"section": "الخدمات أساسية", "name": "خدمة 1", "kind": "داخلية"}).status_code == 201
    assert client.post(f"/api/assignments/{day2}", json={"section": "الخدمات أساسية", "name": "خدمة 2", "kind": "داخلية"}).status_code == 201

    # القسم يظل ظاهرًا بدون تغطية، لكن ذلك لا يمنع تأكيد اليومية فرديًا.
    board_day1 = client.get(f"/api/board/{day1}").get_json()
    day1_admin = next(s for s in board_day1["sections"] if s["name"] == SECTION_ADMIN_WORK)
    day1_assign = next(d for d in day1_admin["departments"] if d["id"] == dept_assign_id)
    assert day1_assign["missing_coverage"] is True
    r_single = client.post(f"/api/board/{day1}/confirm", json={})
    assert r_single.status_code == 201
    assert client.get(f"/api/board/{day1}/confirm").get_json()["confirmed"] is True

    # اليوم الثاني فيه قسم آخر بلا تغطية، والتأكيد الجماعي لا يرفضه.
    unconfirmed = client.get("/api/board/unconfirmed").get_json()["days"]
    day2_state = next(row for row in unconfirmed if row["day"] == day2)
    assert "قسم التدريب" in day2_state["missing_departments"]
    r_bulk = client.post("/api/board/confirm-unconfirmed", json={"days": [day2, day1]})
    assert r_bulk.status_code == 200
    assert r_bulk.get_json()["count"] == 1
    assert client.get(f"/api/board/{day2}/confirm").get_json()["confirmed"] is True

    # تعيين بديل لاحقًا يعيد اليومية لحالة تغييرات معلقة، ويمكن تأكيدها ثانية.
    assert client.put(f"/api/board/{day1}/department/{dept_assign_id}", json={"officer_ids": [deputy_off]}).status_code == 200
    assert client.post(f"/api/board/{day1}/confirm", json={}).status_code == 201
    assert client.get(f"/api/board/{day1}/confirm").get_json()["confirmed"] is True
    assert client.get(f"/api/board/{day2}/confirm").get_json()["confirmed"] is True

    # البديل محفوظ لليوم فقط، لكن الرئيس المتواجد هو المسؤول أولًا حتى إن وُجد اختيار قديم لبديل.
    assert client.put(f"/api/board/{day2}/department/{dept_assign_id}",
                      json={"officer_ids": [deputy_off]}).status_code == 200
    board_day2 = client.get(f"/api/board/{day2}").get_json()
    day2_admin = next(s for s in board_day2["sections"] if s["name"] == SECTION_ADMIN_WORK)
    day2_assign = next(d for d in day2_admin["departments"] if d["id"] == dept_assign_id)
    assert day2_assign["coverage_source"] == "head"
    assert day2_assign["covering"]["id"] == head_absent

    # غياب البديل لاحقًا يعيد القسم إلى «بدون تغطية» دون منع إعادة التأكيد.
    assert client.post("/api/leaves", json={
        "person_id": deputy_off, "type": "أسبوعية", "start": day1, "end": day1,
    }).status_code == 201
    assert client.post(f"/api/board/{day1}/confirm", json={}).status_code == 201


def test_medical_search_member_excluded_from_admin_main_rows_but_shown_in_department_subtable(client):
    head = _add_officer(client, name="رئيس قسم", code="61")
    med_member = _add_officer(client, name="عضو طبي", code="62")
    search_member = _add_officer(client, name="عضو بحث", code="63")
    test_day = "2026-06-10"

    assert client.patch("/api/command-groups", json={"طبي": [med_member], "بحث": [search_member]}).status_code == 200
    snap = _snapshot(client, test_day)
    assert _save(client, snap, [
        {"name": "قسم التعيينات", "head_id": head, "member_ids": [med_member, search_member]},
    ], day=test_day).status_code == 200

    board = client.get(f"/api/board/{test_day}").get_json()
    admin = next(s for s in board["sections"] if s["name"] == SECTION_ADMIN_WORK)
    main_ids = {r["id"] for r in admin["rows"]}
    assert med_member not in main_ids
    assert search_member not in main_ids
    dept_member_ids = {m["id"] for m in admin["departments"][0]["members"]}
    assert {med_member, search_member} == dept_member_ids


def test_archived_department_keeps_history_and_new_addition_gets_new_id(client, monkeypatch):
    monkeypatch.setattr(day_status, "today_iso", lambda: "2026-04-10")
    snap = _snapshot(client, "2026-04-10")
    first = _save(client, snap, [{"name": "قسم التعيينات", "head_id": "OFF-001", "member_ids": []}],
                  day="2026-04-10")
    assert first.status_code == 200
    old = first.get_json()["departments"][0]
    assert old["created_on"] == "2026-04-10"

    monkeypatch.setattr(day_status, "today_iso", lambda: "2026-04-12")
    archived = _save(client, _snapshot(client, "2026-04-12"), [
        {"id": old["id"], "name": old["name"], "head_id": old["head_id"],
         "member_ids": [], "retired": True},
    ], day="2026-04-12")
    assert archived.status_code == 200
    assert archived.get_json()["departments"][0]["retired"] is True
    assert next(s for s in client.get("/api/board/2026-04-10").get_json()["sections"]
                if s["name"] == SECTION_ADMIN_WORK)["departments"][0]["id"] == old["id"]
    assert "departments" not in next(s for s in client.get("/api/board/2026-04-12").get_json()["sections"]
                                     if s["name"] == SECTION_ADMIN_WORK)

    # إعادة الإضافة سجل جديد؛ القديم يبقى في الأرشيف ولا يعود لتشغيل الأيام الجديدة.
    monkeypatch.setattr(day_status, "today_iso", lambda: "2026-04-13")
    again = _save(client, _snapshot(client, "2026-04-13"), [
        {"id": old["id"], "name": old["name"], "head_id": old["head_id"],
         "member_ids": [], "retired": True},
        {"name": "قسم التعيينات", "head_id": "OFF-002", "member_ids": []},
    ], day="2026-04-13")
    assert again.status_code == 200
    new = next(d for d in again.get_json()["departments"] if not d["retired"])
    assert new["id"] != old["id"]
    assert new["created_on"] == "2026-04-13"

    old_report = client.get(f"/api/departments/{old['id']}/leadership-report?from=2026-04-10&to=2026-04-13")
    assert old_report.status_code == 200
    assert [r["day"] for r in old_report.get_json()["rows"]] == ["2026-04-10", "2026-04-11"]
    new_report = client.get(f"/api/departments/{new['id']}/leadership-report?from=2026-04-10&to=2026-04-13")
    assert [r["day"] for r in new_report.get_json()["rows"]] == ["2026-04-13"]
    assert client.get(f"/api/departments/{old['id']}/leadership-report?from=2026-04-13&to=2026-04-10").status_code == 400
    assert client.get(f"/api/departments/{old['id']}/leadership-report?from=2026-04-10&to=2026-04-14").status_code == 400


def test_archiving_on_creation_day_keeps_archive_identity(client, monkeypatch):
    monkeypatch.setattr(day_status, "today_iso", lambda: DAY)
    saved = _save(client, _snapshot(client, DAY), [
        {"name": "قسم مؤقت", "head_id": "OFF-001", "member_ids": []},
    ])
    assert saved.status_code == 200
    item = saved.get_json()["departments"][0]
    # نفس نسخة الحفظ الأول تصلح للحفظ التالي مباشرةً، دون خطأ revision زائف.
    archived = _save(client, saved.get_json(), [
        {"id": item["id"], "name": item["name"], "head_id": item["head_id"],
         "member_ids": [], "retired": True},
    ])
    assert archived.status_code == 200
    assert archived.get_json()["departments"][0]["created_on"] == DAY
    report = client.get(f"/api/departments/{item['id']}/leadership-report?from={DAY}&to={DAY}")
    assert report.status_code == 200
    assert report.get_json()["rows"] == []


def test_department_daily_override_dedication_and_service_projection(client):
    head = _add_officer(client, name="رئيس القسم", code="91")
    deputy = _add_officer(client, name="القائم بالقسم", code="92")
    day = "2026-07-10"
    saved = _save(client, _snapshot(client, day), [
        {"name": "قسم التعيينات", "head_id": head, "member_ids": []},
    ], day=day)
    assert saved.status_code == 200
    dept_id = saved.get_json()["departments"][0]["id"]

    def sections(response):
        board = response.get_json()
        admin = next(s for s in board["sections"] if s["name"] == SECTION_ADMIN_WORK)
        net = next(s for s in board["sections"] if s["name"] == "الصافي")
        return admin, net

    admin, net = sections(client.get(f"/api/board/{day}"))
    assert admin["departments"][0]["covering"]["id"] == head
    assert head in {r["id"] for r in net["rows"]}

    changed = client.put(f"/api/board/{day}/department/{dept_id}/coverage", json={
        "mode": "deputy", "officer_ids": [deputy]})
    assert changed.status_code == 200
    admin, net = sections(changed)
    assert admin["departments"][0]["covering"]["id"] == deputy
    assert deputy in {r["id"] for r in net["rows"]}

    dedicated = client.patch(f"/api/board/{day}/department/{dept_id}/dedicated", json={
        "officer_id": deputy, "dedicated": True})
    assert dedicated.status_code == 200
    admin, net = sections(dedicated)
    assert deputy not in {r["id"] for r in net["rows"]}
    assert "متابعة اعمال التعيينات" in next(r["text"] for r in admin["rows"] if r["id"] == deputy)
    assert admin["departments"][0]["coverings"][0]["dedicated"] is True
    assert client.patch(f"/api/board/{day}/department/{dept_id}/dedicated", json={
        "officer_id": head, "dedicated": True}).status_code == 400

    service = client.post(f"/api/assignments/{day}", json={
        "section": "الخدمات أساسية", "name": "خدمة بوابة", "kind": "داخلية",
        "officer_ids": [deputy]})
    assert service.status_code == 201
    admin, net = sections(client.get(f"/api/board/{day}"))
    assert deputy not in {r["id"] for r in net["rows"]}
    row = next(r for r in admin["rows"] if r["id"] == deputy)
    assert "خدمة بوابة" in row["text"]
    assert "متابعة اعمال التعيينات" in row["text"]
    assert admin["departments"][0]["coverings"][0]["has_service"] is True
    assert admin["departments"][0]["coverings"][0]["dedicated"] is False
    assert client.patch(f"/api/board/{day}/department/{dept_id}/dedicated", json={
        "officer_id": deputy, "dedicated": True}).status_code == 400


def test_department_split_with_present_head_and_report(client, monkeypatch):
    head = _add_officer(client, name="رئيس القسم", code="93")
    deputy = _add_officer(client, name="بديل القسم", code="94")
    day = "2026-08-10"
    saved = _save(client, _snapshot(client, day), [
        {"name": "قسم التعيينات", "head_id": head, "member_ids": []},
    ], day=day)
    dept_id = saved.get_json()["departments"][0]["id"]
    periods = [{"officer_id": head, "until": "16:00"},
               {"officer_id": deputy, "from": "16:00"}]
    changed = client.put(f"/api/board/{day}/department/{dept_id}/coverage", json={
        "mode": "split", "officer_ids": [head, deputy], "periods": periods})
    assert changed.status_code == 200
    admin = next(s for s in changed.get_json()["sections"] if s["name"] == SECTION_ADMIN_WORK)
    dept = admin["departments"][0]
    assert dept["coverage_source"] == "split"
    assert [item["officer"]["id"] for item in dept["coverings"]] == [head, deputy]
    assert [item["period_label"] for item in dept["coverings"]] == ["", "من 4م"]
    assert dept["missing_coverage"] is False
    monkeypatch.setattr(day_status, "today_iso", lambda: day)
    report = client.get(f"/api/departments/{dept_id}/leadership-report?from={day}&to={day}")
    assert report.status_code == 200
    assert report.get_json()["rows"][0]["coverage_source"] == "split"
    doc = Document(build_docx(build_board(load_data((day,)), day)))
    all_text = "\n".join(cell.text for tbl in doc.tables for tr in tbl.rows for cell in tr.cells)
    assert "من 4م" in all_text and "حتى 4م" not in all_text
    text_split = client.put(f"/api/board/{day}/department/{dept_id}/coverage", json={
        "mode": "split", "periods": [{"officer_id": head, "label": "لحين وصول البديل"},
                                       {"officer_id": deputy, "label": "عقب وصول البديل"}]})
    assert text_split.status_code == 200
    text_dept = next(s for s in text_split.get_json()["sections"] if s["name"] == SECTION_ADMIN_WORK)["departments"][0]
    assert [item["period_label"] for item in text_dept["coverings"]] == ["لحين وصول البديل", "عقب وصول البديل"]
    assert client.put(f"/api/board/{day}/department/{dept_id}/coverage", json={
        "mode": "split", "periods": [{"officer_id": head, "until": "16:00"},
                                       {"officer_id": deputy, "from": "17:00"}]}).status_code == 400


def test_department_coverage_change_after_confirmation_is_pending(client):
    head = _add_officer(client, name="رئيس مؤكد", code="95")
    deputy = _add_officer(client, name="بديل مؤكد", code="96")
    day = "2026-09-10"
    saved = _save(client, _snapshot(client, day), [
        {"name": "قسم التعيينات", "head_id": head, "member_ids": []},
    ], day=day)
    dept_id = saved.get_json()["departments"][0]["id"]
    assert client.post(f"/api/board/{day}/confirm", json={}).status_code == 201
    assert client.get(f"/api/board/{day}/confirm").get_json()["pending"] is False
    assert client.put(f"/api/board/{day}/department/{dept_id}/coverage", json={
        "mode": "deputy", "officer_ids": [deputy]}).status_code == 200
    assert client.get(f"/api/board/{day}/confirm").get_json()["pending"] is True
    assert client.post(f"/api/board/{day}/confirm", json={}).status_code == 201
    assert client.get(f"/api/board/{day}/confirm").get_json()["pending"] is False


def test_department_assignments_write_the_officers_assigned_work(client, monkeypatch):
    monkeypatch.setattr(day_status, "today_iso", lambda: DAY)
    free = _add_officer(client, name="ضابط حر", code="21", post="عمل خاص")
    keeper = _add_officer(client, name="ضابط يحتفظ بنصه", code="22", post="مهمة خاصة")
    snap = _snapshot(client, DAY)
    r = _save(client, snap, [
        {"name": "قسم التعيينات", "head_id": "OFF-001", "member_ids": [keeper]},
    ])
    assert r.status_code == 200

    data = load_data(())
    by_id = {p["id"]: p for p in data["officers"]}
    # المخزّن نفسه اتحدّث (مش بس العرض) فيقراه التصدير والتوقيعات
    assert by_id["OFF-001"]["post"] == "رئيس قسم التعيينات"
    assert by_id[keeper]["post"] == "ضابط بقسم التعيينات + مهمة خاصة"
    assert by_id[free]["post"] == "عمل خاص"          # من غير قسم: نص حر زي ما هو

    # شيل العضو من القسم: يرجع نصه الحر بس
    snap = _snapshot(client, DAY)
    dept = snap["departments"][0]
    assert _save(client, snap, [
        {"id": dept["id"], "name": dept["name"], "head_id": "OFF-001", "member_ids": []},
    ]).status_code == 200
    by_id = {p["id"]: p for p in load_data(())["officers"]}
    assert by_id[keeper]["post"] == "مهمة خاصة"

    # أرشفة القسم: الرئيس يخلص دوره
    snap = _snapshot(client, DAY)
    dept = snap["departments"][0]
    assert _save(client, snap, [
        {"id": dept["id"], "name": dept["name"], "head_id": "OFF-001",
         "member_ids": [], "retired": True},
    ]).status_code == 200
    by_id = {p["id"]: p for p in load_data(())["officers"]}
    assert by_id["OFF-001"]["post"] == ""


def test_post_display_on_force_list_combines_roles_and_free_text(client, monkeypatch):
    monkeypatch.setattr(day_status, "today_iso", lambda: DAY)
    keeper = _add_officer(client, name="ضابط مركّب", code="23", post="مهمة خاصة")
    snap = _snapshot(client, DAY)
    assert _save(client, snap, [
        {"name": "قسم التدريب", "head_id": keeper, "member_ids": []},
    ]).status_code == 200
    from backend.routes.meta import _officers_with_status
    rows = {r["id"]: r for r in _officers_with_status(load_data(()), date.fromisoformat(DAY))}
    assert rows[keeper]["post_display"] == "رئيس قسم التدريب + مهمة خاصة"


def test_officers_bootstrap_works_with_saved_departments(client, monkeypatch):
    monkeypatch.setattr(day_status, "today_iso", lambda: DAY)
    keeper = _add_officer(client, name="ضابط للصفحة", code="24", post="مهمة")
    assert _save(client, _snapshot(client, DAY), [
        {"name": "قسم التدريب", "head_id": keeper, "member_ids": []},
    ]).status_code == 200
    r = client.get("/api/bootstrap/officers")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    row = next(o for o in r.get_json()["officers"]["active"] if o["id"] == keeper)
    assert row["structural_roles"] == ["رئيس قسم التدريب"]
    assert row["post_display"] == "رئيس قسم التدريب + مهمة"


def test_follow_up_label_matches_old_daily_wording():
    from backend.board import follow_up_label, has_follow_up
    assert follow_up_label(["قسم الأمن والتحريات", "قسم المركبات"]) == "متابعة اعمال الأمن والتحريات والمركبات"
    assert follow_up_label(["قسم التدريب"], "حتى 4م") == "متابعة اعمال التدريب حتى 4م"
    assert has_follow_up(["مدرجات فترة صباحية + متابعة أعمال الماليات"])
    assert not has_follow_up(["رئيس قسم التدريب"])


def test_department_split_labels_only_the_after_part():
    from backend.board import department_follow_ups
    dept = {"name": "قسم التدريب", "coverage_source": "split", "coverings": [
        {"officer": {"id": "A"}, "available": True, "period_label": ""},
        {"officer": {"id": "B"}, "available": True, "period_label": "من 4م"}]}
    follow, missing = department_follow_ups([dept])
    assert [(o["id"], labels) for o, labels in follow] == [
        ("A", ["متابعة اعمال التدريب"]), ("B", ["متابعة اعمال التدريب من 4م"])]
    assert missing == []


def test_officers_daily_prints_the_same_department_follow_up_as_the_detailed_daily(client, monkeypatch):
    from backend.dept_follow_up import attach
    from backend.duty import summarise
    from backend.duty_export import build_docx as duty_docx
    day = "2026-03-10"
    head = _add_officer(client, name="رئيس القسم هنا", code="61")
    typed = _add_officer(client, name="كاتب النص بنفسه", code="62")
    assert _save(client, _snapshot(client, day), [
        {"name": "قسم التدريب", "head_id": head, "member_ids": []},
        {"name": "قسم المخبز", "head_id": typed, "member_ids": []},
    ], day=day).status_code == 200
    # الثاني كاتب متابعة بنفسه في يوميته
    assert client.put(f"/api/duty/{day}/{typed}", json={"extra": "متابعة اعمال الفرن"}).status_code == 200

    data = load_data((day,))
    payload = attach(data, day, summarise(data, day))
    rows = {r["id"]: r for r in payload["rows"]}
    assert rows[head]["dept_follow_up"] == ["متابعة اعمال التدريب"]
    doc = Document(duty_docx(payload))
    text = "\n".join(c.text for t in doc.tables for r in t.rows for c in r.cells)
    assert "متابعة اعمال التدريب" in text
    assert text.count("متابعة اعمال المخبز") == 0      # نصه المكتوب هو اللي بيتعرض
    assert "متابعة اعمال الفرن" in text
    # العدّ ما اتغيّرش بسبب العبارة
    assert payload["summary"]["balanced"]


def test_targets_supervisor_post_is_never_touched_by_departments(client, monkeypatch):
    """الأهداف والحراسات المشددة مالهمش علاقة بالأقسام: «رئيس قسم الحراسات المشددة»
    منصب مشرف الأهداف بتتحكم فيه صفحة الأهداف، وحفظ الأقسام ما بيمسحوش."""
    monkeypatch.setattr(day_status, "today_iso", lambda: DAY)
    supervisor = _add_officer(client, name="مشرف الأهداف", code="71", post="رئيس قسم الحراسات المشددة")
    other = _add_officer(client, name="ضابط آخر", code="72")
    assert _save(client, _snapshot(client, DAY), [
        {"name": "قسم التدريب", "head_id": other, "member_ids": []}]).status_code == 200
    by_id = {p["id"]: p for p in load_data(())["officers"]}
    assert by_id[supervisor]["post"] == "رئيس قسم الحراسات المشددة"
    assert by_id[other]["post"] == "رئيس قسم التدريب"
    # وحتى لو القسم القديم بنفس الاسم اتأرشف، مفيش حاجة بتتغيّر للمشرف
    from backend.departments import compose_post
    assert compose_post(load_data(()), supervisor, "رئيس قسم الحراسات المشددة", DAY) \
        == "رئيس قسم الحراسات المشددة"

"""ملاحظات مراجعة اليومية التفصيلية: محفوظة لليوم، ظاهرة في الواجهة فقط."""
from io import BytesIO

from docx import Document

from backend import store


DAY = "2026-04-10"
OTHER_DAY = "2026-04-11"


def _export_text(client, day=DAY):
    response = client.get(f"/api/board/{day}/export.docx")
    assert response.status_code == 200
    document = Document(BytesIO(response.data))
    text = [paragraph.text for paragraph in document.paragraphs]

    def collect(table):
        for row in table.rows:
            for cell in row.cells:
                text.extend(paragraph.text for paragraph in cell.paragraphs)
                for nested in cell.tables:
                    collect(nested)

    for table in document.tables:
        collect(table)
    return "\n".join(text)


def test_notes_are_per_day_persistent_and_not_in_word_or_confirmation(client):
    marker = "تنبيه داخلي: مراجعة توزيع القطاع ٩٨٧"
    before = client.get(f"/api/board/{DAY}").get_json()
    assert before["board_notes"] == []
    assert before["board_notes_editable"] is True
    assert before["confirm"]["pending"] is False
    assert before["revision"] == store.revision(store.load_data([DAY]), [DAY])

    added = client.post(f"/api/board/{DAY}/notes", json={
        "text": marker, "revision": before["revision"]})
    assert added.status_code == 201, added.get_json()
    note = added.get_json()["notes"][0]
    assert note["text"] == marker
    assert note["by"] == "مدير الاختبارات"
    assert note["id"]

    reread = client.get(f"/api/board/{DAY}").get_json()
    assert reread["board_notes"] == [note]
    assert reread["revision"] == store.revision(store.load_data([DAY]), [DAY])
    assert reread["confirm"]["pending"] is False
    assert client.get(f"/api/board/{OTHER_DAY}").get_json()["board_notes"] == []
    assert store.load_data([DAY])["day_board_notes"][DAY] == [note]
    assert marker not in _export_text(client)


def test_note_edit_delete_and_stale_revision(client):
    initial = client.get(f"/api/board/{DAY}").get_json()
    added = client.post(f"/api/board/{DAY}/notes", json={
        "text": "أول ملاحظة", "revision": initial["revision"]}).get_json()
    note_id = added["notes"][0]["id"]
    fresh_revision = client.get(f"/api/board/{DAY}").get_json()["revision"]
    endpoint = f"/api/board/{DAY}/notes/{note_id}"

    stale = client.patch(endpoint, json={"text": "تعديل قديم", "revision": initial["revision"]})
    assert stale.status_code == 409
    assert stale.get_json()["code"] == "stale_revision"
    assert client.delete(endpoint, json={"revision": initial["revision"]}).status_code == 409

    edited = client.patch(endpoint, json={"text": "الملاحظة المصححة", "revision": fresh_revision})
    assert edited.status_code == 200, edited.get_json()
    assert edited.get_json()["notes"][0]["text"] == "الملاحظة المصححة"
    fresh_revision = client.get(f"/api/board/{DAY}").get_json()["revision"]
    assert client.delete(endpoint, json={"revision": fresh_revision}).status_code == 200
    assert client.get(f"/api/board/{DAY}").get_json()["board_notes"] == []
    assert store.load_data([DAY])["day_board_notes"].get(DAY) is None
    assert client.patch(endpoint, json={"text": "غير موجود"}).status_code == 404


def test_note_validation_and_closed_day(client):
    endpoint = f"/api/board/{DAY}/notes"
    for bad in ("   ", "x" * 501, "نص\x00غير صالح"):
        assert client.post(endpoint, json={"text": bad}).status_code == 400
    assert client.post(endpoint, json={"text": 42}).status_code == 400
    assert client.get(f"/api/board/{DAY}").get_json()["board_notes"] == []

    assert client.post(f"/api/day-status/{DAY}/close", json={}).status_code == 201
    assert client.get(f"/api/board/{DAY}").get_json()["board_notes_editable"] is False
    assert client.post(endpoint, json={"text": "بعد الإغلاق"}).status_code == 409
    assert client.get(f"/api/board/{DAY}").get_json()["board_notes"] == []


def test_note_controls_and_print_exclusion_are_in_board_ui():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    script = (root / "static/js/board.js").read_text(encoding="utf-8")
    print_css = (root / "static/css/print.css").read_text(encoding="utf-8")
    assert "boardNoteForm" in script
    assert "warningsCard(BOARD.warnings, BOARD.board_notes" in script
    assert ".ledger-board .alert-card" in print_css

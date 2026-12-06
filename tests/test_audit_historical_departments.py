"""Focused unit tests for tools/audit_historical_departments.py."""
from __future__ import annotations

import json
from pathlib import Path

from docx import Document

from backend import day_status
from backend.departments import proposed_departments
from tools import audit_historical_departments as audit_mod


def _make_board_docx(
    path: Path,
    *,
    header_text: str | None = "الخدمات عن يوم السبت الموافق 1/8/2026م",
    paragraphs: list[str] | None = None,
    rows: list[list[str]] | None = None,
) -> None:
    """Create a minimal valid board DOCX with optional header, paragraphs, and 4-col table."""
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    if header_text is not None:
        doc.sections[0].header.paragraphs[0].text = header_text
    for text in paragraphs or []:
        doc.add_paragraph(text)
    table_rows = rows or [
        ["الخدمات أساسية", "", "الأهداف", ""],
        ["عمل بالادارة", "", "تقصيرة", ""],
    ]
    tbl = doc.add_table(rows=len(table_rows), cols=4)
    for r_idx, values in enumerate(table_rows):
        padded = (values + ["", "", "", ""])[:4]
        for c_idx, val in enumerate(padded):
            tbl.rows[r_idx].cells[c_idx].text = val
    doc.save(path)


def _seed_synthetic_data_dir(base: Path) -> Path:
    data_dir = base / "synthetic_data"
    (data_dir / "core").mkdir(parents=True, exist_ok=True)
    (data_dir / "source_docs" / "board").mkdir(parents=True, exist_ok=True)
    (data_dir / "changes").mkdir(parents=True, exist_ok=True)

    command = {
        "command": {"مدير الإدارة": "OFF-001", "وكيل الإدارة": None},
        "command_groups": {"طبي": [], "بحث": []},
        "command_history": [],
        "department_history": [
            {
                "from": "2026-12-06",
                "departments": [
                    {
                        "id": "DEPT-001",
                        "name": "قسم التعيينات",
                        "head_id": "OFF-012",
                        "member_ids": ["OFF-045"],
                        "retired": False,
                    },
                    {
                        "id": "DEPT-002",
                        "name": "قسم الشئون المالية",
                        "head_id": "OFF-043",
                        "member_ids": [],
                        "retired": False,
                    },
                ],
            }
        ],
    }
    force = {
        "officers": [
            {
                "id": "OFF-012",
                "name": "حمدي النجار محمد",
                "short_name": "حمدي النجار",
                "join_date": "2024-01-01",
                "leave_date": None,
                "role": "رائد",
                "post": "رئيس قسم التعيينات + رئيس قسم العلاقات العامة",
                "history": [],
            },
            {
                "id": "OFF-015",
                "name": "طاهر سلطان علي",
                "short_name": "طاهر سلطان",
                "join_date": "2024-01-01",
                "leave_date": None,
                "role": "مقدم",
                "post": "رئيس قسم الشئون الإدارية",
                "history": [],
            },
            {
                "id": "OFF-030",
                "name": "محمد مصطفي محمد احمد",
                "short_name": None,
                "join_date": "2025-01-01",
                "leave_date": None,
                "role": "عقيد",
                "post": "احتياطي الطوارئ",
                "history": [],
            },
            {
                "id": "OFF-043",
                "name": "محمد احمد مصطفي عبدالرازق",
                "short_name": "محمد مصطفي",
                "join_date": "2026-08-01",
                "leave_date": None,
                "role": "مقدم",
                "post": "رئيس قسم الشئون المالية",
                "history": [],
            },
            {
                "id": "OFF-045",
                "name": "محمد عبدالعزيز حسن",
                "short_name": "محمد عبدالعزيز",
                "join_date": "2026-08-01",
                "leave_date": None,
                "role": "نقيب",
                "post": "ضابط بقسم التعيينات",
                "history": [],
            },
            {
                "id": "OFF-034",
                "name": "وائل كمال علي محمد بريك",
                "short_name": None,
                "join_date": "2024-01-01",
                "leave_date": "2026-08-01",
                "role": "نقيب",
                "post": "رئيس قسم العمليات وشئون الضباط بالإدارة",
                "history": [],
            },
            {
                "id": "OFF-048",
                "name": "محمد مجدي بحر",
                "short_name": "محمد بحر",
                "join_date": "2026-08-01",
                "leave_date": None,
                "role": "رائد",
                "post": "رئيس قسم العمليات وشئون ضباط",
                "history": [],
            },
        ]
    }
    (data_dir / "core" / "command.json").write_text(
        json.dumps(command, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (data_dir / "core" / "force.json").write_text(
        json.dumps(force, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Day 1 (2026-08-01): complete JSON + valid board DOCX with explicit paragraph role,
    # admin_work department follow-up, ambiguous officer name, non-department noise,
    # and a different officer covering التعيينات.
    day1_path = data_dir / "days" / "2026" / "08" / "2026-08-01.json"
    day1_path.parent.mkdir(parents=True, exist_ok=True)
    day1_blob = {
        "import": {"source": "test"},
        "confirm": {"confirmed": True},
        "officer_states": {
            "OFF-015": {
                "note": "متابعة أعمال الشئون + متابعة أعمال التعيينات حتى 4م",
                "extra": "",
                "admin_work": False,
            },
            "OFF-012": {
                "note": "حملة امن وطني 12ظ + حجز متهم تابع لقسم فيصل",
                "extra": "",
                "admin_work": False,
            },
        },
        "assignments": [],
    }
    day1_path.write_text(json.dumps(day1_blob, ensure_ascii=False), encoding="utf-8")
    _make_board_docx(
        data_dir / "source_docs" / "board" / "2026-08-01.docx",
        header_text="الخدمات عن يوم السبت الموافق 1/8/2026م",
        paragraphs=[
            "* ملحوظة : ضباط شملتهم حركة 2026",
            "نقيب / وائل بريك < رئيس قسم التدريب",
        ],
        rows=[
            ["الخدمات أساسية", "", "الأهداف", ""],
            ["حملة امن وطني 12ظ", "فرد + مج", "حجز متهم تابع لقسم فيصل", "م.اول/ س"],
            ["عمل بالادارة", "", "تقصيرة", ""],
            [
                "مقدم / طاهر سلطان",
                "متابعة أعمال الشئون + متابعة أعمال التعيينات حتى 4م",
                "رائد / محمد بحر",
                "متابعة اعمال العمليات وشئون الضباط + تقصيرة",
            ],
            [
                "مقدم / محمد مصطفى",
                "ضابط عظيم فترة ليلية + متابعة اعمال المالية",
                "",
                "",
            ],
            [
                "مقدم / طاهر سطان",
                "ضابط عظيم الادارة فترة صباحية",
                "",
                "",
            ],
        ],
    )

    # Day 2 (2026-08-02): missing day JSON, board DOCX with header date mismatch
    # AND officer outside leave_date (OFF-034 left 2026-08-01).
    _make_board_docx(
        data_dir / "source_docs" / "board" / "2026-08-02.docx",
        header_text="الخدمات عن يوم الاثنين الموافق 3/8/2026م",
        rows=[
            ["الخدمات أساسية", "", "الأهداف", ""],
            ["عمل بالادارة", "", "", ""],
            ["نقيب / وائل بريك", "متابعة أعمال العمليات", "", ""],
        ],
    )

    # Day 3 (2026-08-03): partial folder (only assignments.json + extras.json, no officers.json)
    # and missing board DOCX (gap within archive span since 2026-08-04.docx exists).
    day3_folder = data_dir / "days" / "2026" / "08" / "2026-08-03"
    day3_folder.mkdir(parents=True, exist_ok=True)
    (day3_folder / "assignments.json").write_text('{"assignments": []}', encoding="utf-8")
    (day3_folder / "extras.json").write_text('{"weekly_rest_seeded": true}', encoding="utf-8")

    # Day 4 (2026-08-04): complete folder day + corrupt/unreadable DOCX.
    day4_folder = data_dir / "days" / "2026" / "08" / "2026-08-04"
    day4_folder.mkdir(parents=True, exist_ok=True)
    (day4_folder / "officers.json").write_text(
        json.dumps(
            {
                "officer_states": {
                    "OFF-048": {
                        "extra": "متابعة اعمال العمليات وشئون الضباط",
                        "admin_work": True,
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (day4_folder / "assignments.json").write_text('{"assignments": []}', encoding="utf-8")
    (data_dir / "source_docs" / "board" / "2026-08-04.docx").write_bytes(b"not-a-valid-zip")

    # Day 5 (2026-08-05): complete JSON, no DOCX (after archive span), blank header test in separate test.
    day5_path = data_dir / "days" / "2026" / "08" / "2026-08-05.json"
    day5_path.write_text(json.dumps({"officer_states": {}, "assignments": []}), encoding="utf-8")

    # Change log entry in range
    (data_dir / "changes" / "log.jsonl").write_text(
        json.dumps(
            {
                "ts": "2026-08-10T10:00:00",
                "entity": "assignment",
                "day": "2026-08-01",
                "action": "update",
                "key": "AS-1",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    return data_dir


def test_audit_coverage_evidence_separation_and_flags(tmp_path: Path):
    data_dir = _seed_synthetic_data_dir(tmp_path)
    report = audit_mod.audit_historical_departments(
        data_dir=data_dir, start="2026-08-01", end="2026-08-05", as_of="2026-12-06"
    )

    assert report["read_only"] is True
    assert report["scope"]["as_of"] == "2026-12-06"
    assert report["summary"]["range"] == {
        "from": "2026-08-01",
        "to": "2026-08-05",
        "total_days": 5,
        "as_of": "2026-12-06",
    }

    cov = report["summary"]["coverage"]
    assert cov["day_json_present"] == 3  # 08-01 (file), 08-04 (complete folder), 08-05 (file)
    assert cov["day_json_missing"] == 1  # 08-02
    assert cov["day_json_partial_folder"] == 1  # 08-03
    assert cov["board_docx_present"] == 2  # 08-01, 08-02
    assert cov["board_docx_read_error"] == 1  # 08-04 corrupt zip
    assert cov["board_docx_missing"] == 2  # 08-03 (within span), 08-05 (after last 08-04)
    assert cov["board_docx_missing_within_archive_span"] == 1
    assert cov["days_with_saved_departments"] == 0
    assert cov["days_closed_as_of"] == 5
    assert cov["days_auto_closed_as_of"] == 5
    assert cov["days_open_as_of"] == 0

    # Invariant: summary issue_counts exactly matches issues list
    assert sum(report["summary"]["issue_counts"].values()) == len(report["issues"])

    # Current 2026-12-06 config must be flagged as scope mismatch and never confirmed for range
    assert report["current_config_reference"]["reference_only_do_not_backdate"] is True
    assert report["current_config_reference"]["confirmed_for_historical_range"] is False
    issue_codes = {item["code"] for item in report["issues"]}
    assert {
        "department_history_after_audit_range",
        "missing_day_json",
        "partial_day_folder",
        "missing_board_docx",
        "docx_read_error",
        "docx_date_mismatch",
        "ambiguous_name",
        "unresolved_name",
        "outside_force_dates",
        "multiple_post_heads_for_department",
        "docx_work_differs_from_post_heuristic",
        "docx_department_work_missing_in_day_json",
        "day_json_department_work_not_visible_in_admin_work",
    }.issubset(issue_codes)

    # Every single evidence record across all days must carry provenance, confidence,
    # and never confirm a historical head/deputy/dedication from heuristic or current config.
    by_day = {d["day"]: d for d in report["days"]}
    for d in report["days"]:
        for ev in d["evidence"]:
            assert ev["source_path"]
            assert ev["source_location"]
            assert ev["confidence"] in {"high", "medium", "low", "heuristic_only"}
            assert ev["confirmed"] is False
            assert ev["confirmed_head_deputy_or_dedication"] is False
            if ev["evidence_class"] == "heuristic_proposed_department_from_post":
                assert ev["is_heuristic"] is True
                assert ev["confidence"] == "heuristic_only"
            else:
                assert ev["is_heuristic"] is False

    # Day 1 specifics:
    day1_ev = by_day["2026-08-01"]["evidence"]
    # Explicit paragraph role extracted separately from daily work and heuristics
    explicit_roles = [e for e in day1_ev if e["evidence_class"] == "explicit_source_docx_role"]
    assert len(explicit_roles) == 1
    assert explicit_roles[0]["officer_id"] == "OFF-034"
    assert explicit_roles[0]["departments_mentioned"] == ["قسم التدريب"]
    assert explicit_roles[0]["source_path"].endswith("source_docs/board/2026-08-01.docx")

    # Non-department noise (`حملة امن وطني`, `قسم فيصل`) must NOT be emitted as department evidence
    docx_work = [e for e in day1_ev if e["evidence_class"] == "explicit_source_docx_department_work"]
    assert all("فيصل" not in e["raw_snippet"] and "امن وطني" not in e["raw_snippet"] for e in docx_work)
    json_work = [e for e in day1_ev if e["evidence_class"] == "day_json_officer_state_department_work"]
    assert all(e["officer_id"] != "OFF-012" for e in json_work)

    # Ambiguous name (`محمد مصطفى` -> OFF-030 vs OFF-043) must NOT be silently auto-assigned
    ambig = [e for e in docx_work if "محمد مصطفى" in e["officer_raw"]]
    assert len(ambig) == 1
    assert ambig[0]["officer_id"] is None
    assert ambig[0]["officer_match_status"] == "ambiguous_name"
    assert ambig[0]["officer_candidates"] == ["OFF-030", "OFF-043"]
    assert ambig[0]["rank_hint_candidates"] == ["OFF-043"]
    assert ambig[0]["confidence"] == "low"

    # Time split + coverage by OFF-015 for التعيينات is captured and flagged against OFF-012 post heuristic
    taher_ev = [e for e in docx_work if e["officer_id"] == "OFF-015"]
    assert len(taher_ev) == 1
    assert set(taher_ev[0]["departments_mentioned"]) == {"قسم الشئون الإدارية", "قسم التعيينات"}
    assert taher_ev[0]["has_time_split_or_period"] is True

    # Day 2 specifics: header date mismatch + OFF-034 outside leave_date
    assert by_day["2026-08-02"]["coverage"]["board_docx_date_status"] == "mismatch"
    assert "docx_date_mismatch" in by_day["2026-08-02"]["flags"]
    assert "outside_force_dates" in by_day["2026-08-02"]["flags"]

    # Day 3 specifics: partial folder
    assert by_day["2026-08-03"]["coverage"]["day_json_status"] == "partial_folder"
    assert by_day["2026-08-03"]["coverage"]["board_docx_status"] == "missing"

    # Day 4 specifics: corrupt DOCX recorded as read_error, complete folder read cleanly
    assert by_day["2026-08-04"]["coverage"]["day_json_status"] == "present_folder_complete"
    assert by_day["2026-08-04"]["coverage"]["board_docx_status"] == "read_error"


def test_heuristic_mirror_matches_backend_proposed_departments(tmp_path: Path):
    data_dir = _seed_synthetic_data_dir(tmp_path)
    force = json.loads((data_dir / "core" / "force.json").read_text(encoding="utf-8"))
    day = "2026-08-01"
    backend_props = proposed_departments({"officers": force["officers"]}, day)
    audit_props, conflicts = audit_mod._heuristic_proposed_departments(force["officers"], day)

    backend_by_name = {p["name"]: (p["head_id"], sorted(p["member_ids"])) for p in backend_props}
    audit_by_name = {p["name"]: (p["head_id"], sorted(p["member_ids"])) for p in audit_props}
    assert set(audit_by_name) == set(backend_by_name)

    # Non-conflicting departments match backend.departments.proposed_departments identically
    conflict_names = {c["department"] for c in conflicts}
    assert conflict_names == {"قسم العمليات وشئون الضباط"}
    for name in set(backend_by_name) - conflict_names:
        assert audit_by_name[name] == backend_by_name[name]

    # OFF-034 and OFF-048 both claim head of قسم العمليات وشئون الضباط on 2026-08-01;
    # audit catches the conflict that proposed_departments silently truncates by rank order.
    assert len(conflicts) == 1
    assert conflicts[0]["officer_ids"] == ["OFF-034", "OFF-048"]
    assert backend_by_name["قسم العمليات وشئون الضباط"][0] in conflicts[0]["officer_ids"]


def test_blank_header_date_is_flagged(tmp_path: Path):
    data_dir = _seed_synthetic_data_dir(tmp_path)
    _make_board_docx(
        data_dir / "source_docs" / "board" / "2026-08-05.docx",
        header_text="الخدمات عن يوم الموافق   /   /2026م",
        rows=[["الخدمات أساسية", "", "الأهداف", ""]],
    )
    report = audit_mod.audit_historical_departments(
        data_dir=data_dir, start="2026-08-05", end="2026-08-05"
    )
    assert report["days"][0]["coverage"]["board_docx_date_status"] == "missing_date"
    assert "docx_header_date_missing" in report["days"][0]["flags"]
    assert report["summary"]["gaps"]["docx_header_date_missing_dates"] == ["2026-08-05"]


def test_cli_fails_closed_for_output_inside_data_and_is_byte_deterministic(tmp_path: Path, capsys):
    data_dir = _seed_synthetic_data_dir(tmp_path)

    # 1) Refuses output inside audited --data-dir
    inside_audited = data_dir / "audit.json"
    rc = audit_mod.main(
        ["--data-dir", str(data_dir), "--start", "2026-08-01", "--end", "2026-08-02", "--output", str(inside_audited)]
    )
    assert rc != 0
    assert not inside_audited.exists()
    assert "Refusing to write audit output" in capsys.readouterr().err

    # 2) Refuses output inside repo operational data/ even when --data-dir is elsewhere
    inside_repo_data = audit_mod.ROOT / "data" / "should_never_be_created.json"
    rc2 = audit_mod.main(
        ["--data-dir", str(data_dir), "--start", "2026-08-01", "--end", "2026-08-02", "--output", str(inside_repo_data)]
    )
    assert rc2 != 0
    assert not inside_repo_data.exists()
    assert "Refusing to write audit output" in capsys.readouterr().err

    # 3) Refuses overwriting repo data.json
    repo_data_json = audit_mod.ROOT / "data.json"
    rc3 = audit_mod.main(
        ["--data-dir", str(data_dir), "--start", "2026-08-01", "--end", "2026-08-02", "--output", str(repo_data_json)]
    )
    assert rc3 != 0
    assert "Refusing to overwrite" in capsys.readouterr().err

    # 4) Succeeds to explicit path outside data/, produces byte-identical output across two runs,
    #    and leaves data_dir files untouched.
    before_snapshot = {
        p.relative_to(data_dir).as_posix(): p.read_bytes()
        for p in sorted(data_dir.rglob("*"))
        if p.is_file()
    }
    out1 = tmp_path / "run1.json"
    out2 = tmp_path / "run2.json"
    assert audit_mod.main(
        [
            "--data-dir", str(data_dir),
            "--start", "2026-08-01",
            "--end", "2026-08-05",
            "--as-of", "2026-12-06",
            "--output", str(out1),
        ]
    ) == 0
    summary1 = capsys.readouterr().out
    assert "Historical Department Audit (2026-08-01..2026-08-05" in summary1
    assert "as_of=2026-12-06" in summary1

    assert audit_mod.main(
        [
            "--data-dir", str(data_dir),
            "--start", "2026-08-01",
            "--end", "2026-08-05",
            "--as-of", "2026-12-06",
            "--output", str(out2),
        ]
    ) == 0
    summary2 = capsys.readouterr().out

    assert out1.read_bytes() == out2.read_bytes()
    assert summary1 == summary2
    after_snapshot = {
        p.relative_to(data_dir).as_posix(): p.read_bytes()
        for p in sorted(data_dir.rglob("*"))
        if p.is_file()
    }
    assert after_snapshot == before_snapshot

    # 5) Stdout mode emits valid JSON on stdout and concise summary on stderr
    assert audit_mod.main(
        [
            "--data-dir", str(data_dir),
            "--start", "2026-08-01",
            "--end", "2026-08-02",
            "--as-of", "2026-12-06",
            "--output", "-",
        ]
    ) == 0
    captured = capsys.readouterr()
    parsed = json.loads(captured.out)
    assert parsed["summary"]["range"]["total_days"] == 2
    assert parsed["scope"]["as_of"] == "2026-12-06"
    assert "Historical Department Audit" in captured.err


def test_admin_work_text_extraction_dedup_and_visibility(tmp_path: Path):
    data_dir = _seed_synthetic_data_dir(tmp_path)
    day_path = data_dir / "days" / "2026" / "11" / "2026-11-09.json"
    day_path.parent.mkdir(parents=True, exist_ok=True)
    day_blob = {
        "officer_states": {
            # 1) Authoritative admin_work_text only (empty note, no admin_work=True) -> extracted & visible
            "OFF-045": {
                "note": "",
                "admin_work_text": "متابعة اعمال التدريب والاستعداد للجنة قوات الامن",
            },
            # 2) Identical text in admin_work_text and extra -> deduplicated with provenance preserved
            "OFF-048": {
                "note": "",
                "extra": "متابعة اعمال التدريب",
                "admin_work": True,
                "admin_work_text": "متابعة اعمال التدريب",
            },
            # 3) Distinct text: non-department admin_work_text overrides extra department work
            "OFF-015": {
                "note": "",
                "extra": "متابعة اعمال السلاح والعهدة",
                "admin_work": True,
                "admin_work_text": "ميك مرور البوابات",
            },
            # 4) Hidden note-only department work (no admin_work=True, no admin_work_text)
            "OFF-012": {
                "note": "متابعة اعمال التعيينات",
                "admin_work": False,
            },
        },
        "assignments": [],
    }
    day_path.write_text(json.dumps(day_blob, ensure_ascii=False), encoding="utf-8")

    report = audit_mod.audit_historical_departments(
        data_dir=data_dir, start="2026-11-09", end="2026-11-09", as_of="2026-12-06"
    )
    day_rec = report["days"][0]
    json_ev = [
        e for e in day_rec["evidence"] if e["evidence_class"] == "day_json_officer_state_department_work"
    ]
    by_oid = {}
    for item in json_ev:
        by_oid.setdefault(item["officer_id"], []).append(item)

    # OFF-045: captured from admin_work_text with provenance and marked visible on board
    assert len(by_oid["OFF-045"]) == 1
    assert by_oid["OFF-045"][0]["source_location"] == "officer_states.OFF-045.admin_work_text"
    assert by_oid["OFF-045"][0]["source_field"] == "admin_work_text"
    assert by_oid["OFF-045"][0]["departments_mentioned"] == ["قسم التدريب"]
    assert by_oid["OFF-045"][0]["admin_work_visible_on_board"] is True

    # OFF-048: single deduplicated evidence anchored at admin_work_text with extra recorded
    assert len(by_oid["OFF-048"]) == 1
    assert by_oid["OFF-048"][0]["source_location"] == "officer_states.OFF-048.admin_work_text"
    assert by_oid["OFF-048"][0]["also_present_in_fields"] == ["extra"]
    assert by_oid["OFF-048"][0]["admin_work_visible_on_board"] is True

    # OFF-015: extra department text preserved, marked overridden by non-department admin_work_text
    assert len(by_oid["OFF-015"]) == 1
    assert by_oid["OFF-015"][0]["source_location"] == "officer_states.OFF-015.extra"
    assert by_oid["OFF-015"][0]["overridden_by_admin_work_text"] is True
    assert by_oid["OFF-015"][0]["admin_work_visible_on_board"] is False

    # Visibility warning flags ONLY OFF-012 (note-only) and OFF-015 (overridden extra), NOT OFF-045/OFF-048
    vis_issues = [
        i for i in report["issues"] if i["code"] == "day_json_department_work_not_visible_in_admin_work"
    ]
    assert len(vis_issues) == 1
    assert vis_issues[0]["officer_ids"] == ["OFF-012", "OFF-015"]


def test_day_closure_as_of_matches_backend_day_status_boundaries(tmp_path: Path, monkeypatch):
    data_dir = _seed_synthetic_data_dir(tmp_path)
    as_of = "2026-09-10"
    monkeypatch.setattr(day_status, "today_iso", lambda: as_of)

    cases = {
        # Past day with no status -> auto-closed
        "2026-09-07": None,
        # Past day with stale reopen from earlier day -> still auto-closed as of 2026-09-10
        "2026-09-08": {"closed": False, "reopened_on": "2026-09-09"},
        # Past day reopened ON as_of -> open override
        "2026-09-09": {"closed": False, "reopened_on": as_of},
        # Same day (today) with no status -> open
        "2026-09-10": None,
        # Future day explicitly closed early -> closed (explicit)
        "2026-09-11": {"closed": True, "closed_by": "admin"},
        # Future day with no status -> not_open (open)
        "2026-09-12": None,
    }
    day_status_map = {}
    for d, st in cases.items():
        p = data_dir / "days" / d[:4] / d[5:7] / f"{d}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        blob = {"officer_states": {}, "assignments": []}
        if st is not None:
            blob["status"] = st
            day_status_map[d] = st
        p.write_text(json.dumps(blob), encoding="utf-8")

    # Also test same-day explicit closure in a second check
    report = audit_mod.audit_historical_departments(
        data_dir=data_dir, start="2026-09-07", end="2026-09-12", as_of=as_of
    )
    by_day = {d["day"]: d["coverage"] for d in report["days"]}
    for d in cases:
        expected = day_status.status_of({"day_status": day_status_map}, d)
        assert by_day[d]["is_closed_as_of"] is expected["closed"]
        assert by_day[d]["day_status_stage"] == expected["stage"]
        assert by_day[d]["day_status_auto_closed"] is expected["auto"]
        assert by_day[d]["day_status_reopened_on_as_of"] is expected["reopened"]
        assert by_day[d]["day_status_explicit_closed"] is (
            bool(expected["closed"]) and not bool(expected["auto"])
        )

    cov = report["summary"]["coverage"]
    assert cov["days_closed_as_of"] == 3  # 09-07 (auto), 09-08 (auto), 09-11 (explicit)
    assert cov["days_auto_closed_as_of"] == 2
    assert cov["days_explicit_closed_as_of"] == 1
    assert cov["days_open_as_of"] == 3  # 09-09 (reopened), 09-10 (open), 09-12 (not_open)
    assert cov["days_reopened_on_as_of"] == 1

    # Same-day explicit closure (day == as_of, closed=True)
    p_today = data_dir / "days" / "2026" / "09" / "2026-09-10.json"
    p_today.write_text(json.dumps({"officer_states": {}, "status": {"closed": True}}), encoding="utf-8")
    report_closed_today = audit_mod.audit_historical_departments(
        data_dir=data_dir, start="2026-09-10", end="2026-09-10", as_of=as_of
    )
    cov_today = report_closed_today["days"][0]["coverage"]
    assert cov_today["is_closed_as_of"] is True
    assert cov_today["day_status_explicit_closed"] is True
    assert cov_today["day_status_auto_closed"] is False
    assert cov_today["day_status_stage"] == "closed"


def test_docx_vs_day_json_per_officer_department_mismatch_and_no_false_positives(tmp_path: Path):
    data_dir = _seed_synthetic_data_dir(tmp_path)
    # Add OFF-016 to force.json to mirror live 2026-08-13 case
    force_path = data_dir / "core" / "force.json"
    force = json.loads(force_path.read_text(encoding="utf-8"))
    force["officers"].append(
        {
            "id": "OFF-016",
            "name": "عبدالرحمن رفعت الحسيني اسماعيل",
            "short_name": "عبدالرحمن الحسيني",
            "join_date": "2024-01-01",
            "leave_date": None,
            "role": "مقدم",
            "post": "رئيس قسم تدريب",
            "history": [],
        }
    )
    force_path.write_text(json.dumps(force, ensure_ascii=False), encoding="utf-8")

    # Day 2026-08-13:
    # - OFF-016: DOCX has التدريب only; JSON note has الامن والتدريب -> MISMATCH
    # - OFF-048: DOCX has العمليات وشئون الضباط; JSON admin_work_text matches -> NO MISMATCH
    # - OFF-015: DOCX has الشئون; JSON admin_work_text has الشئون والتعيينات -> MISMATCH via admin_work_text
    # - مقدم/ محمد مصطفى: ambiguous in DOCX (OFF-030 vs OFF-043), OFF-043 in JSON -> NO mismatch false positive
    d13_json = data_dir / "days" / "2026" / "08" / "2026-08-13.json"
    d13_json.write_text(
        json.dumps(
            {
                "officer_states": {
                    "OFF-016": {
                        "note": "ضابط امن الادارة فترة صباحية + متابعه اعمال الامن والتدريب",
                    },
                    "OFF-048": {
                        "note": "",
                        "admin_work_text": "متابعة اعمال العمليات وشئون الضباط",
                    },
                    "OFF-015": {
                        "note": "",
                        "admin_work_text": "متابعة اعمال الشئون الادارية والتعيينات",
                    },
                    "OFF-043": {
                        "note": "متابعة اعمال المالية + متابعة اعمال الحملة",
                    },
                },
                "assignments": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    _make_board_docx(
        data_dir / "source_docs" / "board" / "2026-08-13.docx",
        header_text="الخدمات عن يوم الخميس الموافق 13/8/2026م",
        rows=[
            ["الخدمات أساسية", "", "الأهداف", ""],
            ["عمل بالادارة", "", "", ""],
            ["مقدم/ عبدالرحمن الحسيني", "ضابط امن الادارة فترة صباحية + متابعه اعمال التدريب", "", ""],
            ["رائد / محمد بحر", "متابعة اعمال العمليات وشئون الضباط", "", ""],
            ["مقدم / طاهر سلطان", "متابعة أعمال الشئون", "", ""],
            ["مقدم / محمد مصطفى", "متابعة اعمال المالية", "", ""],
        ],
    )

    # Day 2026-08-14: day JSON only (no DOCX) -> must NOT emit mismatch false positive
    d14_json = data_dir / "days" / "2026" / "08" / "2026-08-14.json"
    d14_json.write_text(
        json.dumps(
            {
                "officer_states": {
                    "OFF-016": {"admin_work_text": "متابعه اعمال الامن والتدريب"},
                },
                "assignments": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    report = audit_mod.audit_historical_departments(
        data_dir=data_dir, start="2026-08-13", end="2026-08-14", as_of="2026-12-06"
    )
    mismatches = [
        i for i in report["issues"] if i["code"] == "docx_day_json_department_mismatch"
    ]
    assert len(mismatches) == 2
    by_oid = {m["officer_id"]: m for m in mismatches}
    assert set(by_oid) == {"OFF-016", "OFF-015"}

    m16 = by_oid["OFF-016"]
    assert m16["day"] == "2026-08-13"
    assert m16["requires_human_review"] is True
    assert m16["docx_departments"] == ["قسم التدريب"]
    assert m16["day_json_departments"] == ["قسم الأمن والتحريات", "قسم التدريب"]
    assert m16["docx_only_departments"] == []
    assert m16["day_json_only_departments"] == ["قسم الأمن والتحريات"]
    assert m16["source_path"].endswith("source_docs/board/2026-08-13.docx")
    assert m16["day_json_path"].endswith("days/2026/08/2026-08-13.json")
    assert m16["day_json_locations"] == ["officer_states.OFF-016.note"]
    assert any("متابعه اعمال التدريب" in s for s in m16["docx_snippets"])
    assert any("الامن والتدريب" in s for s in m16["day_json_snippets"])

    m15 = by_oid["OFF-015"]
    assert m15["day_json_locations"] == ["officer_states.OFF-015.admin_work_text"]
    assert m15["docx_departments"] == ["قسم الشئون الإدارية"]
    assert m15["day_json_departments"] == ["قسم التعيينات", "قسم الشئون الإدارية"]

    # Ambiguous OFF-043 / OFF-030 and matching OFF-048 and DOCX-missing 2026-08-14 produce no mismatch
    day_by_id = {d["day"]: d for d in report["days"]}
    assert "docx_day_json_department_mismatch" in day_by_id["2026-08-13"]["flags"]
    assert "docx_day_json_department_mismatch" not in day_by_id["2026-08-14"]["flags"]
    assert sum(report["summary"]["issue_counts"].values()) == len(report["issues"])

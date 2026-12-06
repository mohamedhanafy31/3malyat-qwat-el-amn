#!/usr/bin/env python3
"""Read-only historical daily department audit tool.

Enumerates an inclusive date range (default: 2026-08-01..2026-11-16), inspects
stored daily JSONs, original board DOCX files under ``data/source_docs/board/``,
officer ``post`` history, and ``department_history`` without mutating any data
or original documents.

Every finding carries ``source_path``, ``source_location``, ``evidence_class``,
and ``confidence``. Heuristic proposals derived from officer ``post`` and the
current ``department_history`` configuration are strictly separated from
explicit historical source evidence and are never marked as confirmed
historical head/deputy/dedication assignments.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
import json
from pathlib import Path
import re
import sys
from typing import Any
import unicodedata
from xml.etree import ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.dated import command_on, departments_on
from backend.people import effective
from backend.text import norm_name
from importer.extract import W, _extract_board, read_docx_raw
from importer.textnorm import dates_in_text

DEFAULT_START = "2026-08-01"
DEFAULT_END = "2026-11-16"
SCHEMA_VERSION = 1

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_DIACRITICS_RE = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]")

# Mirrors backend/departments.py::_POST_TYPOS so heuristic output stays aligned
# without importing backend.store/Flask in read-only CLI environments.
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

_BOARD_SECTIONS = {
    "الخدمات الاساسيه": "basic",
    "الخدمات اساسيه": "basic",
    "خدمات الاساسيه": "basic",
    "خدمات اساسيه": "basic",
    "الخدمات الطاريه": "emergency",
    "الطواري": "emergency",
    "الاهداف": "targets",
    "معسكر فرعي": "subcamp",
    "المعسكر الفرعي": "subcamp",
    "ضابط عظيم وامن المعسكر الفرعي": "subcamp",
    "ضابط عظيم الاداره": "great",
    "ضابط الامن بالاداره": "security",
    "ضابط الامن": "security",
    "خدمات سجن قوات الامن": "prison",
    "خدمات السجن": "prison",
    "عمل بالاداره": "admin_work",
    "الخوارج": "outsiders",
    "الراحات": "rests",
    "تقصيره": "rests",
}

_RANK_PREFIX_RE = re.compile(
    r"^\s*(?:ال)?(?P<rank>لواء|عميد|عقيد|مقدم|رائد|رايد|رئد|نقيب|"
    r"ملازم(?:\s+[أإا]?ول)?|م\s*\.?\s*[أإا]?ول)\s*[/\\.:-]*\s*",
    re.I,
)

_EXPLICIT_HEAD_RE = re.compile(r"(?:^|[\s+<:،-])رئيس\s+(قسم\s+[^\n+<،]+)")
_EXPLICIT_MEMBER_RE = re.compile(r"(?:^|[\s+<:،-])ضابط\s+(?:ب)?(قسم\s+[^\n+<،]+)")
_EXPLICIT_DEPUTY_RE = re.compile(
    r"(?:^|[\s+<:،-])(?:ال)?قائم\s+ب[أا]عمال\s+([^\n+<،]+)"
)
_FOLLOWUP_RE = re.compile(r"متابع[ةه]")
_TIME_SPLIT_RE = re.compile(
    r"(?:حتى|حتي|من|الساع[ةه]|عند\s+العود[ةه]|لحين|عقب)\s*\d*|\b\d{1,2}\s*[صمظ]\b"
)
_OTHER_SERVICE_RE = re.compile(
    r"(?:ضابط\s+عظيم|ضابط\s+[أا]من|تقصير[ةه]|(?:^|\+)\s*ت(?:\s|$|\+)|"
    r"م[أا]موري[ةه]|تب[ةه]\s+ضرب\s+النار|مبارا[ةه]|حفل|ترحيل[ةه]|"
    r"مشرف\s+ال[أا]هداف|عمل\s+بهدف|ت[أا]مين\s+)"
)

_CANONICAL_RANK_MAP = {
    "لواء": "لواء",
    "عميد": "عميد",
    "عقيد": "عقيد",
    "مقدم": "مقدم",
    "رائد": "رائد",
    "رايد": "رائد",
    "رئد": "رائد",
    "نقيب": "نقيب",
    "ملازم": "ملازم",
    "ملازم اول": "ملازم أول",
    "م اول": "ملازم أول",
    "مول": "ملازم أول",
}

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Department topic patterns evaluated strictly inside department-anchored clauses
# (e.g., `متابعة ...`, `رئيس قسم ...`, `ضابط بقسم ...`, `قائم بأعمال ...`)
# so unrelated services like `حملة امن وطني`, `فرقة تدريب`, or `قسم فيصل`
# are never misclassified as administration departments.
_DEPARTMENT_TOPIC_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("قسم الشئون المالية", ("مالي", "ماليات")),
    ("قسم الشئون الإدارية", ("شئون اداري", "شؤون اداري", "الشئون الاداري", "الشؤون الاداري")),
    ("قسم الإنشاءات", ("انشاءات",)),
    ("قسم الأمن والتحريات", ("امن وتحريات", "التحريات", "تحريات")),
    ("قسم الحملة", ("الحمله", "حمله", "المركبات", "مركبات")),
    ("قسم العلاقات العامة", ("علاقات",)),
    ("قسم التعيينات", ("تعيينات", "تعينات", "الفرن")),
    ("قسم السلاح والعهدة", ("سلاح", "اسلحه", "عهده", "ذخيره")),
    ("قسم التدريب", ("تدريب",)),
    ("قسم الحراسات المشددة", ("حراسات مشدده",)),
    ("قسم شئون الأفراد", ("شئون الافراد", "شؤون الافراد")),
)

_NON_CATALOG_TOPICS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("عنابر الإعاشة", ("عنابر الاعاشه", "عنابر اعاشه", "عناير الاعاشه")),
    ("الأهداف", ("الاهداف",)),
    ("الكتيبة", ("الكتيبه",)),
    ("النظافة", ("النظافه",)),
)


def _norm_ar(value: object) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).translate(_ARABIC_DIGITS)
    text = _DIACRITICS_RE.sub("", text).replace("ـ", "")
    text = text.translate(
        str.maketrans(
            {
                "أ": "ا",
                "إ": "ا",
                "آ": "ا",
                "ٱ": "ا",
                "ى": "ي",
                "ة": "ه",
                "ؤ": "و",
                "ئ": "ي",
            }
        )
    )
    return " ".join(text.lower().split())


def _norm_dept_name(name: str) -> str:
    text = re.sub(r"\s+", " ", str(name or "").strip())
    if text.startswith("قسم "):
        body = text[4:].strip()
        body = _POST_TYPOS.get(body, body)
        return f"قسم {body}" if body else ""
    return _POST_TYPOS.get(text, text)


def _dept_key(name: str) -> str:
    return (
        re.sub(r"\s+", " ", str(name or "").strip())
        .replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ة", "ه")
    )


def _canonical_rank(raw_rank: str) -> str:
    cleaned = _norm_ar(raw_rank).replace(".", " ")
    cleaned = " ".join(cleaned.split())
    return _CANONICAL_RANK_MAP.get(cleaned, cleaned)


def _split_rank_and_name(raw: str) -> tuple[str, str]:
    text = re.sub(r"\s+", " ", str(raw or "").strip())
    hit = _RANK_PREFIX_RE.match(text)
    if not hit:
        return "", text
    return _canonical_rank(hit.group("rank")), text[hit.end() :].strip()


def _board_section(label: str) -> str | None:
    key = _norm_ar(label)
    for heading, section in _BOARD_SECTIONS.items():
        if _norm_ar(heading) in key:
            return section
    return None


def _is_on_force(person: dict[str, Any], day: str) -> bool:
    join_date = str(person.get("join_date") or "")
    leave_date = str(person.get("leave_date") or "")
    if join_date and join_date > day:
        return False
    if leave_date and day > leave_date:
        return False
    return True


def _is_subsequence(wanted: list[str], have: list[str]) -> bool:
    pos = 0
    for token in wanted:
        try:
            pos = have.index(token, pos) + 1
        except ValueError:
            return False
    return True


def _match_officer_in_pool(
    wanted_tokens: list[str], pool: list[dict[str, Any]]
) -> tuple[list[str], list[str]]:
    full_hits: list[str] = []
    short_hits: list[str] = []
    for officer in pool:
        oid = str(officer.get("id") or "")
        if not oid:
            continue
        have_full = norm_name(officer.get("name") or "").split()
        if have_full and have_full[0] == wanted_tokens[0] and _is_subsequence(wanted_tokens, have_full):
            full_hits.append(oid)
            continue
        for field in ("short_name", "nickname"):
            val = officer.get(field) or ""
            if not val:
                continue
            have_short = norm_name(val).split()
            if have_short and have_short[0] == wanted_tokens[0] and _is_subsequence(wanted_tokens, have_short):
                short_hits.append(oid)
                break
    return sorted(set(full_hits)), sorted(set(short_hits))


def resolve_officer_label(
    officers: list[dict[str, Any]], raw_label: str, day: str
) -> dict[str, Any]:
    """Conservatively match an officer label from source DOCX on a specific day.

    Never auto-resolves ambiguous names or officers outside ``join_date..leave_date``.
    """
    rank, name_part = _split_rank_and_name(raw_label)
    wanted = norm_name(name_part).split()
    if len(wanted) < 2:
        return {
            "officer_id": None,
            "match_status": "unresolved_name",
            "candidates": [],
            "rank_parsed": rank,
            "rank_hint_candidates": [],
            "short_name_hint_candidates": [],
        }

    on_force = [o for o in officers if _is_on_force(o, day)]
    full_hits, short_hits = _match_officer_in_pool(wanted, on_force)

    if len(full_hits) == 1:
        return {
            "officer_id": full_hits[0],
            "match_status": "exact_full_name",
            "candidates": full_hits,
            "rank_parsed": rank,
            "rank_hint_candidates": [],
            "short_name_hint_candidates": [],
        }

    if len(full_hits) > 1:
        by_id = {o["id"]: o for o in on_force}
        rank_hints = []
        if rank:
            for oid in full_hits:
                eff_rank = _canonical_rank(effective(by_id[oid], day).get("role") or "")
                if eff_rank == rank:
                    rank_hints.append(oid)
        short_hints = []
        for oid in full_hits:
            sn = norm_name(by_id[oid].get("short_name") or "").split()
            if sn and sn[0] == wanted[0] and _is_subsequence(wanted, sn):
                short_hints.append(oid)
        return {
            "officer_id": None,
            "match_status": "ambiguous_name",
            "candidates": full_hits,
            "rank_parsed": rank,
            "rank_hint_candidates": sorted(set(rank_hints)),
            "short_name_hint_candidates": sorted(set(short_hints)),
        }

    if len(short_hits) == 1:
        return {
            "officer_id": short_hits[0],
            "match_status": "short_name_unique",
            "candidates": short_hits,
            "rank_parsed": rank,
            "rank_hint_candidates": [],
            "short_name_hint_candidates": short_hits,
        }

    if len(short_hits) > 1:
        return {
            "officer_id": None,
            "match_status": "ambiguous_name",
            "candidates": short_hits,
            "rank_parsed": rank,
            "rank_hint_candidates": [],
            "short_name_hint_candidates": short_hits,
        }

    # Check officers outside join_date..leave_date to surface date/scope mismatches
    # rather than silently hiding them as unknown names.
    all_full, all_short = _match_officer_in_pool(wanted, officers)
    out_of_range = sorted(set(all_full or all_short))
    if out_of_range:
        return {
            "officer_id": None,
            "match_status": "outside_force_dates",
            "candidates": out_of_range,
            "rank_parsed": rank,
            "rank_hint_candidates": [],
            "short_name_hint_candidates": [],
        }

    return {
        "officer_id": None,
        "match_status": "unresolved_name",
        "candidates": [],
        "rank_parsed": rank,
        "rank_hint_candidates": [],
        "short_name_hint_candidates": [],
    }


def _extract_departments_from_clause(clause: str) -> tuple[list[str], list[str]]:
    """Map a department-anchored Arabic clause to canonical department names + non-catalog topics."""
    normalized = _norm_ar(clause)
    departments: list[str] = []
    non_catalog: list[str] = []

    has_ops = _norm_ar("العمليات") in normalized or _norm_ar("عمليات") in normalized
    has_officers_affairs = any(
        _norm_ar(phrase) in normalized for phrase in ("شئون الضباط", "شؤون الضباط")
    )
    if has_ops and has_officers_affairs:
        departments.append("قسم العمليات وشئون الضباط")
    elif has_ops:
        departments.append("قسم العمليات")
    elif has_officers_affairs:
        departments.append("قسم العمليات وشئون الضباط")

    for dept_name, needles in _DEPARTMENT_TOPIC_RULES:
        if any(_norm_ar(n) in normalized for n in needles):
            departments.append(dept_name)

    # Standalone `الشئون` / `الشؤون` inside a follow-up clause (e.g., `متابعة أعمال الشئون`)
    # refers to `قسم الشئون الإدارية` when not qualified by `الضباط`, `المجندين`, `الأفراد`, or `المالية`.
    admin_affair_needles = (_norm_ar("الشئون"), _norm_ar("الشؤون"), _norm_ar("شئون"), _norm_ar("شؤون"))
    admin_affair_exclusions = (
        _norm_ar("شئون الضباط"),
        _norm_ar("شؤون الضباط"),
        _norm_ar("شئون مجندين"),
        _norm_ar("شئون المجندين"),
        _norm_ar("شئون الافراد"),
        _norm_ar("شؤون الافراد"),
        _norm_ar("الشئون المالية"),
        _norm_ar("شئون مالية"),
    )
    if "قسم الشئون الإدارية" not in departments and any(n in normalized for n in admin_affair_needles):
        cleaned_affairs = normalized
        for excl in admin_affair_exclusions:
            cleaned_affairs = cleaned_affairs.replace(excl, "")
        if any(n in cleaned_affairs for n in admin_affair_needles):
            departments.append("قسم الشئون الإدارية")

    # Standalone `الامن` inside a follow-up clause (e.g., `متابعة اعمال الامن والمركبات`,
    # `متابعة اعمال الامن والحملة`, `متابعة اعمال الامن`) excluding `قوات الامن` / `امن وطني`.
    if "قسم الأمن والتحريات" not in departments:
        cleaned_sec = (
            normalized.replace(_norm_ar("قوات الأمن"), "")
            .replace(_norm_ar("أمن وطني"), "")
            .replace(_norm_ar("الأمن الوطني"), "")
        )
        if re.search(r"(?:^|\s)الامن(?:\s|$)", cleaned_sec):
            departments.append("قسم الأمن والتحريات")

    for topic, needles in _NON_CATALOG_TOPICS:
        if any(_norm_ar(n) in normalized for n in needles):
            non_catalog.append(topic)

    return sorted(set(departments)), sorted(set(non_catalog))


def _analyze_department_text(raw_text: str) -> dict[str, Any] | None:
    """Detect explicit role text or daily department follow-up clauses in a text snippet.

    Returns None when the text has no department-anchored signal.
    """
    text = re.sub(r"\s+", " ", str(raw_text or "").strip())
    if not text:
        return None

    explicit_roles: list[tuple[str, str]] = []
    for match in _EXPLICIT_HEAD_RE.finditer(text):
        explicit_roles.append(("explicit_head", _norm_dept_name(match.group(1))))
    for match in _EXPLICIT_MEMBER_RE.finditer(text):
        explicit_roles.append(("explicit_member", _norm_dept_name(match.group(1))))
    for match in _EXPLICIT_DEPUTY_RE.finditer(text):
        explicit_roles.append(("explicit_deputy", _norm_dept_name(match.group(1))))

    followup_clauses: list[str] = []
    raw_parts = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"[+\n]+", text)]
    for idx, part in enumerate(raw_parts):
        if not part:
            continue
        if _FOLLOWUP_RE.search(part):
            combined = part
            # Preserve split continuation like `متابعة اعمال العمليات+ شئون الضباط`
            if idx + 1 < len(raw_parts) and _norm_ar(raw_parts[idx + 1]) in (
                _norm_ar("شئون الضباط"),
                _norm_ar("شؤون الضباط"),
            ):
                combined = f"{part} + {raw_parts[idx + 1]}"
            followup_clauses.append(combined)

    if not explicit_roles and not followup_clauses:
        return None

    depts: set[str] = set()
    non_catalog: set[str] = set()
    for _role, target in explicit_roles:
        d_list, nc_list = _extract_departments_from_clause(target)
        if d_list:
            depts.update(d_list)
        elif target:
            depts.add(target)
        non_catalog.update(nc_list)

    for clause in followup_clauses:
        d_list, nc_list = _extract_departments_from_clause(clause)
        depts.update(d_list)
        non_catalog.update(nc_list)

    if explicit_roles:
        primary_role = explicit_roles[0][0]
    elif depts or non_catalog:
        primary_role = "daily_department_work"
    else:
        primary_role = "unclassified_department_mention"

    return {
        "has_explicit_role": bool(explicit_roles),
        "explicit_roles": [{"role": r, "target": t} for r, t in explicit_roles],
        "followup_clauses": followup_clauses,
        "role_claim": primary_role,
        "departments_mentioned": sorted(depts),
        "non_catalog_topics": sorted(non_catalog),
        "has_time_split_or_period": bool(_TIME_SPLIT_RE.search(text)),
        "has_other_service_in_snippet": bool(_OTHER_SERVICE_RE.search(text)),
    }


def _heuristic_proposed_departments(
    officers: list[dict[str, Any]], day: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Read-only mirror of ``backend.departments.proposed_departments(data, day)``.

    Also returns any multi-head heuristic conflicts that ``proposed_departments``
    silently drops by keeping only the first head.
    """
    by_key: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    head_candidates: dict[str, list[dict[str, str]]] = defaultdict(list)

    for person in officers:
        if not _is_on_force(person, day):
            continue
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
                    "name": dept_name,
                    "head_id": None,
                    "member_ids": [],
                    "sources": [],
                }
                by_key[key] = entry
                order.append(key)
            if head_match:
                head_candidates[key].append(
                    {"officer_id": person["id"], "post": str(post), "part": part}
                )
                if not entry["head_id"]:
                    entry["head_id"] = person["id"]
                entry["sources"].append(
                    {"officer_id": person["id"], "role": "heuristic_head_from_post", "raw_post": str(post)}
                )
            elif member_match:
                if person["id"] != entry["head_id"] and person["id"] not in entry["member_ids"]:
                    entry["member_ids"].append(person["id"])
                entry["sources"].append(
                    {"officer_id": person["id"], "role": "heuristic_member_from_post", "raw_post": str(post)}
                )

    conflicts: list[dict[str, Any]] = []
    for key in order:
        heads = head_candidates.get(key) or []
        unique_head_ids = sorted({h["officer_id"] for h in heads})
        if len(unique_head_ids) > 1:
            conflicts.append(
                {
                    "department": by_key[key]["name"],
                    "officer_ids": unique_head_ids,
                    "posts": heads,
                }
            )
    return [by_key[k] for k in order], conflicts


def _rel_path(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _load_core_readonly(data_dir: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """Load command and force JSON strictly read-only without touching backend.store."""
    core_dir = data_dir / "core"
    command_path = core_dir / "command.json"
    force_path = core_dir / "force.json"
    legacy_core = data_dir / "core.json"

    paths: dict[str, str] = {}
    if command_path.is_file() or force_path.is_file():
        command_data = (
            json.loads(command_path.read_text(encoding="utf-8"))
            if command_path.is_file()
            else {}
        )
        force_data = (
            json.loads(force_path.read_text(encoding="utf-8"))
            if force_path.is_file()
            else {}
        )
        if command_path.is_file():
            paths["command"] = _rel_path(command_path, data_dir.parent)
        if force_path.is_file():
            paths["force"] = _rel_path(force_path, data_dir.parent)
    elif legacy_core.is_file():
        blob = json.loads(legacy_core.read_text(encoding="utf-8"))
        command_data = {
            "command": blob.get("command") or {},
            "command_groups": blob.get("command_groups") or {},
            "command_history": blob.get("command_history") or [],
            "department_history": blob.get("department_history") or [],
        }
        force_data = {"officers": blob.get("officers") or []}
        rel = _rel_path(legacy_core, data_dir.parent)
        paths["command"] = rel
        paths["force"] = rel
    else:
        command_data = {}
        force_data = {"officers": []}
    return command_data, force_data, paths


def _load_change_log_counts(data_dir: Path, start: str, end: str) -> dict[str, Any]:
    log_path = data_dir / "changes" / "log.jsonl"
    if not log_path.is_file():
        return {"present": False, "path": None, "by_day": {}, "by_entity": {}, "department_events": []}
    by_day: Counter[str] = Counter()
    by_entity: Counter[str] = Counter()
    dept_events: list[dict[str, Any]] = []
    with log_path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict):
                continue
            entity = str(entry.get("entity") or "")
            day = str(entry.get("day") or "")
            if "department" in entity:
                dept_events.append(
                    {
                        "day": day,
                        "entity": entity,
                        "action": str(entry.get("action") or ""),
                        "key": entry.get("key"),
                    }
                )
            if start <= day <= end:
                by_day[day] += 1
                by_entity[entity] += 1
    dept_events.sort(key=lambda item: (item["day"], item["entity"], str(item["key"] or ""), item["action"]))
    return {
        "present": True,
        "path": _rel_path(log_path, data_dir.parent),
        "by_day": dict(sorted(by_day.items())),
        "by_entity": dict(sorted(by_entity.items())),
        "department_events": dept_events,
    }


def _scan_store_inventory(data_dir: Path) -> dict[str, Any]:
    """Scan store boundaries (last complete day JSON, partial day folders, last board DOCX)."""
    days_root = data_dir / "days"
    complete_days: list[str] = []
    partial_folders: list[dict[str, Any]] = []
    if days_root.is_dir():
        for year_dir in sorted(days_root.iterdir()):
            if not year_dir.is_dir() or not year_dir.name.isdigit():
                continue
            for month_dir in sorted(year_dir.iterdir()):
                if not month_dir.is_dir() or not month_dir.name.isdigit():
                    continue
                for entry in sorted(month_dir.iterdir()):
                    if entry.is_file() and entry.suffix == ".json" and _DATE_RE.match(entry.stem):
                        complete_days.append(entry.stem)
                    elif entry.is_dir() and _DATE_RE.match(entry.name):
                        components = sorted(p.name for p in entry.iterdir() if p.is_file() and p.suffix == ".json")
                        if not components:
                            continue
                        if "officers.json" in components:
                            complete_days.append(entry.name)
                        else:
                            partial_folders.append(
                                {
                                    "day": entry.name,
                                    "path": _rel_path(entry, data_dir.parent),
                                    "components": components,
                                }
                            )

    board_dir = data_dir / "source_docs" / "board"
    board_days: list[str] = []
    if board_dir.is_dir():
        for entry in sorted(board_dir.iterdir()):
            if entry.is_file() and entry.suffix.lower() == ".docx" and _DATE_RE.match(entry.stem):
                board_days.append(entry.stem)

    complete_days = sorted(set(complete_days))
    board_days = sorted(set(board_days))
    return {
        "complete_day_json_first_date": complete_days[0] if complete_days else None,
        "complete_day_json_last_date": complete_days[-1] if complete_days else None,
        "partial_day_folders": partial_folders,
        "board_docx_first_date": board_days[0] if board_days else None,
        "board_docx_last_date": board_days[-1] if board_days else None,
    }


def _read_day_json_readonly(data_dir: Path, day: str) -> tuple[str, Path | None, dict[str, Any] | None, list[str]]:
    """Read a day's JSON from legacy file or folder layout strictly read-only."""
    base = data_dir / "days" / day[:4] / day[5:7]
    legacy_file = base / f"{day}.json"
    folder = base / day

    if legacy_file.is_file():
        try:
            blob = json.loads(legacy_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return "read_error", legacy_file, None, []
        if not isinstance(blob, dict):
            return "read_error", legacy_file, None, []
        return "present_file", legacy_file, blob, []

    if folder.is_dir():
        components = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix == ".json")
        if not components:
            return "missing", None, None, []
        merged: dict[str, Any] = {}
        names: list[str] = []
        for comp in components:
            names.append(comp.name)
            try:
                part = json.loads(comp.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return "read_error", folder, None, names
            if isinstance(part, dict):
                merged.update(part)
        if "officer_states" in merged:
            return "present_folder_complete", folder, merged, names
        return "partial_folder", folder, merged, names

    return "missing", None, None, []


def _read_docx_header_dates(docx_path: Path) -> tuple[list[str], list[str]]:
    header_texts: list[str] = []
    parsed_dates: set[str] = set()
    with zipfile.ZipFile(docx_path) as package:
        for name in sorted(package.namelist()):
            if name.startswith("word/header") and name.endswith(".xml"):
                root = ET.fromstring(package.read(name))
                text = "".join(node.text or "" for node in root.iter(W + "t")).strip()
                if text:
                    header_texts.append(re.sub(r"\s+", " ", text))
                    for found in dates_in_text(text):
                        parsed_dates.add(found.isoformat())
    return header_texts, sorted(parsed_dates)


def _extract_docx_evidence(
    docx_path: Path,
    source_path: str,
    day: str,
    officers: list[dict[str, Any]],
) -> dict[str, Any]:
    """Extract department evidence, header dates, and officer-match diagnostics from a board DOCX."""
    try:
        raw = read_docx_raw(docx_path)
        header_texts, header_dates = _read_docx_header_dates(docx_path)
        records = _extract_board({"date": day, "role": "board", "path": source_path}, raw)
    except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError, ValueError) as exc:
        return {
            "status": "read_error",
            "error": f"{type(exc).__name__}: {exc}",
            "header_texts": [],
            "header_dates": [],
            "date_status": "read_error",
            "evidence": [],
            "name_issues": [],
        }

    if not header_dates:
        date_status = "missing_date"
    elif day in header_dates:
        date_status = "matched"
    else:
        date_status = "mismatch"

    evidence: list[dict[str, Any]] = []
    name_issues: list[dict[str, Any]] = []

    # 1) Body paragraphs (e.g., transfer-movement notes like `رائد / محمد مسعد < رئيس قسم التدريب`)
    context_heading = ""
    for p_idx, para in enumerate(raw.paragraphs):
        clean_para = re.sub(r"\s+", " ", para.strip())
        if not clean_para:
            continue
        if clean_para.startswith("*") or "ملحوظ" in clean_para:
            context_heading = clean_para
        analysis = _analyze_department_text(clean_para)
        if not analysis:
            continue
        officer_raw = clean_para.split("<", 1)[0].strip() if "<" in clean_para else clean_para
        match = resolve_officer_label(officers, officer_raw, day)
        is_explicit = analysis["has_explicit_role"]
        confidence = (
            "medium"
            if (is_explicit and match["officer_id"])
            else "low"
        )
        evidence.append(
            {
                "evidence_class": (
                    "explicit_source_docx_role"
                    if is_explicit
                    else "explicit_source_docx_department_work"
                ),
                "role_claim": analysis["role_claim"],
                "confirmed": False,
                "confirmed_head_deputy_or_dedication": False,
                "requires_human_review": True,
                "is_heuristic": False,
                "confidence": confidence,
                "source_path": source_path,
                "source_location": f"paragraph[{p_idx}]",
                "section": "paragraph_note",
                "context_heading": context_heading,
                "raw_snippet": clean_para,
                "officer_raw": officer_raw,
                "officer_id": match["officer_id"],
                "officer_match_status": match["match_status"],
                "officer_candidates": match["candidates"],
                "rank_hint_candidates": match["rank_hint_candidates"],
                "departments_mentioned": analysis["departments_mentioned"],
                "non_catalog_topics": analysis["non_catalog_topics"],
                "has_time_split_or_period": analysis["has_time_split_or_period"],
                "has_other_service_in_snippet": analysis["has_other_service_in_snippet"],
            }
        )
        if match["match_status"] in ("ambiguous_name", "unresolved_name", "outside_force_dates"):
            name_issues.append(
                {
                    "issue_type": match["match_status"],
                    "source_path": source_path,
                    "source_location": f"paragraph[{p_idx}]",
                    "section": "paragraph_note",
                    "officer_raw": officer_raw,
                    "candidates": match["candidates"],
                    "rank_hint_candidates": match["rank_hint_candidates"],
                    "short_name_hint_candidates": match["short_name_hint_candidates"],
                    "raw_snippet": clean_para,
                }
            )

    # 2) Table rows split into logical halves via importer.extract._extract_board
    current_section: dict[int, str] = {0: "basic", 1: "emergency"}
    half_labels = next(
        (rec.get("half_labels") or [] for rec in records if rec.get("record_type") == "header"),
        [],
    )
    for half_idx, h_label in enumerate(half_labels):
        sec = _board_section(h_label)
        if sec:
            current_section[half_idx] = sec

    seen_rows: set[tuple[str, str, str]] = set()
    for rec in records:
        rec_type = rec.get("record_type")
        if rec_type not in ("board_row", "board_label"):
            continue
        half = int(rec.get("half") or 0)
        table_idx = rec.get("table_index")
        row_idx = rec.get("row_index")
        label = re.sub(r"\s+", " ", str(rec.get("label") or "").strip())
        manning = re.sub(r"\s+", " ", str(rec.get("manning") or "").strip())
        heading = _board_section(label)
        if heading and not manning:
            current_section[half] = heading
            continue
        section = current_section.get(half, "basic" if half == 0 else "emergency")

        # Determine officer field vs task text field
        label_has_rank = bool(_RANK_PREFIX_RE.match(label))
        manning_has_rank = bool(_RANK_PREFIX_RE.match(manning))
        if section in ("admin_work", "rests", "outsiders") and label:
            officer_raw = label
            task_text = manning
        elif label_has_rank:
            officer_raw = label
            task_text = manning
        elif manning_has_rank:
            first_part = manning.split("+", 1)[0].strip()
            officer_raw = first_part
            task_text = manning
        else:
            officer_raw = ""
            task_text = f"{label} | {manning}".strip(" |")

        loc = f"table[{table_idx}].row[{row_idx}].half[{half}] ({section})"
        analysis = _analyze_department_text(task_text)
        if analysis is None and section == "admin_work":
            # Still audit officer name resolution for all admin_work rows so
            # ambiguous/unresolved names in عمل بالادارة are never missed.
            if officer_raw and label_has_rank:
                match = resolve_officer_label(officers, officer_raw, day)
                if match["match_status"] in ("ambiguous_name", "unresolved_name", "outside_force_dates"):
                    name_issues.append(
                        {
                            "issue_type": match["match_status"],
                            "source_path": source_path,
                            "source_location": loc,
                            "section": section,
                            "officer_raw": officer_raw,
                            "candidates": match["candidates"],
                            "rank_hint_candidates": match["rank_hint_candidates"],
                            "short_name_hint_candidates": match["short_name_hint_candidates"],
                            "raw_snippet": f"{label} :: {manning}".strip(" :"),
                        }
                    )
            continue

        if analysis is None:
            continue

        dedup_key = (section, officer_raw, task_text)
        if dedup_key in seen_rows:
            continue
        seen_rows.add(dedup_key)

        match = (
            resolve_officer_label(officers, officer_raw, day)
            if officer_raw
            else {
                "officer_id": None,
                "match_status": "unresolved_name",
                "candidates": [],
                "rank_parsed": "",
                "rank_hint_candidates": [],
                "short_name_hint_candidates": [],
            }
        )

        is_explicit = analysis["has_explicit_role"]
        if match["officer_id"] and (analysis["departments_mentioned"] or is_explicit):
            confidence = "high"
        elif match["officer_id"] and analysis["non_catalog_topics"]:
            confidence = "medium"
        else:
            confidence = "low"

        evidence.append(
            {
                "evidence_class": (
                    "explicit_source_docx_role"
                    if is_explicit
                    else "explicit_source_docx_department_work"
                ),
                "role_claim": analysis["role_claim"],
                "confirmed": False,
                "confirmed_head_deputy_or_dedication": False,
                "requires_human_review": True,
                "is_heuristic": False,
                "confidence": confidence,
                "source_path": source_path,
                "source_location": loc,
                "section": section,
                "raw_snippet": task_text,
                "officer_raw": officer_raw,
                "officer_id": match["officer_id"],
                "officer_match_status": match["match_status"],
                "officer_candidates": match["candidates"],
                "rank_hint_candidates": match["rank_hint_candidates"],
                "departments_mentioned": analysis["departments_mentioned"],
                "non_catalog_topics": analysis["non_catalog_topics"],
                "has_time_split_or_period": analysis["has_time_split_or_period"],
                "has_other_service_in_snippet": analysis["has_other_service_in_snippet"],
            }
        )
        if match["match_status"] in ("ambiguous_name", "unresolved_name", "outside_force_dates"):
            name_issues.append(
                {
                    "issue_type": match["match_status"],
                    "source_path": source_path,
                    "source_location": loc,
                    "section": section,
                    "officer_raw": officer_raw,
                    "candidates": match["candidates"],
                    "rank_hint_candidates": match["rank_hint_candidates"],
                    "short_name_hint_candidates": match["short_name_hint_candidates"],
                    "raw_snippet": task_text,
                }
            )

    return {
        "status": "present",
        "error": None,
        "header_texts": header_texts,
        "header_dates": header_dates,
        "date_status": date_status,
        "evidence": evidence,
        "name_issues": name_issues,
    }


def _day_status_as_of(
    status_entry: dict[str, Any] | None,
    day: str,
    as_of: str,
) -> dict[str, Any]:
    """Evaluate day closure semantics matching ``backend/day_status.py:status_of`` as of ``as_of``."""
    entry = dict(status_entry) if isinstance(status_entry, dict) else {}
    reopened_on = str(entry.get("reopened_on") or "").strip() or None

    if reopened_on == as_of:
        closed = False
        auto_closed = False
        explicit_closed = False
        reopened_on_as_of = True
    elif entry.get("closed"):
        closed = True
        auto_closed = False
        explicit_closed = True
        reopened_on_as_of = False
    elif day < as_of:
        closed = True
        auto_closed = True
        explicit_closed = False
        reopened_on_as_of = False
    else:
        closed = False
        auto_closed = False
        explicit_closed = False
        reopened_on_as_of = False

    stage = "closed" if closed else ("not_open" if day > as_of else "open")
    return {
        "is_closed_as_of": closed,
        "stage": stage,
        "auto_closed": auto_closed,
        "explicit_closed": explicit_closed,
        "reopened_on_as_of": reopened_on_as_of,
        "reopened_on": reopened_on,
    }


def _extract_day_json_evidence(
    day_blob: dict[str, Any],
    source_path: str,
    officers_by_id: dict[str, dict[str, Any]],
    command_officer_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    evidence: list[dict[str, Any]] = []
    command_ids = command_officer_ids or set()

    states = day_blob.get("officer_states") or {}
    if isinstance(states, dict):
        for oid in sorted(states):
            st = states[oid]
            if not isinstance(st, dict):
                continue
            officer = officers_by_id.get(oid) or {}
            officer_name = str(officer.get("short_name") or officer.get("name") or "")
            admin_work_flag = bool(st.get("admin_work"))
            admin_work_text_val = str(st.get("admin_work_text") or "").strip()
            seen_by_norm_text: dict[str, dict[str, Any]] = {}
            # Scan authoritative admin_work_text first (see backend/board.py:815-836),
            # then extra and note. Deduplicate identical text per officer while preserving
            # all field names in ``also_present_in_fields``.
            for field in ("admin_work_text", "extra", "note"):
                val = str(st.get(field) or "").strip()
                if not val:
                    continue
                analysis = _analyze_department_text(val)
                if not analysis:
                    continue
                clean_snippet = re.sub(r"\s+", " ", val)
                dedup_key = _norm_ar(clean_snippet)
                existing = seen_by_norm_text.get(dedup_key)
                if existing is not None:
                    if field not in existing["also_present_in_fields"]:
                        existing["also_present_in_fields"].append(field)
                    continue
                # Visibility on board عمل بالإدارة matches backend/board.py:818-836:
                # admin_work_text is authoritative on its own; note/extra only appear
                # when admin_work=True, admin_work_text is empty, and officer is not
                # director/deputy (whose automatic row ignores note/extra).
                if field == "admin_work_text":
                    visible_on_board = True
                else:
                    visible_on_board = (
                        not admin_work_text_val
                        and admin_work_flag
                        and oid not in command_ids
                    )
                confidence = (
                    "medium"
                    if (analysis["departments_mentioned"] or analysis["has_explicit_role"])
                    else "low"
                )
                record = {
                    "evidence_class": (
                        "day_json_explicit_role"
                        if analysis["has_explicit_role"]
                        else "day_json_officer_state_department_work"
                    ),
                    "role_claim": analysis["role_claim"],
                    "confirmed": False,
                    "confirmed_head_deputy_or_dedication": False,
                    "requires_human_review": True,
                    "is_heuristic": False,
                    "confidence": confidence,
                    "source_path": source_path,
                    "source_location": f"officer_states.{oid}.{field}",
                    "source_field": field,
                    "also_present_in_fields": [],
                    "admin_work_flag": admin_work_flag,
                    "has_admin_work_text": bool(admin_work_text_val),
                    "admin_work_visible_on_board": visible_on_board,
                    "overridden_by_admin_work_text": bool(
                        field != "admin_work_text" and admin_work_text_val
                    ),
                    "raw_snippet": clean_snippet,
                    "officer_raw": officer_name,
                    "officer_id": oid,
                    "officer_match_status": (
                        "id_from_json" if oid in officers_by_id else "unknown_officer_id"
                    ),
                    "officer_candidates": [oid] if oid in officers_by_id else [],
                    "departments_mentioned": analysis["departments_mentioned"],
                    "non_catalog_topics": analysis["non_catalog_topics"],
                    "has_time_split_or_period": analysis["has_time_split_or_period"],
                    "has_other_service_in_snippet": analysis["has_other_service_in_snippet"],
                }
                seen_by_norm_text[dedup_key] = record
                evidence.append(record)

    deputies = day_blob.get("department_deputies") or {}
    if isinstance(deputies, dict):
        for dept_id in sorted(deputies):
            entry = deputies[dept_id]
            evidence.append(
                {
                    "evidence_class": "day_json_department_deputy",
                    "role_claim": "stored_department_deputy",
                    "confirmed": False,
                    "confirmed_head_deputy_or_dedication": False,
                    "requires_human_review": True,
                    "is_heuristic": False,
                    "confidence": "medium",
                    "source_path": source_path,
                    "source_location": f"department_deputies.{dept_id}",
                    "raw_snippet": json.dumps(entry, ensure_ascii=False, sort_keys=True),
                    "officer_raw": "",
                    "officer_id": None,
                    "officer_match_status": "stored_deputy_record",
                    "officer_candidates": [],
                    "departments_mentioned": [dept_id],
                    "non_catalog_topics": [],
                    "has_time_split_or_period": False,
                    "has_other_service_in_snippet": False,
                }
            )

    return evidence


def _enumerate_days(start: str, end: str) -> list[str]:
    start_d = date.fromisoformat(start)
    end_d = date.fromisoformat(end)
    if start_d > end_d:
        raise ValueError(f"start date {start} is after end date {end}")
    out: list[str] = []
    current = start_d
    while current <= end_d:
        out.append(current.isoformat())
        current += timedelta(days=1)
    return out


def audit_historical_departments(
    *,
    data_dir: Path,
    start: str = DEFAULT_START,
    end: str = DEFAULT_END,
    as_of: str | None = None,
) -> dict[str, Any]:
    """Run read-only historical department audit over ``[start, end]`` inclusive."""
    days = _enumerate_days(start, end)
    as_of_iso = date.fromisoformat(as_of).isoformat() if as_of is not None else date.today().isoformat()
    command_data, force_data, core_paths = _load_core_readonly(data_dir)
    officers = [o for o in (force_data.get("officers") or []) if isinstance(o, dict) and o.get("id")]
    officers_by_id = {o["id"]: o for o in officers}
    inventory = _scan_store_inventory(data_dir)
    change_log = _load_change_log_counts(data_dir, start, end)

    dept_history = [
        e for e in (command_data.get("department_history") or []) if isinstance(e, dict)
    ]
    dept_history_sorted = sorted(dept_history, key=lambda e: str(e.get("from") or ""))
    first_dept_effective = (
        str(dept_history_sorted[0].get("from") or "") if dept_history_sorted else None
    )

    current_config_reference = {
        "source_path": core_paths.get("command"),
        "reference_only_do_not_backdate": True,
        "confirmed_for_historical_range": False,
        "entry_count": len(dept_history_sorted),
        "effective_dates": [str(e.get("from") or "") for e in dept_history_sorted],
        "first_effective_date": first_dept_effective,
        "latest_active_departments": [
            {
                "id": str(item.get("id") or ""),
                "name": str(item.get("name") or ""),
                "head_id": item.get("head_id"),
                "member_ids": list(item.get("member_ids") or []),
            }
            for item in (dept_history_sorted[-1].get("departments") or [] if dept_history_sorted else [])
            if isinstance(item, dict) and not item.get("retired")
        ],
    }

    issues: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    # Scope-level date/config mismatch checks
    if first_dept_effective and first_dept_effective > end:
        issue = {
            "category": "date_scope_mismatch",
            "code": "department_history_after_audit_range",
            "severity": "warning",
            "source_path": core_paths.get("command"),
            "detail": (
                f"department_history first effective date ({first_dept_effective}) is after "
                f"the requested audit end date ({end}); zero saved department catalog entries "
                "apply to the audited range. Do not backdate the current configuration."
            ),
        }
        issues.append(issue)
        warnings.append(issue)
    elif first_dept_effective and first_dept_effective > start:
        issue = {
            "category": "date_scope_mismatch",
            "code": "department_history_partial_coverage",
            "severity": "warning",
            "source_path": core_paths.get("command"),
            "detail": (
                f"department_history begins on {first_dept_effective}, leaving "
                f"{start}..{first_dept_effective} without saved department catalog coverage."
            ),
        }
        issues.append(issue)
        warnings.append(issue)

    board_last = inventory["board_docx_last_date"]
    if board_last and board_last < end:
        warnings.append(
            {
                "category": "date_scope_mismatch",
                "code": "board_docx_ends_before_range_end",
                "severity": "warning",
                "source_path": _rel_path(data_dir / "source_docs" / "board", data_dir.parent),
                "detail": (
                    f"Original board DOCX documents end on {board_last}, before audit range end {end}; "
                    "days after that date have no original board DOCX evidence."
                ),
            }
        )

    for pf in inventory["partial_day_folders"]:
        warnings.append(
            {
                "category": "partial_day_folder",
                "code": "store_contains_partial_day_folder",
                "severity": "info",
                "day": pf["day"],
                "source_path": pf["path"],
                "components": pf["components"],
                "detail": (
                    f"Day folder {pf['day']} contains only component JSONs ({', '.join(pf['components'])}) "
                    "and is not a complete daily record."
                ),
            }
        )

    parity_report_path = ROOT / "docs" / "dailies-parity-report.md"
    parity_ref = {
        "path": "docs/dailies-parity-report.md",
        "exists": parity_report_path.is_file(),
        "report_date": "2026-10-30",
        "covered_range": "2026-08-01..2026-10-22",
        "comparator_tool": "tools/compare_dailies.py",
        "note": (
            "General daily parity issues (including unflagged historical admin_work notes, "
            "missing 2026-10-22 day JSON, campaign/regularity gaps, and user-edit risks) "
            "are already documented in docs/dailies-parity-report.md and not repeated here."
        ),
    }

    if change_log["present"] and change_log["by_day"]:
        warnings.append(
            {
                "category": "user_edit_risk",
                "code": "existing_change_log_events_in_range",
                "severity": "warning",
                "source_path": change_log["path"],
                "event_count": sum(change_log["by_day"].values()),
                "affected_days": len(change_log["by_day"]),
                "by_entity": change_log["by_entity"],
                "detail": (
                    "Existing daily files in this range have recorded post-import/user edits "
                    "in data/changes/log.jsonl; any future correction step must be targeted and "
                    "non-destructive."
                ),
            }
        )

    summary_counts: Counter[str] = Counter()
    evidence_class_counts: Counter[str] = Counter()
    dept_signals: dict[str, dict[str, Any]] = {}

    def _dept_bucket(name: str) -> dict[str, Any]:
        if name not in dept_signals:
            dept_signals[name] = {
                "explicit_docx_role_days": 0,
                "explicit_docx_role_officers": set(),
                "explicit_docx_work_days": 0,
                "explicit_docx_work_officers": set(),
                "day_json_work_days": 0,
                "day_json_work_officers": set(),
                "heuristic_post_days": 0,
                "heuristic_post_head_ids": set(),
                "heuristic_post_member_ids": set(),
            }
        return dept_signals[name]

    day_reports: list[dict[str, Any]] = []
    missing_day_json_dates: list[str] = []
    partial_day_folder_dates: list[str] = []
    missing_board_docx_dates: list[str] = []
    missing_board_docx_on_or_before_last: list[str] = []
    docx_date_mismatch_dates: list[str] = []
    docx_header_date_missing_dates: list[str] = []

    for day in days:
        day_flags: list[str] = []
        day_evidence: list[dict[str, Any]] = []

        # 1) Saved dated departments from command.json (expected empty before 2026-12-06)
        saved_depts = departments_on(command_data, day)
        if saved_depts:
            summary_counts["days_with_saved_departments"] += 1

        # 2) Day JSON check
        dj_status, dj_path, dj_blob, dj_components = _read_day_json_readonly(data_dir, day)
        dj_rel = _rel_path(dj_path, data_dir.parent) if dj_path else None
        has_import = bool(dj_blob.get("import")) if dj_blob else False
        is_confirmed = bool(dj_blob.get("confirm")) if dj_blob else False
        day_status_info = _day_status_as_of(
            dj_blob.get("status") if dj_blob else None,
            day,
            as_of_iso,
        )
        has_deputies = bool(dj_blob.get("department_deputies")) if dj_blob else False
        change_events = change_log["by_day"].get(day, 0)

        if dj_status in ("present_file", "present_folder_complete"):
            summary_counts["day_json_present"] += 1
        elif dj_status == "partial_folder":
            summary_counts["day_json_partial_folder"] += 1
            partial_day_folder_dates.append(day)
            day_flags.append("partial_day_folder")
            issues.append(
                {
                    "category": "missing_data",
                    "code": "partial_day_folder",
                    "day": day,
                    "source_path": dj_rel,
                    "components": dj_components,
                    "detail": f"Day folder for {day} lacks officer_states (components: {', '.join(dj_components)}).",
                }
            )
        elif dj_status == "read_error":
            summary_counts["day_json_read_error"] += 1
            day_flags.append("day_json_read_error")
            issues.append(
                {
                    "category": "missing_data",
                    "code": "day_json_read_error",
                    "day": day,
                    "source_path": dj_rel,
                    "detail": f"Failed to parse day JSON for {day}.",
                }
            )
        else:
            summary_counts["day_json_missing"] += 1
            missing_day_json_dates.append(day)
            day_flags.append("missing_day_json")
            issues.append(
                {
                    "category": "missing_data",
                    "code": "missing_day_json",
                    "day": day,
                    "source_path": _rel_path(data_dir / "days" / day[:4] / day[5:7] / f"{day}.json", data_dir.parent),
                    "detail": f"No daily JSON found for {day}.",
                }
            )

        if has_import:
            summary_counts["days_with_import_marker"] += 1
        elif dj_blob is not None:
            summary_counts["days_without_import_marker"] += 1
        if is_confirmed:
            summary_counts["days_confirmed"] += 1
        if day_status_info["is_closed_as_of"]:
            summary_counts["days_closed_as_of"] += 1
            if day_status_info["auto_closed"]:
                summary_counts["days_auto_closed_as_of"] += 1
            if day_status_info["explicit_closed"]:
                summary_counts["days_explicit_closed_as_of"] += 1
        else:
            summary_counts["days_open_as_of"] += 1
            if day_status_info["reopened_on_as_of"]:
                summary_counts["days_reopened_on_as_of"] += 1
        if has_deputies:
            summary_counts["days_with_department_deputies"] += 1

        if dj_blob is not None and dj_rel is not None:
            cmd_ids = {
                str(oid) for oid in command_on(command_data, day).values() if oid
            }
            json_ev = _extract_day_json_evidence(
                dj_blob, dj_rel, officers_by_id, command_officer_ids=cmd_ids
            )
            day_evidence.extend(json_ev)

        # 3) Original board DOCX check
        docx_path = data_dir / "source_docs" / "board" / f"{day}.docx"
        docx_rel = _rel_path(docx_path, data_dir.parent)
        if docx_path.is_file():
            docx_res = _extract_docx_evidence(docx_path, docx_rel, day, officers)
            if docx_res["status"] == "present":
                summary_counts["board_docx_present"] += 1
                if docx_res["date_status"] == "mismatch":
                    docx_date_mismatch_dates.append(day)
                    day_flags.append("docx_date_mismatch")
                    issues.append(
                        {
                            "category": "date_scope_mismatch",
                            "code": "docx_date_mismatch",
                            "day": day,
                            "source_path": docx_rel,
                            "header_dates": docx_res["header_dates"],
                            "header_texts": docx_res["header_texts"],
                            "detail": f"Board DOCX header date(s) {docx_res['header_dates']} do not match filename date {day}.",
                        }
                    )
                elif docx_res["date_status"] == "missing_date":
                    docx_header_date_missing_dates.append(day)
                    day_flags.append("docx_header_date_missing")
                    issues.append(
                        {
                            "category": "date_scope_mismatch",
                            "code": "docx_header_date_missing",
                            "day": day,
                            "source_path": docx_rel,
                            "header_texts": docx_res["header_texts"],
                            "detail": f"Board DOCX header for {day} contains no parseable date.",
                        }
                    )

                day_evidence.extend(docx_res["evidence"])
                for ni in docx_res["name_issues"]:
                    code = ni["issue_type"]
                    day_flags.append(code)
                    issues.append(
                        {
                            "category": "name_resolution",
                            "code": code,
                            "day": day,
                            **ni,
                        }
                    )
            else:
                summary_counts["board_docx_read_error"] += 1
                day_flags.append("docx_read_error")
                issues.append(
                    {
                        "category": "missing_data",
                        "code": "docx_read_error",
                        "day": day,
                        "source_path": docx_rel,
                        "error": docx_res["error"],
                        "detail": f"Could not read board DOCX for {day}: {docx_res['error']}",
                    }
                )
        else:
            docx_res = {
                "status": "missing",
                "error": None,
                "header_texts": [],
                "header_dates": [],
                "date_status": "not_applicable",
                "evidence": [],
                "name_issues": [],
            }
            summary_counts["board_docx_missing"] += 1
            missing_board_docx_dates.append(day)
            if board_last and day <= board_last:
                missing_board_docx_on_or_before_last.append(day)
            day_flags.append("missing_board_docx")
            issues.append(
                {
                    "category": "missing_data",
                    "code": "missing_board_docx",
                    "day": day,
                    "source_path": docx_rel,
                    "within_board_archive_span": bool(board_last and day <= board_last),
                    "detail": (
                        f"Original board DOCX missing for {day} "
                        + (
                            "(gap within archive span)"
                            if (board_last and day <= board_last)
                            else f"(after last board DOCX {board_last})"
                            if board_last
                            else "(no board DOCX files found)"
                        )
                    ),
                }
            )

        # 4) Heuristic proposed departments from officer post history (strictly unconfirmed)
        heuristics, post_conflicts = _heuristic_proposed_departments(officers, day)
        force_source_path = core_paths.get("force") or _rel_path(data_dir / "core" / "force.json", data_dir.parent)
        for prop in heuristics:
            for src in prop["sources"]:
                oid = src["officer_id"]
                officer = officers_by_id.get(oid) or {}
                day_evidence.append(
                    {
                        "evidence_class": "heuristic_proposed_department_from_post",
                        "role_claim": src["role"],
                        "confirmed": False,
                        "confirmed_head_deputy_or_dedication": False,
                        "requires_human_review": True,
                        "is_heuristic": True,
                        "confidence": "heuristic_only",
                        "source_path": force_source_path,
                        "source_location": f"officers.{oid}.effective({day}).post",
                        "raw_snippet": src["raw_post"],
                        "officer_raw": str(officer.get("short_name") or officer.get("name") or ""),
                        "officer_id": oid,
                        "officer_match_status": "id_from_force",
                        "officer_candidates": [oid],
                        "departments_mentioned": [prop["name"]],
                        "non_catalog_topics": [],
                        "has_time_split_or_period": False,
                        "has_other_service_in_snippet": "+" in src["raw_post"],
                    }
                )
        for pconf in post_conflicts:
            day_flags.append("multiple_post_heads_for_department")
            issues.append(
                {
                    "category": "conflicting_evidence",
                    "code": "multiple_post_heads_for_department",
                    "day": day,
                    "source_path": force_source_path,
                    "department": pconf["department"],
                    "officer_ids": pconf["officer_ids"],
                    "detail": (
                        f"Multiple officers claim head of {pconf['department']} in effective post on {day}: "
                        f"{', '.join(pconf['officer_ids'])}."
                    ),
                }
            )

        # 5) Cross-source consistency checks for the day (DOCX vs Day JSON vs Heuristic)
        docx_work_items = [
            e for e in day_evidence if e["evidence_class"] == "explicit_source_docx_department_work"
        ]
        json_work_items = [
            e
            for e in day_evidence
            if e["evidence_class"]
            in ("day_json_officer_state_department_work", "day_json_explicit_role")
        ]
        heur_by_dept: dict[str, set[str]] = defaultdict(set)
        for prop in heuristics:
            for src in prop["sources"]:
                heur_by_dept[prop["name"]].add(src["officer_id"])

        # Flag when DOCX shows department work by a resolved officer who is NOT
        # the heuristic post head/member for that department (potential deputy/cover or change)
        seen_post_diffs: set[tuple[str, str, str]] = set()
        for item in docx_work_items:
            oid = item.get("officer_id")
            if not oid:
                continue
            for dept_name in item["departments_mentioned"]:
                expected = heur_by_dept.get(dept_name)
                diff_key = (dept_name, oid, item["raw_snippet"])
                if expected and oid not in expected and diff_key not in seen_post_diffs:
                    seen_post_diffs.add(diff_key)
                    day_flags.append("docx_work_differs_from_post_heuristic")
                    issues.append(
                        {
                            "category": "conflicting_evidence",
                            "code": "docx_work_differs_from_post_heuristic",
                            "day": day,
                            "source_path": item["source_path"],
                            "source_location": item["source_location"],
                            "department": dept_name,
                            "docx_officer_id": oid,
                            "heuristic_post_officer_ids": sorted(expected),
                            "raw_snippet": item["raw_snippet"],
                            "detail": (
                                f"Board DOCX shows {oid} performing follow-up work for {dept_name} "
                                f"while officer post heuristic lists {', '.join(sorted(expected))} "
                                "(possible temporary coverage/deputy or historical role change; do not auto-confirm)."
                            ),
                        }
                    )

        # Compare resolved officers between board DOCX and day JSON (including
        # admin_work_text, extra, and note) only when both sources are present.
        # Unresolved/ambiguous DOCX rows (officer_id is None) are excluded to avoid
        # false positives. Neither source is auto-selected on mismatch.
        if dj_blob is not None and docx_res["status"] == "present":
            docx_by_oid: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for item in docx_work_items:
                if item.get("officer_id"):
                    docx_by_oid[item["officer_id"]].append(item)
            json_by_oid: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for item in json_work_items:
                if item.get("officer_id"):
                    json_by_oid[item["officer_id"]].append(item)

            missing_in_json = sorted(set(docx_by_oid) - set(json_by_oid))
            if missing_in_json:
                day_flags.append("docx_department_work_missing_in_day_json")
                issues.append(
                    {
                        "category": "conflicting_evidence",
                        "code": "docx_department_work_missing_in_day_json",
                        "day": day,
                        "source_path": docx_rel,
                        "day_json_path": dj_rel,
                        "officer_ids": missing_in_json,
                        "detail": (
                            f"Board DOCX has department-work snippets for {', '.join(missing_in_json)} "
                            f"on {day} with no matching department-work text in day JSON officer_states."
                        ),
                    }
                )

            for oid in sorted(set(docx_by_oid) & set(json_by_oid)):
                docx_items = docx_by_oid[oid]
                json_items = json_by_oid[oid]
                docx_depts = sorted(
                    {d for item in docx_items for d in item["departments_mentioned"]}
                )
                json_depts = sorted(
                    {d for item in json_items for d in item["departments_mentioned"]}
                )
                if docx_depts != json_depts:
                    day_flags.append("docx_day_json_department_mismatch")
                    issues.append(
                        {
                            "category": "conflicting_evidence",
                            "code": "docx_day_json_department_mismatch",
                            "day": day,
                            "officer_id": oid,
                            "requires_human_review": True,
                            "source_path": docx_rel,
                            "source_location": ", ".join(
                                sorted({item["source_location"] for item in docx_items})
                            ),
                            "day_json_path": dj_rel,
                            "day_json_locations": sorted(
                                {item["source_location"] for item in json_items}
                            ),
                            "docx_departments": docx_depts,
                            "day_json_departments": json_depts,
                            "docx_only_departments": sorted(
                                set(docx_depts) - set(json_depts)
                            ),
                            "day_json_only_departments": sorted(
                                set(json_depts) - set(docx_depts)
                            ),
                            "docx_snippets": sorted(
                                {item["raw_snippet"] for item in docx_items}
                            ),
                            "day_json_snippets": sorted(
                                {item["raw_snippet"] for item in json_items}
                            ),
                            "detail": (
                                f"Officer {oid} on {day} has different department sets in board DOCX "
                                f"({', '.join(docx_depts) or 'none'}) vs day JSON "
                                f"({', '.join(json_depts) or 'none'}); requires human review "
                                "(do not auto-select either source)."
                            ),
                        }
                    )

        # Separate board-visibility warning: flag day JSON department-work text in
        # note/extra that is not rendered in عمل بالإدارة (neither admin_work=True
        # nor authoritative admin_work_text; matches backend/board.py:818-836).
        if dj_blob is not None and json_work_items:
            json_vis_by_oid: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for item in json_work_items:
                if item.get("officer_id"):
                    json_vis_by_oid[item["officer_id"]].append(item)
            hidden_oids: list[str] = []
            hidden_locations: list[str] = []
            for oid in sorted(json_vis_by_oid):
                items = json_vis_by_oid[oid]
                if not any(item.get("admin_work_visible_on_board") for item in items):
                    hidden_oids.append(oid)
                    hidden_locations.extend(item["source_location"] for item in items)
            if hidden_oids:
                day_flags.append("day_json_department_work_not_visible_in_admin_work")
                issues.append(
                    {
                        "category": "visibility_warning",
                        "code": "day_json_department_work_not_visible_in_admin_work",
                        "day": day,
                        "source_path": dj_rel,
                        "officer_ids": sorted(hidden_oids),
                        "source_locations": sorted(set(hidden_locations)),
                        "detail": (
                            f"Day JSON officer_states has department-work text for "
                            f"{', '.join(sorted(hidden_oids))} on {day} that is not visible in "
                            "عمل بالإدارة (requires admin_work=True or authoritative admin_work_text)."
                        ),
                    }
                )

        # Aggregate counts and per-department signals (deduplicated per day)
        day_depts_docx_role: set[str] = set()
        day_depts_docx_work: set[str] = set()
        day_depts_json_work: set[str] = set()
        day_depts_heur: set[str] = set()

        for item in day_evidence:
            ec = item["evidence_class"]
            evidence_class_counts[ec] += 1
            oid = item.get("officer_id")
            for dept_name in item["departments_mentioned"]:
                bucket = _dept_bucket(dept_name)
                if ec == "explicit_source_docx_role":
                    day_depts_docx_role.add(dept_name)
                    if oid:
                        bucket["explicit_docx_role_officers"].add(oid)
                elif ec == "explicit_source_docx_department_work":
                    day_depts_docx_work.add(dept_name)
                    if oid:
                        bucket["explicit_docx_work_officers"].add(oid)
                elif ec in ("day_json_officer_state_department_work", "day_json_explicit_role"):
                    day_depts_json_work.add(dept_name)
                    if oid:
                        bucket["day_json_work_officers"].add(oid)
                elif ec == "heuristic_proposed_department_from_post":
                    day_depts_heur.add(dept_name)
                    if oid and item["role_claim"] == "heuristic_head_from_post":
                        bucket["heuristic_post_head_ids"].add(oid)
                    elif oid and item["role_claim"] == "heuristic_member_from_post":
                        bucket["heuristic_post_member_ids"].add(oid)

        for dname in day_depts_docx_role:
            _dept_bucket(dname)["explicit_docx_role_days"] += 1
        for dname in day_depts_docx_work:
            _dept_bucket(dname)["explicit_docx_work_days"] += 1
        for dname in day_depts_json_work:
            _dept_bucket(dname)["day_json_work_days"] += 1
        for dname in day_depts_heur:
            _dept_bucket(dname)["heuristic_post_days"] += 1

        if any(e["evidence_class"].startswith("explicit_source_docx") for e in day_evidence):
            summary_counts["days_with_docx_department_evidence"] += 1
        if any(e["evidence_class"].startswith("day_json_") for e in day_evidence):
            summary_counts["days_with_day_json_department_evidence"] += 1
        if any(e["evidence_class"] == "heuristic_proposed_department_from_post" for e in day_evidence):
            summary_counts["days_with_heuristic_post_proposals"] += 1

        # Deterministic ordering of evidence and flags within each day
        day_evidence.sort(
            key=lambda e: (
                e["evidence_class"],
                e["source_path"],
                e["source_location"],
                str(e.get("officer_id") or ""),
                e["raw_snippet"],
            )
        )
        day_reports.append(
            {
                "day": day,
                "coverage": {
                    "day_json_status": dj_status,
                    "day_json_path": dj_rel,
                    "board_docx_status": docx_res["status"],
                    "board_docx_path": docx_rel if docx_path.is_file() else None,
                    "board_docx_header_dates": docx_res["header_dates"],
                    "board_docx_date_status": docx_res["date_status"],
                    "has_import_marker": has_import,
                    "is_confirmed": is_confirmed,
                    "is_closed_as_of": day_status_info["is_closed_as_of"],
                    "day_status_stage": day_status_info["stage"],
                    "day_status_auto_closed": day_status_info["auto_closed"],
                    "day_status_explicit_closed": day_status_info["explicit_closed"],
                    "day_status_reopened_on_as_of": day_status_info["reopened_on_as_of"],
                    "day_status_reopened_on": day_status_info["reopened_on"],
                    "has_department_deputies": has_deputies,
                    "change_log_event_count": change_events,
                },
                "saved_departments_on_day": {
                    "source_path": core_paths.get("command"),
                    "count": len(saved_depts),
                    "departments": saved_depts,
                },
                "evidence": day_evidence,
                "flags": sorted(set(day_flags)),
            }
        )

    serialized_dept_signals: dict[str, Any] = {}
    for dept_name in sorted(dept_signals):
        b = dept_signals[dept_name]
        serialized_dept_signals[dept_name] = {
            "confirmed_historical_catalog": False,
            "explicit_docx_role_days": b["explicit_docx_role_days"],
            "explicit_docx_role_officers": sorted(b["explicit_docx_role_officers"]),
            "explicit_docx_work_days": b["explicit_docx_work_days"],
            "explicit_docx_work_officers": sorted(b["explicit_docx_work_officers"]),
            "day_json_work_days": b["day_json_work_days"],
            "day_json_work_officers": sorted(b["day_json_work_officers"]),
            "heuristic_post_days": b["heuristic_post_days"],
            "heuristic_post_head_ids": sorted(b["heuristic_post_head_ids"]),
            "heuristic_post_member_ids": sorted(b["heuristic_post_member_ids"]),
        }

    issues.sort(
        key=lambda item: (
            str(item.get("day") or ""),
            str(item.get("category") or ""),
            str(item.get("code") or ""),
            str(item.get("source_path") or ""),
            str(item.get("source_location") or ""),
            str(item.get("detail") or item.get("raw_snippet") or ""),
        )
    )
    computed_issue_counts = Counter(str(item.get("code") or "") for item in issues)

    summary = {
        "range": {"from": start, "to": end, "total_days": len(days), "as_of": as_of_iso},
        "coverage": {
            "day_json_present": summary_counts["day_json_present"],
            "day_json_missing": summary_counts["day_json_missing"],
            "day_json_partial_folder": summary_counts["day_json_partial_folder"],
            "day_json_read_error": summary_counts["day_json_read_error"],
            "board_docx_present": summary_counts["board_docx_present"],
            "board_docx_missing": summary_counts["board_docx_missing"],
            "board_docx_missing_within_archive_span": len(missing_board_docx_on_or_before_last),
            "board_docx_read_error": summary_counts["board_docx_read_error"],
            "days_with_saved_departments": summary_counts["days_with_saved_departments"],
            "days_with_department_deputies": summary_counts["days_with_department_deputies"],
            "days_with_import_marker": summary_counts["days_with_import_marker"],
            "days_without_import_marker": summary_counts["days_without_import_marker"],
            "days_confirmed": summary_counts["days_confirmed"],
            "days_closed_as_of": summary_counts["days_closed_as_of"],
            "days_auto_closed_as_of": summary_counts["days_auto_closed_as_of"],
            "days_explicit_closed_as_of": summary_counts["days_explicit_closed_as_of"],
            "days_reopened_on_as_of": summary_counts["days_reopened_on_as_of"],
            "days_open_as_of": summary_counts["days_open_as_of"],
        },
        "evidence_counts": {
            "days_with_docx_department_evidence": summary_counts["days_with_docx_department_evidence"],
            "days_with_day_json_department_evidence": summary_counts["days_with_day_json_department_evidence"],
            "days_with_heuristic_post_proposals": summary_counts["days_with_heuristic_post_proposals"],
            "by_evidence_class": dict(sorted(evidence_class_counts.items())),
        },
        "issue_counts": dict(sorted(computed_issue_counts.items())),
        "gaps": {
            "missing_day_json_dates": missing_day_json_dates,
            "partial_day_folder_dates": partial_day_folder_dates,
            "missing_board_docx_within_archive_span": missing_board_docx_on_or_before_last,
            "missing_board_docx_total_count": len(missing_board_docx_dates),
            "docx_date_mismatch_dates": docx_date_mismatch_dates,
            "docx_header_date_missing_dates": docx_header_date_missing_dates,
        },
        "user_edit_protection": {
            "change_log_events_in_range": sum(change_log["by_day"].values()),
            "change_log_affected_days": len(change_log["by_day"]),
            "department_change_log_events": change_log["department_events"],
        },
    }

    return {
        "schema_version": SCHEMA_VERSION,
        "tool": "audit_historical_departments",
        "read_only": True,
        "scope": {
            "from": start,
            "to": end,
            "as_of": as_of_iso,
            "day_count": len(days),
            "data_dir": _rel_path(data_dir, data_dir.parent),
            "current_department_history_first_effective": first_dept_effective,
            "complete_day_json_last_date_in_store": inventory["complete_day_json_last_date"],
            "partial_day_folders_in_store": inventory["partial_day_folders"],
            "board_docx_last_date_in_store": board_last,
            "docx_extractor": "importer.extract.read_docx_raw + _extract_board (stdlib zipfile/ElementTree)",
            "parity_report_reference": parity_ref,
        },
        "summary": summary,
        "warnings": warnings,
        "current_config_reference": current_config_reference,
        "department_catalog_signals": serialized_dept_signals,
        "issues": issues,
        "days": day_reports,
    }


def format_concise_summary(report: dict[str, Any]) -> str:
    s = report["summary"]
    cov = s["coverage"]
    ev = s["evidence_counts"]
    gaps = s["gaps"]
    scope = report["scope"]
    lines = [
        f"Historical Department Audit ({s['range']['from']}..{s['range']['to']}, {s['range']['total_days']} days, as_of={s['range']['as_of']}, read-only)",
        f"  Day JSON: {cov['day_json_present']} present, {cov['day_json_missing']} missing, "
        f"{cov['day_json_partial_folder']} partial_folder, {cov['day_json_read_error']} read_error",
        f"  Day closure (as_of={s['range']['as_of']}): {cov['days_closed_as_of']} closed "
        f"(auto={cov['days_auto_closed_as_of']}, explicit={cov['days_explicit_closed_as_of']}), "
        f"{cov['days_open_as_of']} open (reopened_on_as_of={cov['days_reopened_on_as_of']})",
        f"  Board DOCX: {cov['board_docx_present']} present, {cov['board_docx_missing']} missing "
        f"({cov['board_docx_missing_within_archive_span']} within archive span <= {scope['board_docx_last_date_in_store']}), "
        f"{cov['board_docx_read_error']} read_error",
        f"  Saved departments on audited days: {cov['days_with_saved_departments']} "
        f"(department_history first effective: {scope['current_department_history_first_effective']})",
        f"  Stored department_deputies: {cov['days_with_department_deputies']} days",
        f"  Evidence days: docx={ev['days_with_docx_department_evidence']}, "
        f"day_json={ev['days_with_day_json_department_evidence']}, "
        f"heuristic_post={ev['days_with_heuristic_post_proposals']} (unconfirmed)",
        f"  Evidence records by class: {json.dumps(ev['by_evidence_class'], ensure_ascii=False, sort_keys=True)}",
        f"  Issue counts: {json.dumps(s['issue_counts'], ensure_ascii=False, sort_keys=True)}",
        f"  Missing day JSON dates: {', '.join(gaps['missing_day_json_dates']) or 'none'}",
        f"  Missing board DOCX (<= {scope['board_docx_last_date_in_store']}): "
        f"{', '.join(gaps['missing_board_docx_within_archive_span']) or 'none'}",
        f"  Board DOCX header date missing: {', '.join(gaps['docx_header_date_missing_dates']) or 'none'}",
        f"  Change-log events in range: {s['user_edit_protection']['change_log_events_in_range']} "
        f"across {s['user_edit_protection']['change_log_affected_days']} days "
        f"(confirmed days={cov['days_confirmed']}, non-imported days={cov['days_without_import_marker']})",
        f"  Parity report ref: {scope['parity_report_reference']['path']} "
        f"({scope['parity_report_reference']['covered_range']})",
    ]
    return "\n".join(lines) + "\n"


def validate_output_path(output_path: Path, data_dir: Path) -> Path:
    """Fail closed when output path targets operational data/ or audited data_dir."""
    resolved = output_path.expanduser().resolve()
    protected_dirs = [
        data_dir.expanduser().resolve(),
        (ROOT / "data").resolve(),
    ]
    protected_files = [
        (ROOT / "data.json").resolve(),
    ]
    for protected in protected_dirs:
        if resolved == protected or resolved.is_relative_to(protected):
            raise ValueError(
                f"Refusing to write audit output inside protected data directory: {resolved}"
            )
    for protected_file in protected_files:
        if resolved == protected_file:
            raise ValueError(
                f"Refusing to overwrite protected operational data file: {resolved}"
            )
    if resolved.exists() and resolved.is_dir():
        raise ValueError(f"Output path is a directory, expected a file path: {resolved}")
    return resolved


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Read-only historical daily department audit for personnel_system. "
            "Outputs deterministic JSON (to --output outside data/ or stdout) plus a concise summary."
        )
    )
    parser.add_argument("--start", default=DEFAULT_START, help=f"Inclusive start date YYYY-MM-DD (default: {DEFAULT_START})")
    parser.add_argument("--end", default=DEFAULT_END, help=f"Inclusive end date YYYY-MM-DD (default: {DEFAULT_END})")
    parser.add_argument(
        "--as-of",
        default=None,
        help="Evaluation date YYYY-MM-DD for day closure semantics (default: today)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=ROOT / "data",
        help="Path to data directory to inspect read-only (default: <repo>/data)",
    )
    parser.add_argument(
        "--output",
        default="-",
        help="Explicit output JSON path outside data/, or '-' for stdout (default: stdout)",
    )
    parser.add_argument(
        "--no-summary",
        action="store_true",
        help="Suppress the concise human-readable summary.",
    )
    args = parser.parse_args(argv)

    data_dir = args.data_dir.expanduser().resolve()
    if not data_dir.is_dir():
        print(f"Error: data directory does not exist: {data_dir}", file=sys.stderr)
        return 2

    target_output: Path | None = None
    if args.output and args.output != "-":
        try:
            target_output = validate_output_path(Path(args.output), data_dir)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2

    try:
        report = audit_historical_departments(
            data_dir=data_dir,
            start=args.start,
            end=args.end,
            as_of=args.as_of,
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    payload = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if target_output is not None:
        target_output.parent.mkdir(parents=True, exist_ok=True)
        target_output.write_text(payload, encoding="utf-8")
        if not args.no_summary:
            sys.stdout.write(format_concise_summary(report))
    else:
        sys.stdout.write(payload)
        if not args.no_summary:
            sys.stderr.write(format_concise_summary(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

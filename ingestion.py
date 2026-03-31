from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from models import build_schedule_input


class IngestionError(Exception):
    pass


def load_schedule_input(teachers_path: str, classes_path: str, rooms_path: str):
    teachers_data = _load_file(teachers_path, "teachers")
    classes_data = _load_file(classes_path, "classes")
    rooms_data = _load_file(rooms_path, "rooms")
    return build_schedule_input(teachers_data, classes_data, rooms_data)


def _load_file(path_str: str, kind: str) -> Dict[str, Any]:
    path = Path(path_str)
    suffix = path.suffix.lower()
    if suffix == ".json":
        return json.loads(path.read_text())
    if suffix == ".xlsx":
        return _load_xlsx(path, kind)
    raise IngestionError("Unsupported file type for %s: %s" % (kind, suffix))


def _load_xlsx(path: Path, kind: str) -> Dict[str, Any]:
    try:
        import openpyxl
    except ModuleNotFoundError as exc:
        raise IngestionError("openpyxl is required to load .xlsx files") from exc
    workbook = openpyxl.load_workbook(path)
    sheet = workbook.active
    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        raise IngestionError("Empty workbook: %s" % path.name)
    headers = [str(cell).strip() if cell is not None else "" for cell in rows[0]]
    data_rows = []
    for index, row in enumerate(rows[1:], start=1):
        if not any(cell is not None for cell in row):
            continue
        mapped = dict(zip(headers, row))
        mapped["__row_index__"] = index
        data_rows.append(mapped)
    if kind == "teachers":
        return {"teachers": [_teacher_from_row(row) for row in data_rows]}
    if kind == "classes":
        return {"classes": [_class_from_row(row) for row in data_rows]}
    if kind == "rooms":
        return {"rooms": [_room_from_row(row) for row in data_rows]}
    raise IngestionError("Unknown workbook kind: %s" % kind)


def _split_csv(value: Any, separator: str = ","):
    if value in (None, ""):
        return []
    return [item.strip() for item in str(value).split(separator) if item and item.strip()]


def _teacher_from_row(row: Dict[str, Any]) -> Dict[str, Any]:
    teacher_id = str(row.get("id", "")).strip() or "T%03d" % row.get("__row_index__", 1)
    if row.get("availability") not in (None, ""):
        availability = {day: [] for day in ["monday", "tuesday", "wednesday", "thursday", "friday"]}
        for token in _split_csv(row.get("availability"), ";"):
            day_token, slot = [part.strip() for part in token.split("-", 1)]
            availability[_normalize_day(day_token)].append(slot)
    else:
        availability = {
            "monday": _split_csv(row.get("mon_slots"), ";"),
            "tuesday": _split_csv(row.get("tue_slots"), ";"),
            "wednesday": _split_csv(row.get("wed_slots"), ";"),
            "thursday": _split_csv(row.get("thu_slots"), ";"),
            "friday": _split_csv(row.get("fri_slots"), ";"),
        }
    return {
        "id": teacher_id,
        "name": str(row.get("name", "")).strip(),
        "subjects": _split_csv(row.get("subjects")),
        "availability": availability,
        "max_weekly_sessions": int(row.get("max_weekly_sessions") or 14),
    }


def _class_from_row(row: Dict[str, Any]) -> Dict[str, Any]:
    subjects = []
    raw_subjects_value = row.get("subjects_per_week")
    if raw_subjects_value in (None, ""):
        raw_subjects_value = row.get("subjects")
    raw_subjects = _split_csv(raw_subjects_value, ";")
    if len(raw_subjects) <= 1:
        raw_subjects = _split_csv(raw_subjects_value, ",")
    for item in raw_subjects:
        subject_id, sessions = [part.strip() for part in item.split(":")]
        subjects.append({"subject_id": subject_id, "sessions_per_week": int(sessions)})
    return {
        "id": str(row.get("id", "")).strip() or "G%d" % row.get("__row_index__", 1),
        "class_name": str(row.get("class_name") or row.get("name") or "").strip(),
        "student_count": int(row.get("student_count") or 18),
        "subjects": subjects,
    }


def _room_from_row(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(row.get("id", "")).strip() or "R%d" % row.get("__row_index__", 1),
        "room_name": str(row.get("room_name") or row.get("name") or "").strip(),
        "capacity": int(row.get("capacity") or 0),
        "type": str(row.get("type") or "classroom").strip(),
    }


def _normalize_day(value: str) -> str:
    mapping = {
        "mon": "monday",
        "monday": "monday",
        "tue": "tuesday",
        "tues": "tuesday",
        "tuesday": "tuesday",
        "wed": "wednesday",
        "wednesday": "wednesday",
        "thu": "thursday",
        "thur": "thursday",
        "thursday": "thursday",
        "fri": "friday",
        "friday": "friday",
    }
    normalized = value.lower()
    if normalized not in mapping:
        raise IngestionError("Invalid day token in availability: %s" % value)
    return mapping[normalized]

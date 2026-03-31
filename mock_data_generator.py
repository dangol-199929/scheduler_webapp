from __future__ import annotations

import json
from pathlib import Path

import openpyxl


DATA = {
    "teachers": [
        {
            "id": "T001",
            "name": "Dr. Sarah Kim",
            "subjects": ["CS101", "SE201", "DB301"],
            "availability": {
                "monday": ["09:00", "10:15", "11:30", "14:00"],
                "tuesday": ["09:00", "10:15", "12:45", "14:00"],
                "wednesday": ["09:00", "10:15", "11:30"],
                "thursday": ["10:15", "11:30", "12:45", "14:00"],
                "friday": ["09:00", "10:15", "11:30"],
            },
            "max_weekly_sessions": 12,
        },
        {
            "id": "T002",
            "name": "Prof. Daniel Lee",
            "subjects": ["MTH101", "STA201", "DS302"],
            "availability": {
                "monday": ["09:00", "10:15", "12:45"],
                "tuesday": ["09:00", "10:15", "11:30", "14:00"],
                "wednesday": ["10:15", "11:30", "12:45"],
                "thursday": ["09:00", "10:15", "14:00"],
                "friday": ["09:00", "10:15", "12:45"],
            },
            "max_weekly_sessions": 11,
        },
        {
            "id": "T003",
            "name": "Dr. Amina Yusuf",
            "subjects": ["NET201", "SEC302", "CLD401"],
            "availability": {
                "monday": ["11:30", "12:45", "14:00"],
                "tuesday": ["09:00", "10:15", "11:30"],
                "wednesday": ["09:00", "10:15", "14:00"],
                "thursday": ["09:00", "11:30", "12:45"],
                "friday": ["10:15", "11:30", "12:45"],
            },
            "max_weekly_sessions": 11,
        },
        {
            "id": "T004",
            "name": "Ms. Priya Nair",
            "subjects": ["ENG101", "COM201", "PRJ301"],
            "availability": {
                "monday": ["09:00", "10:15", "11:30"],
                "tuesday": ["10:15", "11:30", "12:45"],
                "wednesday": ["09:00", "10:15", "11:30", "12:45"],
                "thursday": ["09:00", "10:15", "11:30"],
                "friday": ["09:00", "10:15"],
            },
            "max_weekly_sessions": 10,
        },
        {
            "id": "T005",
            "name": "Mr. James Chen",
            "subjects": ["DB301", "OS401", "CS101"],
            "availability": {
                "monday": ["12:45", "14:00", "15:15"],
                "tuesday": ["09:00", "12:45", "14:00"],
                "wednesday": ["11:30", "12:45", "14:00"],
                "thursday": ["09:00", "10:15", "15:15"],
                "friday": ["09:00", "11:30", "12:45"],
            },
            "max_weekly_sessions": 12,
        },
        {
            "id": "T006",
            "name": "Dr. Elena Petrova",
            "subjects": ["AI401", "DS302", "MTH101"],
            "availability": {
                "monday": ["09:00", "10:15", "14:00"],
                "tuesday": ["11:30", "12:45", "14:00"],
                "wednesday": ["09:00", "10:15", "11:30"],
                "thursday": ["09:00", "10:15", "12:45"],
                "friday": ["09:00", "10:15", "11:30"],
            },
            "max_weekly_sessions": 10,
        },
        {
            "id": "T007",
            "name": "Mr. Omar Hassan",
            "subjects": ["NET201", "OS401", "SEC302"],
            "availability": {
                "monday": ["09:00", "11:30", "12:45"],
                "tuesday": ["09:00", "10:15", "14:00"],
                "wednesday": ["10:15", "11:30", "12:45"],
                "thursday": ["11:30", "12:45", "14:00"],
                "friday": ["09:00", "10:15", "11:30"],
            },
            "max_weekly_sessions": 11,
        },
        {
            "id": "T008",
            "name": "Ms. Laura Gomez",
            "subjects": ["ENG101", "COM201", "STA201"],
            "availability": {
                "monday": ["09:00", "10:15"],
                "tuesday": ["09:00", "10:15", "11:30"],
                "wednesday": ["09:00", "10:15", "12:45"],
                "thursday": ["09:00", "10:15", "11:30"],
                "friday": ["09:00", "10:15", "11:30", "12:45"],
            },
            "max_weekly_sessions": 10,
        },
    ],
    "class_groups": [
        {
            "id": "G1",
            "class_name": "Semester 1 - Group A",
            "student_count": 18,
            "subjects": [
                {"subject_id": "CS101", "sessions_per_week": 2},
                {"subject_id": "MTH101", "sessions_per_week": 2},
                {"subject_id": "ENG101", "sessions_per_week": 1},
                {"subject_id": "NET201", "sessions_per_week": 1},
                {"subject_id": "DB301", "sessions_per_week": 1},
            ],
        },
        {
            "id": "G2",
            "class_name": "Semester 1 - Group B",
            "student_count": 20,
            "subjects": [
                {"subject_id": "CS101", "sessions_per_week": 2},
                {"subject_id": "MTH101", "sessions_per_week": 1},
                {"subject_id": "ENG101", "sessions_per_week": 1},
                {"subject_id": "COM201", "sessions_per_week": 1},
                {"subject_id": "NET201", "sessions_per_week": 2},
            ],
        },
        {
            "id": "G3",
            "class_name": "Semester 2 - Group A",
            "student_count": 17,
            "subjects": [
                {"subject_id": "SE201", "sessions_per_week": 2},
                {"subject_id": "STA201", "sessions_per_week": 2},
                {"subject_id": "COM201", "sessions_per_week": 1},
                {"subject_id": "DB301", "sessions_per_week": 1},
                {"subject_id": "SEC302", "sessions_per_week": 1},
            ],
        },
        {
            "id": "G4",
            "class_name": "Semester 2 - Group B",
            "student_count": 16,
            "subjects": [
                {"subject_id": "SE201", "sessions_per_week": 2},
                {"subject_id": "STA201", "sessions_per_week": 1},
                {"subject_id": "PRJ301", "sessions_per_week": 2},
                {"subject_id": "DB301", "sessions_per_week": 1},
                {"subject_id": "DS302", "sessions_per_week": 1},
            ],
        },
        {
            "id": "G5",
            "class_name": "Semester 3 - Group A",
            "student_count": 19,
            "subjects": [
                {"subject_id": "DS302", "sessions_per_week": 2},
                {"subject_id": "SEC302", "sessions_per_week": 2},
                {"subject_id": "PRJ301", "sessions_per_week": 1},
                {"subject_id": "OS401", "sessions_per_week": 1},
                {"subject_id": "CLD401", "sessions_per_week": 1},
            ],
        },
        {
            "id": "G6",
            "class_name": "Semester 4 - Group A",
            "student_count": 15,
            "subjects": [
                {"subject_id": "AI401", "sessions_per_week": 2},
                {"subject_id": "OS401", "sessions_per_week": 2},
                {"subject_id": "CLD401", "sessions_per_week": 1},
                {"subject_id": "SEC302", "sessions_per_week": 1},
                {"subject_id": "PRJ301", "sessions_per_week": 1},
            ],
        },
    ],
    "rooms": [
        {"id": "R1", "room_name": "Room A", "capacity": 20, "type": "classroom"},
        {"id": "R2", "room_name": "Room B", "capacity": 20, "type": "classroom"},
        {"id": "R3", "room_name": "Room C", "capacity": 20, "type": "classroom"},
        {"id": "R4", "room_name": "Room D", "capacity": 20, "type": "classroom"},
    ],
}


def write_json(base: Path) -> None:
    (base / "teachers.json").write_text(json.dumps({"teachers": DATA["teachers"]}, indent=2))
    (base / "classes.json").write_text(json.dumps({"class_groups": DATA["class_groups"]}, indent=2))
    (base / "rooms.json").write_text(json.dumps({"rooms": DATA["rooms"]}, indent=2))


def write_excel(base: Path) -> None:
    teacher_book = openpyxl.Workbook()
    teacher_sheet = teacher_book.active
    teacher_sheet.title = "teachers"
    teacher_sheet.append(["name", "subjects", "availability"])
    for teacher in DATA["teachers"]:
        availability_tokens = []
        for day, slots in teacher["availability"].items():
            prefix = day[:3].title()
            for slot in slots:
                availability_tokens.append("%s-%s" % (prefix, slot))
        teacher_sheet.append([
            teacher["name"],
            ",".join(teacher["subjects"]),
            ";".join(availability_tokens),
        ])
    teacher_book.save(base / "teachers.xlsx")

    classes_book = openpyxl.Workbook()
    classes_sheet = classes_book.active
    classes_sheet.title = "classes"
    classes_sheet.append(["class_name", "subjects_per_week"])
    for group in DATA["class_groups"]:
        classes_sheet.append([
            group["class_name"],
            ",".join("%s:%s" % (subject["subject_id"], subject["sessions_per_week"]) for subject in group["subjects"]),
        ])
    classes_book.save(base / "classes.xlsx")

    rooms_book = openpyxl.Workbook()
    rooms_sheet = rooms_book.active
    rooms_sheet.title = "rooms"
    rooms_sheet.append(["room_name", "capacity"])
    for room in DATA["rooms"]:
        rooms_sheet.append([room["room_name"], room["capacity"]])
    rooms_book.save(base / "rooms.xlsx")


def main() -> None:
    base = Path(__file__).resolve().parent / "sample_data"
    base.mkdir(parents=True, exist_ok=True)
    write_json(base)
    write_excel(base)
    print("Mock sample data written to %s" % base)


if __name__ == "__main__":
    main()

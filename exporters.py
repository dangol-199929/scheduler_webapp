from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from models import ScheduleState


class ExcelExporter:
    DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    SLOTS = ["09:00", "10:15", "11:30", "12:45", "14:00", "15:15", "16:30", "17:45"]

    def export(self, state: ScheduleState, path: str) -> str:
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill

        conflict_fill = PatternFill("solid", fgColor="FFCCCC")
        locked_fill = PatternFill("solid", fgColor="CCFFCC")
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "Schedule"
        for col, day in enumerate(self.DAYS, start=2):
            sheet.cell(1, col, day).font = Font(bold=True)
        for row, slot in enumerate(self.SLOTS, start=2):
            sheet.cell(row, 1, slot).font = Font(bold=True)
        for entry in state.slots:
            row = self.SLOTS.index(entry.time_start) + 2
            col = self.DAYS.index(entry.day.capitalize()) + 2
            cell = sheet.cell(row, col, "\n".join([entry.subject_id, entry.teacher_id, entry.room_id]))
            cell.alignment = Alignment(wrap_text=True, vertical="center")
            if entry.status == "conflict":
                cell.fill = conflict_fill
            elif entry.locked:
                cell.fill = locked_fill
        output_path = Path(path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        workbook.save(output_path)
        return str(output_path)


class ICalExporter:
    BASE_DATE = datetime(2025, 9, 1)
    DAY_OFFSETS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4}

    def export(self, state: ScheduleState, path: str) -> str:
        from icalendar import Calendar, Event

        calendar = Calendar()
        calendar.add("prodid", "-//Academic Scheduler//EN")
        for slot in state.slots:
            for week in range(16):
                event = Event()
                day_offset = self.DAY_OFFSETS[slot.day] + week * 7
                start = self.BASE_DATE + timedelta(
                    days=day_offset,
                    hours=int(slot.time_start[:2]),
                    minutes=int(slot.time_start[3:]),
                )
                event.add("summary", "%s - %s" % (slot.subject_id, slot.teacher_id))
                event.add("dtstart", start)
                event.add("dtend", start + timedelta(hours=1))
                event.add("location", slot.room_id)
                calendar.add_component(event)
        output_path = Path(path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(calendar.to_ical())
        return str(output_path)

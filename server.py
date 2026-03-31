from __future__ import annotations

import json
import os
import re
import tempfile
import time
from copy import deepcopy
from difflib import get_close_matches
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from exporters import ExcelExporter, ICalExporter
from ingestion import load_schedule_input
from models import AppSnapshot, ChatRequest, ConflictReport, ScheduleInput, ScheduleMetadata, ScheduleSlot, ScheduleState, SlotMutation
from solver import DAYS, END_TIMES, TIME_SLOTS, SchedulerSolver
from state_manager import StateManager


class SchedulerService:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.sample_dir = base_dir / 'sample_data'
        self.upload_dir = base_dir / 'uploads'
        self.export_dir = base_dir / 'exports'
        self.state_manager = StateManager(str(base_dir / 'schedule.db'))
        self.solver = SchedulerSolver()
        self.excel = ExcelExporter()
        self.ical = ICalExporter()
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.export_dir.mkdir(parents=True, exist_ok=True)
        self.openai_api_key = os.getenv("OPENAI_API_KEY", "").strip()
        self.openai_model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"

    def bootstrap(self) -> AppSnapshot:
        dataset = self.state_manager.get_dataset()
        state = self.state_manager.get_current()
        if dataset is None:
            dataset = self._load_sample_dataset()
            self.state_manager.save_dataset(dataset)
            state = None
        if state is None or not state.metadata.objective_breakdown:
            state = self._solve_and_store(dataset, 'Loaded sample data')
        return AppSnapshot(state=self._validated_state(dataset, state), catalog=self._catalog(dataset), semester=self._semester_summary(self._validated_state(dataset, state), dataset))

    def generate_from_sample(self) -> AppSnapshot:
        dataset = self._load_sample_dataset()
        self.state_manager.save_dataset(dataset)
        state = self._solve_and_store(dataset, 'Generated from sample data')
        return AppSnapshot(state=state, catalog=self._catalog(dataset), semester=self._semester_summary(state, dataset))

    async def generate_from_uploads(self, teachers: UploadFile, classes: UploadFile, rooms: UploadFile) -> AppSnapshot:
        paths = []
        try:
            for upload in (teachers, classes, rooms):
                suffix = Path(upload.filename or '').suffix or '.json'
                handle = tempfile.NamedTemporaryFile(delete=False, suffix=suffix, dir=self.upload_dir)
                handle.write(await upload.read())
                handle.close()
                paths.append(handle.name)
            dataset = load_schedule_input(paths[0], paths[1], paths[2])
            self.state_manager.save_dataset(dataset)
            state = self._solve_and_store(dataset, 'Generated from uploaded files')
            return AppSnapshot(state=state, catalog=self._catalog(dataset), semester=self._semester_summary(state, dataset))
        finally:
            for path in paths:
                try:
                    Path(path).unlink(missing_ok=True)
                except Exception:
                    pass

    def undo(self) -> AppSnapshot:
        dataset = self._require_dataset()
        state = self._validated_state(dataset, self.state_manager.undo(), last_action='Reverted last change')
        self.state_manager.save(state, 'undo_preview')
        return AppSnapshot(state=state, catalog=self._catalog(dataset), semester=self._semester_summary(state, dataset))

    def regenerate(self) -> AppSnapshot:
        dataset = self._require_dataset()
        state = self._solve_and_store(dataset, 'Regenerated schedule from current dataset')
        return AppSnapshot(state=state, catalog=self._catalog(dataset), semester=self._semester_summary(state, dataset))

    def create_slot(self, mutation: SlotMutation) -> AppSnapshot:
        dataset = self._require_dataset()
        state = self._require_state()
        slot = ScheduleSlot(
            id=self._next_slot_id(state),
            day=mutation.day,
            time_start=mutation.time_start,
            time_end=END_TIMES[mutation.time_start],
            class_id=mutation.class_id,
            subject_id=mutation.subject_id,
            teacher_id=mutation.teacher_id,
            room_id=mutation.room_id,
            locked=mutation.locked,
            color_tag=mutation.color_tag,
            notes=mutation.notes,
            series_id='%s_%s' % (mutation.class_id, mutation.subject_id),
        )
        state.slots.append(slot)
        if slot.locked:
            self.state_manager.lock_slot(slot.id)
        return self._save_validated(dataset, state, 'Created %s for %s' % (slot.subject_id, slot.class_id))

    def update_slot(self, slot_id: str, mutation: SlotMutation) -> AppSnapshot:
        dataset = self._require_dataset()
        state = self._require_state()
        slot = self._find_slot(state, slot_id)
        slot.class_id = mutation.class_id
        slot.subject_id = mutation.subject_id
        slot.teacher_id = mutation.teacher_id
        slot.room_id = mutation.room_id
        slot.day = mutation.day
        slot.time_start = mutation.time_start
        slot.time_end = END_TIMES[mutation.time_start]
        slot.locked = mutation.locked
        slot.color_tag = mutation.color_tag
        slot.notes = mutation.notes
        slot.series_id = '%s_%s' % (mutation.class_id, mutation.subject_id)
        self._sync_lock(slot)
        return self._save_validated(dataset, state, 'Updated %s' % slot.id)

    def move_slot(self, slot_id: str, day: str, time_start: str) -> AppSnapshot:
        dataset = self._require_dataset()
        state = self._require_state()
        slot = self._find_slot(state, slot_id)
        slot.day = day
        slot.time_start = time_start
        slot.time_end = END_TIMES[time_start]
        return self._save_validated(dataset, state, 'Moved %s to %s %s' % (slot.id, day.capitalize(), time_start))

    def delete_slot(self, slot_id: str) -> AppSnapshot:
        dataset = self._require_dataset()
        state = self._require_state()
        slot = self._find_slot(state, slot_id)
        state.slots = [item for item in state.slots if item.id != slot_id]
        self.state_manager.unlock_slot(slot_id)
        return self._save_validated(dataset, state, 'Deleted %s' % slot.subject_id)

    def toggle_lock(self, slot_id: str) -> AppSnapshot:
        dataset = self._require_dataset()
        state = self._require_state()
        slot = self._find_slot(state, slot_id)
        slot.locked = not slot.locked
        self._sync_lock(slot)
        action = 'Locked %s' % slot.id if slot.locked else 'Unlocked %s' % slot.id
        return self._save_validated(dataset, state, action)

    def chat(self, request: ChatRequest) -> Dict[str, object]:
        dataset = self._require_dataset()
        state = self._require_state()
        message = request.message.strip()
        reply = self._apply_chat_command(dataset, state, message)
        snapshot = self._save_validated(dataset, state, reply)
        return {'reply': reply, 'snapshot': snapshot.model_dump()}

    def export_excel(self) -> Path:
        state = self._require_state()
        path = Path(self.excel.export(state, str(self.export_dir / 'schedule.xlsx')))
        return path

    def export_ical(self) -> Path:
        state = self._require_state()
        path = Path(self.ical.export(state, str(self.export_dir / 'schedule.ics')))
        return path

    def _solve_and_store(self, dataset: ScheduleInput, action: str) -> ScheduleState:
        current = self.state_manager.get_current()
        locked_ids = set(self.state_manager.get_locked_slots())
        locked_slots = []
        if current is not None:
            for slot in current.slots:
                if slot.id in locked_ids:
                    slot.locked = True
                    locked_slots.append(slot)
        state = self.solver.solve(dataset, locked_slots=locked_slots)
        state = self._validated_state(dataset, state, last_action=action)
        version = self.state_manager.save(state, 'solver')
        state.version = version
        self.state_manager.replace_locked_slots(state.locked_slots)
        return state

    def _save_validated(self, dataset: ScheduleInput, state: ScheduleState, action: str) -> AppSnapshot:
        validated = self._validated_state(dataset, state, last_action=action)
        version = self.state_manager.save(validated, 'ui_edit')
        validated.version = version
        self.state_manager.replace_locked_slots(validated.locked_slots)
        return AppSnapshot(state=validated, catalog=self._catalog(dataset), semester=self._semester_summary(validated, dataset))

    def _validated_state(self, dataset: ScheduleInput, state: ScheduleState, last_action: Optional[str] = None) -> ScheduleState:
        state = deepcopy(state)
        teachers = {teacher.id: teacher for teacher in dataset.teachers}
        rooms = {room.id: room for room in dataset.rooms}
        classes = {group.id: group for group in dataset.classes}
        conflicts: List[ConflictReport] = []
        teacher_seen = {}
        room_seen = {}
        class_seen = {}
        teacher_load = {}
        class_day_count = {}
        requirements = {(group.id, req.subject_id): req.sessions_per_week for group in dataset.classes for req in group.subjects}
        actuals = {}

        for slot in state.slots:
            slot.status = 'valid'
            slot.conflict_reason = None
            teacher_load[slot.teacher_id] = teacher_load.get(slot.teacher_id, 0) + 1
            class_day_count[(slot.class_id, slot.day)] = class_day_count.get((slot.class_id, slot.day), 0) + 1
            actuals[(slot.class_id, slot.subject_id)] = actuals.get((slot.class_id, slot.subject_id), 0) + 1

        for slot in state.slots:
            group = classes.get(slot.class_id)
            teacher = teachers.get(slot.teacher_id)
            room = rooms.get(slot.room_id)
            if group is None:
                conflicts.append(self._flag(slot, 'unknown_class', 'Unknown class %s' % slot.class_id, None))
                continue
            if teacher is None:
                conflicts.append(self._flag(slot, 'unknown_teacher', 'Unknown teacher %s' % slot.teacher_id, None))
                continue
            if room is None:
                conflicts.append(self._flag(slot, 'unknown_room', 'Unknown room %s' % slot.room_id, None))
                continue
            if slot.subject_id not in [req.subject_id for req in group.subjects]:
                conflicts.append(self._flag(slot, 'subject_not_in_class_plan', '%s is not required for %s' % (slot.subject_id, group.name), None))
            if slot.subject_id not in teacher.subjects:
                suggestion = self._suggest_teacher(dataset, slot.subject_id, slot.day, slot.time_start)
                conflicts.append(self._flag(slot, 'teacher_ineligible', '%s cannot teach %s' % (teacher.name, slot.subject_id), suggestion))
            if slot.time_start not in getattr(teacher.availability, slot.day):
                suggestion = self._suggest_alternative(dataset, state, slot)
                conflicts.append(self._flag(slot, 'teacher_unavailable', '%s is unavailable on %s at %s' % (teacher.name, slot.day.capitalize(), slot.time_start), suggestion))
            if room.capacity < group.student_count:
                conflicts.append(self._flag(slot, 'room_too_small', '%s is too small for %s' % (room.name, group.name), self._suggest_room(dataset, slot.class_id, slot.day, slot.time_start)))

            teacher_key = (slot.teacher_id, slot.day, slot.time_start)
            room_key = (slot.room_id, slot.day, slot.time_start)
            class_key = (slot.class_id, slot.day, slot.time_start)
            for registry, key, kind, message in (
                (teacher_seen, teacher_key, 'teacher_double_booked', '%s is already teaching another session' % teacher.name),
                (room_seen, room_key, 'room_double_booked', '%s is already occupied' % room.name),
                (class_seen, class_key, 'class_overlap', '%s already has a session at this time' % group.name),
            ):
                if key in registry:
                    conflicts.append(self._flag(slot, kind, message, self._suggest_alternative(dataset, state, slot), [registry[key], slot.id]))
                    other = next((item for item in state.slots if item.id == registry[key]), None)
                    if other is not None:
                        other.status = 'conflict'
                        other.conflict_reason = kind
                else:
                    registry[key] = slot.id

        for teacher_id, count in teacher_load.items():
            teacher = teachers.get(teacher_id)
            if teacher and count > teacher.max_weekly_sessions:
                for slot in state.slots:
                    if slot.teacher_id == teacher_id:
                        conflicts.append(self._flag(slot, 'teacher_overload', '%s exceeds weekly limit (%s/%s)' % (teacher.name, count, teacher.max_weekly_sessions), self._suggest_teacher(dataset, slot.subject_id, slot.day, slot.time_start)))
                        break

        for (class_id, day), count in class_day_count.items():
            if count > 2:
                slot = next((item for item in state.slots if item.class_id == class_id and item.day == day), None)
                if slot is not None:
                    conflicts.append(self._flag(slot, 'class_day_overload', '%s has %s sessions on %s' % (classes[class_id].name, count, day.capitalize()), self._suggest_alternative(dataset, state, slot)))

        for key, required in requirements.items():
            actual = actuals.get(key, 0)
            if actual < required:
                class_id, subject_id = key
                conflicts.append(ConflictReport(type='missing_session', slot_ids=[], message='%s is missing %s %s session(s)' % (classes[class_id].name, required - actual, subject_id), suggestion='Create an additional session or regenerate the timetable.'))
            elif actual > required:
                class_id, subject_id = key
                conflicts.append(ConflictReport(type='excess_session', slot_ids=[], message='%s has %s extra %s session(s)' % (classes[class_id].name, actual - required, subject_id), suggestion='Delete or move the extra session.'))

        state.conflicts = self._unique_conflicts(conflicts)
        state.locked_slots = sorted([slot.id for slot in state.slots if slot.locked])
        state.metadata = ScheduleMetadata(
            solver_status='FEASIBLE' if not state.conflicts else 'PARTIAL',
            solve_time_ms=state.metadata.solve_time_ms,
            solver_mode=state.metadata.solver_mode,
            last_action=last_action if last_action is not None else state.metadata.last_action,
            optimization_mode=state.metadata.optimization_mode,
            objective_breakdown=state.metadata.objective_breakdown,
        )
        return state

    def _unique_conflicts(self, conflicts: List[ConflictReport]) -> List[ConflictReport]:
        seen = set()
        result = []
        for conflict in conflicts:
            key = (conflict.type, tuple(sorted(conflict.slot_ids)), conflict.message)
            if key in seen:
                continue
            seen.add(key)
            result.append(conflict)
        return result

    def _flag(self, slot: ScheduleSlot, kind: str, message: str, suggestion: Optional[str], slot_ids: Optional[List[str]] = None) -> ConflictReport:
        slot.status = 'conflict'
        slot.conflict_reason = kind
        return ConflictReport(type=kind, slot_ids=slot_ids or [slot.id], message=message, suggestion=suggestion)

    def _suggest_alternative(self, dataset: ScheduleInput, state: ScheduleState, slot: ScheduleSlot) -> str:
        teachers = {teacher.id: teacher for teacher in dataset.teachers}
        rooms = {room.id: room for room in dataset.rooms}
        classes = {group.id: group for group in dataset.classes}
        teacher = teachers.get(slot.teacher_id)
        group = classes.get(slot.class_id)
        if teacher is None or group is None:
            return 'Review the slot details and try another day or teacher.'
        teacher_busy = {(item.teacher_id, item.day, item.time_start) for item in state.slots if item.id != slot.id}
        room_busy = {(item.room_id, item.day, item.time_start) for item in state.slots if item.id != slot.id}
        class_busy = {(item.class_id, item.day, item.time_start) for item in state.slots if item.id != slot.id}
        for day in DAYS:
            for time_start in getattr(teacher.availability, day):
                if (slot.teacher_id, day, time_start) in teacher_busy:
                    continue
                if (slot.class_id, day, time_start) in class_busy:
                    continue
                for room in dataset.rooms:
                    if room.capacity < group.student_count:
                        continue
                    if (room.id, day, time_start) in room_busy:
                        continue
                    return 'Try %s %s in %s.' % (day.capitalize(), time_start, room.name)
        return 'No free slot found for the current teacher. Try a different teacher or unlock conflicting sessions.'

    def _suggest_teacher(self, dataset: ScheduleInput, subject_id: str, day: str, time_start: str) -> str:
        for teacher in dataset.teachers:
            if subject_id in teacher.subjects and time_start in getattr(teacher.availability, day):
                return 'Try %s on %s at %s.' % (teacher.name, day.capitalize(), time_start)
        return 'No alternate teacher is available for this subject at that time.'

    def _suggest_room(self, dataset: ScheduleInput, class_id: str, day: str, time_start: str) -> str:
        group = next((item for item in dataset.classes if item.id == class_id), None)
        if group is None:
            return 'Review room capacity.'
        state = self._require_state()
        room_busy = {(item.room_id, item.day, item.time_start) for item in state.slots}
        for room in dataset.rooms:
            if room.capacity >= group.student_count and (room.id, day, time_start) not in room_busy:
                return 'Move to %s.' % room.name
        return 'No room with enough capacity is free then.'

    def _apply_chat_command(self, dataset: ScheduleInput, state: ScheduleState, message: str) -> str:
        local_result = self._apply_local_chat_command(dataset, state, message)
        if local_result is not None:
            return local_result
        ai_result = self._apply_ai_chat_command(dataset, state, message)
        if ai_result is not None:
            return ai_result
        raise HTTPException(
            status_code=400,
            detail="Command not understood. Try 'help' or configure OPENAI_API_KEY for broader AI parsing.",
        )

    def _apply_local_chat_command(self, dataset: ScheduleInput, state: ScheduleState, message: str) -> Optional[str]:
        lower = message.lower().strip().strip('"').strip("'")
        normalized = re.sub(r"\s+", " ", lower)

        if normalized in {"help", "hrlp", "hlp", "commands", "what can you do?", "what can you do"}:
            return (
                "Try commands like: move all of Sarah's classes to Thursday, "
                "move all of Dr. Sarah Kim's Friday classes to Thursday, "
                "lock SLOT_001, unlock SLOT_001, or delete CS101 on Tuesday 10:15."
            )

        slot_action = re.search(r"\b(lock|unlock)\s+(slot_[0-9]+)\b", normalized)
        if slot_action:
            action, slot_id = slot_action.groups()
            slot = self._find_slot(state, slot_id.upper())
            slot.locked = action == "lock"
            self._sync_lock(slot)
            return "%s %s." % ("Locked" if slot.locked else "Unlocked", slot.id)

        delete_match = re.search(
            r"\bdelete\s+([a-z0-9_]+)\s+on\s+(monday|tuesday|wednesday|thursday|friday)\s+([0-9]{2}:[0-9]{2})\b",
            normalized,
        )
        if delete_match:
            subject_id, day, time_start = delete_match.groups()
            slot = next(
                (
                    item
                    for item in state.slots
                    if item.subject_id.lower() == subject_id.lower()
                    and item.day == day
                    and item.time_start == time_start
                ),
                None,
            )
            if slot is None:
                raise HTTPException(status_code=400, detail="Session not found.")
            state.slots = [item for item in state.slots if item.id != slot.id]
            self.state_manager.unlock_slot(slot.id)
            return "Deleted %s on %s %s." % (slot.subject_id, day.capitalize(), time_start)

        move_specific_match = re.search(
            r"\bmove\s+([a-z0-9_]+)\s+on\s+(monday|tuesday|wednesday|thursday|friday)\s+([0-9]{2}:[0-9]{2})\s+to\s+(monday|tuesday|wednesday|thursday|friday)\s+([0-9]{2}:[0-9]{2})\b",
            normalized,
        )
        if move_specific_match:
            subject_id, from_day, from_time, to_day, to_time = move_specific_match.groups()
            slot = next(
                (
                    item
                    for item in state.slots
                    if item.subject_id.lower() == subject_id.lower()
                    and item.day == from_day
                    and item.time_start == from_time
                ),
                None,
            )
            if slot is None:
                raise HTTPException(status_code=400, detail="Session not found.")
            if slot.locked:
                raise HTTPException(status_code=400, detail="That session is locked. Unlock it before moving.")
            slot.day = to_day
            slot.time_start = to_time
            slot.time_end = END_TIMES[to_time]
            return "Moved %s to %s %s." % (slot.subject_id, to_day.capitalize(), to_time)

        teacher_move = self._parse_teacher_move(dataset, normalized)
        if teacher_move is not None:
            teacher, from_day, to_day = teacher_move
            moved = 0
            for slot in state.slots:
                if slot.teacher_id != teacher.id:
                    continue
                if from_day is not None and slot.day != from_day:
                    continue
                if slot.locked:
                    continue
                if from_day == to_day:
                    continue
                slot.day = to_day
                moved += 1
            if moved == 0:
                source_label = from_day.capitalize() if from_day else "the selected day range"
                return "Moved 0 session(s) for %s from %s to %s. There may be no matching unlocked sessions." % (
                    teacher.name,
                    source_label,
                    to_day.capitalize(),
                )
            if from_day is None:
                return "Moved %s session(s) for %s to %s. Review conflicts in the sidebar." % (
                    moved,
                    teacher.name,
                    to_day.capitalize(),
                )
            return "Moved %s session(s) for %s from %s to %s. Review conflicts in the sidebar." % (
                moved,
                teacher.name,
                from_day.capitalize(),
                to_day.capitalize(),
            )

        return None

    def _apply_ai_chat_command(self, dataset: ScheduleInput, state: ScheduleState, message: str) -> Optional[str]:
        if not self.openai_api_key:
            return None
        try:
            from openai import OpenAI

            client = OpenAI(api_key=self.openai_api_key)
            payload = {
                "teachers": [{"id": teacher.id, "name": teacher.name} for teacher in dataset.teachers],
                "days": DAYS,
                "sample_commands": [
                    "move all of Sarah's classes to Thursday",
                    "move all of Dr. Sarah Kim's Friday classes to Thursday",
                    "lock SLOT_001",
                    "unlock SLOT_001",
                    "delete CS101 on Tuesday 10:15",
                ],
            }
            response = client.chat.completions.create(
                model=self.openai_model,
                temperature=0,
                response_format={"type": "json_object"},
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You convert scheduling chat into JSON actions. "
                            "Return only JSON with one shape: "
                            "{\"action\":\"move_teacher_day|lock|unlock|delete|help|unknown\","
                            "\"teacher_name\":null,\"from_day\":null,\"to_day\":null,"
                            "\"slot_id\":null,\"subject_id\":null,\"day\":null,\"time_start\":null}."
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps({"message": message, "context": payload}),
                    },
                ],
            )
            raw = response.choices[0].message.content or "{}"
            parsed = json.loads(raw)
        except Exception:
            return None

        action = (parsed.get("action") or "").strip()
        if action == "help":
            return self._apply_local_chat_command(dataset, state, "help")
        if action == "lock" and parsed.get("slot_id"):
            return self._apply_local_chat_command(dataset, state, "lock %s" % parsed["slot_id"])
        if action == "unlock" and parsed.get("slot_id"):
            return self._apply_local_chat_command(dataset, state, "unlock %s" % parsed["slot_id"])
        if action == "delete" and parsed.get("subject_id") and parsed.get("day") and parsed.get("time_start"):
            return self._apply_local_chat_command(
                dataset,
                state,
                "delete %s on %s %s" % (parsed["subject_id"], parsed["day"], parsed["time_start"]),
            )
        if action == "move_teacher_day" and parsed.get("teacher_name") and parsed.get("to_day"):
            teacher = self._resolve_teacher(dataset, str(parsed["teacher_name"]))
            if teacher is None:
                return None
            from_day = parsed.get("from_day")
            synthetic = "move all of %s's %s classes to %s" % (
                teacher.name,
                from_day if from_day else "all",
                parsed["to_day"],
            )
            if from_day in DAYS:
                synthetic = "move all of %s's %s classes to %s" % (teacher.name, from_day, parsed["to_day"])
            return self._apply_local_chat_command(dataset, state, synthetic)
        return None

    def _parse_teacher_move(self, dataset: ScheduleInput, normalized: str):
        day_matches = re.findall(r"\b(monday|tuesday|wednesday|thursday|friday)\b", normalized)
        if not day_matches:
            return None
        to_day = day_matches[-1]
        from_day = day_matches[0] if len(day_matches) > 1 else None
        if from_day == to_day:
            from_day = None

        move_words = {"move", "all", "the", "classes", "class", "of", "to", "from", "possible", "please"}
        scrubbed = normalized.replace("'s", " ").replace('"', " ").replace("'", " ")
        for day in DAYS:
            scrubbed = scrubbed.replace(day, " ")
        tokens = [token for token in re.split(r"[^a-z0-9]+", scrubbed) if token and token not in move_words]
        teacher_hint = " ".join(tokens).strip()
        if not teacher_hint:
            return None
        teacher = self._resolve_teacher(dataset, teacher_hint)
        if teacher is None:
            return None
        return teacher, from_day, to_day

    def _resolve_teacher(self, dataset: ScheduleInput, teacher_hint: str):
        hint = teacher_hint.lower().strip()
        if not hint:
            return None
        teacher_names = {}
        alias_lookup = {}
        for teacher in dataset.teachers:
            teacher_names[teacher.name.lower()] = teacher
            parts = [part for part in re.split(r"[^a-z0-9]+", teacher.name.lower()) if part]
            aliases = {
                teacher.name.lower(),
                " ".join(parts),
                parts[-1] if parts else teacher.name.lower(),
            }
            if len(parts) >= 2:
                aliases.add(parts[-2] + " " + parts[-1])
            for alias in aliases:
                alias_lookup[alias] = teacher
        if hint in alias_lookup:
            return alias_lookup[hint]
        partial_matches = [teacher for alias, teacher in alias_lookup.items() if hint in alias or alias in hint]
        if partial_matches:
            return partial_matches[0]
        candidates = list(alias_lookup.keys())
        close = get_close_matches(hint, candidates, n=1, cutoff=0.55)
        if close:
            return alias_lookup[close[0]]
        return None

    def _sync_lock(self, slot: ScheduleSlot) -> None:
        if slot.locked:
            self.state_manager.lock_slot(slot.id)
        else:
            self.state_manager.unlock_slot(slot.id)

    def _find_slot(self, state: ScheduleState, slot_id: str) -> ScheduleSlot:
        for slot in state.slots:
            if slot.id == slot_id:
                return slot
        raise HTTPException(status_code=404, detail='Slot not found.')

    def _next_slot_id(self, state: ScheduleState) -> str:
        numbers = []
        for slot in state.slots:
            if slot.id.startswith('SLOT_'):
                try:
                    numbers.append(int(slot.id.split('_')[1]))
                except Exception:
                    pass
        return 'SLOT_%03d' % ((max(numbers) if numbers else 0) + 1)

    def _load_sample_dataset(self) -> ScheduleInput:
        return load_schedule_input(
            str(self.sample_dir / 'teachers.json'),
            str(self.sample_dir / 'classes.json'),
            str(self.sample_dir / 'rooms.json'),
        )

    def _require_dataset(self) -> ScheduleInput:
        dataset = self.state_manager.get_dataset()
        if dataset is None:
            dataset = self._load_sample_dataset()
            self.state_manager.save_dataset(dataset)
        return dataset

    def _require_state(self) -> ScheduleState:
        state = self.state_manager.get_current()
        if state is None:
            dataset = self._require_dataset()
            state = self._solve_and_store(dataset, 'Generated schedule')
        return state

    def _catalog(self, dataset: ScheduleInput) -> Dict[str, object]:
        return {
            'teachers': [teacher.model_dump() for teacher in dataset.teachers],
            'classes': [group.model_dump() for group in dataset.classes],
            'rooms': [room.model_dump() for room in dataset.rooms],
            'days': DAYS,
            'time_slots': TIME_SLOTS,
            'lock_explainer': 'Locked sessions stay fixed when you regenerate the schedule. Unlocked sessions can move during rescheduling.',
        }

    def _semester_summary(self, state: ScheduleState, dataset: ScheduleInput) -> Dict[str, object]:
        weeks = []
        holiday_weeks = {9: ['wednesday', 'thursday'], 16: DAYS}
        exam_weeks = {13: DAYS, 18: DAYS}
        for week in range(1, 19):
            cells = []
            for day in DAYS:
                if week in exam_weeks and day in exam_weeks[week]:
                    cells.append({'day': day, 'label': 'exam', 'kind': 'exam', 'count': 0})
                    continue
                if week in holiday_weeks and day in holiday_weeks[week]:
                    cells.append({'day': day, 'label': 'hol', 'kind': 'holiday', 'count': 0})
                    continue
                count = len([slot for slot in state.slots if slot.day == day])
                cells.append({'day': day, 'label': str(count), 'kind': 'sessions', 'count': count})
            weeks.append({'week': week, 'label': self._week_label(week), 'cells': cells})
        return {'label': 'Semester 1 - Sep 2025 to Jan 2026', 'weeks': weeks}

    def _week_label(self, week: int) -> str:
        labels = {
            1: 'W1 Sep 1', 2: 'W2 Sep 8', 3: 'W3 Sep 15', 4: 'W4 Sep 22', 5: 'W5 Sep 29', 6: 'W6 Oct 6', 7: 'W7 Oct 13', 8: 'W8 Oct 20', 9: 'W9 Oct 27',
            10: 'W10 Nov 3', 11: 'W11 Nov 10', 12: 'W12 Nov 17', 13: 'W13 Nov 24', 14: 'W14 Dec 1', 15: 'W15 Dec 8', 16: 'W16 Dec 15', 17: 'W17 Jan 5', 18: 'W18 Jan 12',
        }
        return labels.get(week, 'W%s' % week)


def create_app() -> FastAPI:
    base_dir = Path(__file__).resolve().parent
    service = SchedulerService(base_dir)
    app = FastAPI(title='Academic Scheduler')
    app.mount('/static', StaticFiles(directory=str(base_dir / 'static')), name='static')

    @app.get('/', response_class=HTMLResponse)
    def index():
        return (base_dir / 'static' / 'index.html').read_text()

    @app.get('/api/bootstrap')
    def bootstrap():
        return service.bootstrap().model_dump()

    @app.post('/api/generate/sample')
    def generate_sample():
        return service.generate_from_sample().model_dump()

    @app.post('/api/generate')
    async def generate(teachers: UploadFile = File(...), classes: UploadFile = File(...), rooms: UploadFile = File(...)):
        return (await service.generate_from_uploads(teachers, classes, rooms)).model_dump()

    @app.post('/api/undo')
    def undo():
        return service.undo().model_dump()

    @app.post('/api/regenerate')
    def regenerate():
        return service.regenerate().model_dump()

    @app.post('/api/slots')
    def create_slot(mutation: SlotMutation):
        return service.create_slot(mutation).model_dump()

    @app.put('/api/slots/{slot_id}')
    def update_slot(slot_id: str, mutation: SlotMutation):
        return service.update_slot(slot_id, mutation).model_dump()

    @app.post('/api/slots/{slot_id}/move')
    def move_slot(slot_id: str, payload: Dict[str, str]):
        day = payload.get('day')
        time_start = payload.get('time_start')
        if day not in DAYS or time_start not in TIME_SLOTS:
            raise HTTPException(status_code=400, detail='Invalid day or time.')
        return service.move_slot(slot_id, day, time_start).model_dump()

    @app.post('/api/slots/{slot_id}/toggle-lock')
    def toggle_lock(slot_id: str):
        return service.toggle_lock(slot_id).model_dump()

    @app.delete('/api/slots/{slot_id}')
    def delete_slot(slot_id: str):
        return service.delete_slot(slot_id).model_dump()

    @app.post('/api/chat')
    def chat(request: ChatRequest):
        return service.chat(request)

    @app.get('/api/export/excel')
    def export_excel():
        path = service.export_excel()
        return FileResponse(path, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', filename=path.name)

    @app.get('/api/export/ical')
    def export_ical():
        path = service.export_ical()
        return FileResponse(path, media_type='text/calendar', filename=path.name)

    return app

from __future__ import annotations

import time
from collections import Counter
from typing import Dict, List, Optional, Tuple

from models import ConflictReport, ScheduleInput, ScheduleMetadata, ScheduleSlot, ScheduleState, Teacher

try:
    from ortools.sat.python import cp_model  # type: ignore
except Exception:  # pragma: no cover
    cp_model = None


TIME_SLOTS = ["09:00", "10:15", "11:30", "12:45", "14:00", "15:15", "16:30", "17:45"]
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday"]
END_TIMES = {
    "09:00": "10:00",
    "10:15": "11:15",
    "11:30": "12:30",
    "12:45": "13:45",
    "14:00": "15:00",
    "15:15": "16:15",
    "16:30": "17:30",
    "17:45": "18:45",
}
OPTIMIZATION_MODES = {
    "compact": {"class_active_days": 12, "teacher_time_consistency": 2},
    "balanced": {"class_active_days": 8, "teacher_time_consistency": 5},
    "teacher_friendly": {"class_active_days": 4, "teacher_time_consistency": 10},
}


class SchedulerSolver:
    def solve(
        self,
        data: ScheduleInput,
        locked_slots: Optional[List[ScheduleSlot]] = None,
        optimization_mode: str = "balanced",
        weight_class_days: Optional[int] = None,
        weight_teacher_consistency: Optional[int] = None,
    ) -> ScheduleState:
        locked_slots = locked_slots or []
        weights = self._resolve_weights(optimization_mode, weight_class_days, weight_teacher_consistency)
        if cp_model is not None:
            try:
                return self._solve_with_ortools(data, locked_slots, optimization_mode, weights)
            except Exception:
                pass
        return self._solve_greedily(data, locked_slots, optimization_mode, weights)

    def _solve_with_ortools(
        self,
        data: ScheduleInput,
        locked_slots: List[ScheduleSlot],
        optimization_mode: str,
        weights: Dict[str, int],
    ) -> ScheduleState:
        started = time.perf_counter()
        model = cp_model.CpModel()
        requests = []
        for group in data.classes:
            for subject in group.subjects:
                eligible = [teacher for teacher in data.teachers if subject.subject_id in teacher.subjects]
                for index in range(subject.sessions_per_week):
                    requests.append((group, subject.subject_id, index, eligible))

        x = {}
        for group, subject_id, index, eligible in requests:
            for teacher in eligible:
                for room in data.rooms:
                    if room.capacity < group.student_count:
                        continue
                    for day in DAYS:
                        for slot in TIME_SLOTS:
                            if slot not in getattr(teacher.availability, day):
                                continue
                            key = (group.id, subject_id, index, teacher.id, room.id, day, slot)
                            x[key] = model.NewBoolVar("x_%s" % "_".join(map(str, key)))

        for group, subject_id, index, _eligible in requests:
            vars_for_request = [
                var for key, var in x.items() if key[0] == group.id and key[1] == subject_id and key[2] == index
            ]
            model.Add(sum(vars_for_request) == 1)

        teacher_time = {}
        room_time = {}
        class_time = {}
        teacher_load = {}
        class_day = {}
        teacher_slot = {}

        for key, var in x.items():
            class_id, _subject_id, _index, teacher_id, room_id, day, slot = key
            teacher_time.setdefault((teacher_id, day, slot), []).append(var)
            room_time.setdefault((room_id, day, slot), []).append(var)
            class_time.setdefault((class_id, day, slot), []).append(var)
            teacher_load.setdefault(teacher_id, []).append(var)
            class_day.setdefault((class_id, day), []).append(var)
            teacher_slot.setdefault((teacher_id, slot), []).append(var)

        for variables in teacher_time.values():
            model.Add(sum(variables) <= 1)
        for variables in room_time.values():
            model.Add(sum(variables) <= 1)
        for variables in class_time.values():
            model.Add(sum(variables) <= 1)
        for variables in class_day.values():
            model.Add(sum(variables) <= 2)

        teachers_by_id = {teacher.id: teacher for teacher in data.teachers}
        for teacher_id, variables in teacher_load.items():
            model.Add(sum(variables) <= teachers_by_id[teacher_id].max_weekly_sessions)

        for locked in locked_slots:
            matches = [
                var
                for key, var in x.items()
                if key[0] == locked.class_id
                and key[1] == locked.subject_id
                and key[3] == locked.teacher_id
                and key[4] == locked.room_id
                and key[5] == locked.day
                and key[6] == locked.time_start
            ]
            if matches:
                model.Add(sum(matches) == 1)

        class_day_active = {}
        for group in data.classes:
            for day in DAYS:
                active_var = model.NewBoolVar("class_day_active_%s_%s" % (group.id, day))
                class_day_active[(group.id, day)] = active_var
                day_vars = class_day.get((group.id, day), [])
                if day_vars:
                    model.Add(sum(day_vars) >= active_var)
                    model.Add(sum(day_vars) <= len(day_vars) * active_var)
                else:
                    model.Add(active_var == 0)

        teacher_slot_used = {}
        for teacher in data.teachers:
            for slot in TIME_SLOTS:
                used_var = model.NewBoolVar("teacher_slot_used_%s_%s" % (teacher.id, slot.replace(":", "")))
                teacher_slot_used[(teacher.id, slot)] = used_var
                slot_vars = teacher_slot.get((teacher.id, slot), [])
                if slot_vars:
                    model.Add(sum(slot_vars) >= used_var)
                    model.Add(sum(slot_vars) <= len(slot_vars) * used_var)
                else:
                    model.Add(used_var == 0)

        total_class_days = sum(class_day_active.values())
        total_teacher_slot_variety = sum(teacher_slot_used.values())
        model.Minimize(
            weights["class_active_days"] * total_class_days
            + weights["teacher_time_consistency"] * total_teacher_slot_variety
        )

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = 12.0
        solver.parameters.num_search_workers = 8
        status = solver.Solve(model)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return ScheduleState(
                slots=list(locked_slots),
                conflicts=[
                    ConflictReport(
                        type="infeasible",
                        slot_ids=[slot.id for slot in locked_slots],
                        message="Solver could not produce a complete schedule.",
                        suggestion="Relax locked sessions, extend teacher availability, or add more rooms.",
                    )
                ],
                locked_slots=[slot.id for slot in locked_slots if slot.locked],
                metadata=ScheduleMetadata(
                    solver_status="INFEASIBLE",
                    solve_time_ms=int((time.perf_counter() - started) * 1000),
                    solver_mode="ortools",
                    optimization_mode=optimization_mode,
                    objective_breakdown={},
                ),
            )

        slots = []
        index_counter = 1
        locked_ids = {slot.id for slot in locked_slots}
        for key, var in x.items():
            if solver.Value(var) != 1:
                continue
            class_id, subject_id, _index, teacher_id, room_id, day, time_start = key
            slot_id = "SLOT_%03d" % index_counter
            existing_lock = self._find_locked_match(locked_slots, class_id, subject_id, teacher_id, room_id, day, time_start)
            if existing_lock is not None:
                slot_id = existing_lock.id
            slots.append(
                ScheduleSlot(
                    id=slot_id,
                    day=day,
                    time_start=time_start,
                    time_end=END_TIMES[time_start],
                    class_id=class_id,
                    subject_id=subject_id,
                    teacher_id=teacher_id,
                    room_id=room_id,
                    locked=slot_id in locked_ids,
                    color_tag=self._default_color(class_id),
                    series_id="%s_%s" % (class_id, subject_id),
                )
            )
            index_counter += 1

        objective_breakdown = {
            "class_active_days": float(sum(solver.Value(var) for var in class_day_active.values())),
            "teacher_time_variation": float(sum(solver.Value(var) for var in teacher_slot_used.values())),
            "weight_class_active_days": float(weights["class_active_days"]),
            "weight_teacher_time_consistency": float(weights["teacher_time_consistency"]),
            "objective_value": float(solver.ObjectiveValue()),
        }
        return ScheduleState(
            slots=slots,
            conflicts=[],
            locked_slots=[slot.id for slot in slots if slot.locked],
            metadata=ScheduleMetadata(
                solver_status="FEASIBLE",
                solve_time_ms=int((time.perf_counter() - started) * 1000),
                solver_mode="ortools",
                last_action="Generated schedule",
                optimization_mode=optimization_mode,
                objective_breakdown=objective_breakdown,
            ),
        )

    def _solve_greedily(
        self,
        data: ScheduleInput,
        locked_slots: List[ScheduleSlot],
        optimization_mode: str,
        weights: Dict[str, int],
    ) -> ScheduleState:
        started = time.perf_counter()
        slots = list(locked_slots)
        teacher_busy = {(slot.teacher_id, slot.day, slot.time_start) for slot in locked_slots}
        room_busy = {(slot.room_id, slot.day, slot.time_start) for slot in locked_slots}
        class_busy = {(slot.class_id, slot.day, slot.time_start) for slot in locked_slots}
        class_day_count = Counter((slot.class_id, slot.day) for slot in locked_slots)
        teacher_load = Counter(slot.teacher_id for slot in locked_slots)
        teacher_slot_used = {(slot.teacher_id, slot.time_start) for slot in locked_slots}
        conflicts = []
        slot_counter = len(locked_slots) + 1

        for group in data.classes:
            for requirement in group.subjects:
                placed = sum(1 for slot in locked_slots if slot.class_id == group.id and slot.subject_id == requirement.subject_id)
                remaining = requirement.sessions_per_week - placed
                eligible_teachers = [teacher for teacher in data.teachers if requirement.subject_id in teacher.subjects]
                for _ in range(max(remaining, 0)):
                    assignment = self._find_best_assignment(
                        group.id,
                        group.student_count,
                        data.rooms,
                        eligible_teachers,
                        teacher_busy,
                        room_busy,
                        class_busy,
                        class_day_count,
                        teacher_load,
                        teacher_slot_used,
                        weights,
                    )
                    if assignment is None:
                        conflicts.append(
                            ConflictReport(
                                type="unassigned_session",
                                slot_ids=[],
                                message="Could not place %s for %s" % (requirement.subject_id, group.name),
                                suggestion="Increase teacher availability, add rooms, or reduce session demand.",
                            )
                        )
                        continue
                    teacher, room, day, time_start = assignment
                    slot = ScheduleSlot(
                        id="SLOT_%03d" % slot_counter,
                        day=day,
                        time_start=time_start,
                        time_end=END_TIMES[time_start],
                        class_id=group.id,
                        subject_id=requirement.subject_id,
                        teacher_id=teacher.id,
                        room_id=room.id,
                        color_tag=self._default_color(group.id),
                        series_id="%s_%s" % (group.id, requirement.subject_id),
                    )
                    slots.append(slot)
                    teacher_busy.add((teacher.id, day, time_start))
                    room_busy.add((room.id, day, time_start))
                    class_busy.add((group.id, day, time_start))
                    class_day_count[(group.id, day)] += 1
                    teacher_load[teacher.id] += 1
                    teacher_slot_used.add((teacher.id, time_start))
                    slot_counter += 1

        objective_breakdown = {
            "class_active_days": float(len({(slot.class_id, slot.day) for slot in slots})),
            "teacher_time_variation": float(len({(slot.teacher_id, slot.time_start) for slot in slots})),
            "weight_class_active_days": float(weights["class_active_days"]),
            "weight_teacher_time_consistency": float(weights["teacher_time_consistency"]),
        }
        return ScheduleState(
            slots=slots,
            conflicts=conflicts,
            locked_slots=[slot.id for slot in slots if slot.locked],
            metadata=ScheduleMetadata(
                solver_status="FEASIBLE" if not conflicts else "PARTIAL",
                solve_time_ms=int((time.perf_counter() - started) * 1000),
                solver_mode="greedy",
                last_action="Generated schedule",
                optimization_mode=optimization_mode,
                objective_breakdown=objective_breakdown,
            ),
        )

    def _find_best_assignment(
        self,
        class_id: str,
        student_count: int,
        rooms,
        teachers: List[Teacher],
        teacher_busy,
        room_busy,
        class_busy,
        class_day_count,
        teacher_load,
        teacher_slot_used,
        weights: Dict[str, int],
    ) -> Optional[Tuple[Teacher, object, str, str]]:
        candidates = []
        for teacher in sorted(teachers, key=lambda item: (teacher_load[item.id], item.name)):
            if teacher_load[teacher.id] >= teacher.max_weekly_sessions:
                continue
            for day in DAYS:
                if class_day_count[(class_id, day)] >= 2:
                    continue
                availability = getattr(teacher.availability, day)
                for time_start in availability:
                    if (teacher.id, day, time_start) in teacher_busy:
                        continue
                    if (class_id, day, time_start) in class_busy:
                        continue
                    for room in rooms:
                        if room.capacity < student_count:
                            continue
                        if (room.id, day, time_start) in room_busy:
                            continue
                        new_class_day_penalty = 1 if class_day_count[(class_id, day)] == 0 else 0
                        new_teacher_slot_penalty = 1 if (teacher.id, time_start) not in teacher_slot_used else 0
                        score = (
                            weights["class_active_days"] * new_class_day_penalty
                            + weights["teacher_time_consistency"] * new_teacher_slot_penalty,
                            teacher_load[teacher.id],
                            class_day_count[(class_id, day)],
                            DAYS.index(day),
                            TIME_SLOTS.index(time_start),
                        )
                        candidates.append((score, teacher, room, day, time_start))
        if not candidates:
            return None
        _, teacher, room, day, time_start = sorted(candidates, key=lambda item: item[0])[0]
        return teacher, room, day, time_start

    def _resolve_weights(
        self,
        optimization_mode: str,
        weight_class_days: Optional[int],
        weight_teacher_consistency: Optional[int],
    ) -> Dict[str, int]:
        base = OPTIMIZATION_MODES.get(optimization_mode, OPTIMIZATION_MODES["balanced"]).copy()
        if weight_class_days is not None:
            base["class_active_days"] = int(weight_class_days)
        if weight_teacher_consistency is not None:
            base["teacher_time_consistency"] = int(weight_teacher_consistency)
        return base

    def _find_locked_match(
        self,
        locked_slots: List[ScheduleSlot],
        class_id: str,
        subject_id: str,
        teacher_id: str,
        room_id: str,
        day: str,
        time_start: str,
    ) -> Optional[ScheduleSlot]:
        for slot in locked_slots:
            if (
                slot.class_id == class_id
                and slot.subject_id == subject_id
                and slot.teacher_id == teacher_id
                and slot.room_id == room_id
                and slot.day == day
                and slot.time_start == time_start
            ):
                return slot
        return None

    def _default_color(self, class_id: str) -> str:
        palette = ["blue", "indigo", "mint", "amber", "rose", "stone"]
        return palette[abs(hash(class_id)) % len(palette)]

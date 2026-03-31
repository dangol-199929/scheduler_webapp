from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

VALID_SLOTS = ["09:00", "10:15", "11:30", "12:45", "14:00", "15:15", "16:30", "17:45"]
VALID_SLOT_SET = set(VALID_SLOTS)
VALID_END_TIMES = {"10:00", "11:15", "12:30", "13:45", "15:00", "16:15", "17:30", "18:45"}
VALID_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday"]
VALID_DAY_SET = set(VALID_DAYS)
ROOM_TYPES = {"lab", "classroom"}
DEFAULT_COLOR_TAGS = ["blue", "indigo", "mint", "amber", "rose", "stone"]


class TeacherAvailability(BaseModel):
    monday: List[str] = Field(default_factory=list)
    tuesday: List[str] = Field(default_factory=list)
    wednesday: List[str] = Field(default_factory=list)
    thursday: List[str] = Field(default_factory=list)
    friday: List[str] = Field(default_factory=list)

    @field_validator("*", mode="before")
    @classmethod
    def validate_slots(cls, value: Any) -> List[str]:
        slots = value or []
        for slot in slots:
            if slot not in VALID_SLOT_SET:
                raise ValueError("Invalid slot '%s'" % slot)
        return list(slots)


class Teacher(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    subjects: List[str]
    availability: TeacherAvailability
    max_weekly_sessions: int = 14

    @model_validator(mode="after")
    def ensure_availability(self) -> "Teacher":
        total = sum(len(slots) for slots in self.availability.model_dump().values())
        if total == 0:
            raise ValueError("Teacher %s has no availability defined" % self.name)
        if len(self.subjects) > 3:
            raise ValueError("Teacher %s should not have more than 3 subjects in this model" % self.name)
        return self


class SubjectRequirement(BaseModel):
    subject_id: str
    sessions_per_week: int


class ScheduleClass(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str = Field(alias="class_name")
    student_count: int
    subjects: List[SubjectRequirement]

    @model_validator(mode="after")
    def validate_subject_plan(self) -> "ScheduleClass":
        if not 3 <= len(self.subjects) <= 5:
            raise ValueError("Class %s must have between 3 and 5 subjects" % self.name)
        total_sessions = sum(subject.sessions_per_week for subject in self.subjects)
        if total_sessions != 7:
            raise ValueError("Class %s must total exactly 7 sessions per week" % self.name)
        return self


class Room(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str = Field(alias="room_name")
    capacity: int
    type: Literal["lab", "classroom"] = "classroom"


class TeachersFile(BaseModel):
    teachers: List[Teacher]


class ClassesFile(BaseModel):
    classes: List[ScheduleClass]

    @model_validator(mode="before")
    @classmethod
    def accept_class_groups(cls, value: Any):
        if isinstance(value, dict) and "class_groups" in value and "classes" not in value:
            return {"classes": value["class_groups"]}
        return value


class RoomsFile(BaseModel):
    rooms: List[Room]


class ConflictReport(BaseModel):
    type: str
    slot_ids: List[str] = Field(default_factory=list)
    message: str
    suggestion: Optional[str] = None


class ScheduleSlot(BaseModel):
    id: str
    day: str
    time_start: str
    time_end: str
    class_id: str
    subject_id: str
    teacher_id: str
    room_id: str
    locked: bool = False
    status: Literal["valid", "conflict", "suboptimal"] = "valid"
    conflict_reason: Optional[str] = None
    color_tag: str = "blue"
    notes: str = ""
    series_id: Optional[str] = None

    @field_validator("day")
    @classmethod
    def validate_day(cls, value: str) -> str:
        value = value.lower().strip()
        if value not in VALID_DAY_SET:
            raise ValueError("Invalid day '%s'" % value)
        return value

    @field_validator("time_start", "time_end")
    @classmethod
    def validate_time(cls, value: str) -> str:
        if value not in VALID_SLOT_SET and value not in VALID_END_TIMES:
            raise ValueError("Invalid time '%s'" % value)
        return value


class ScheduleMetadata(BaseModel):
    solver_status: str
    solve_time_ms: int
    solver_mode: str
    last_action: str = ""
    optimization_mode: str = "balanced"
    objective_breakdown: Dict[str, float] = Field(default_factory=dict)


class ScheduleState(BaseModel):
    version: int = 1
    schema_version: int = 1
    generated_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat() + "Z")
    slots: List[ScheduleSlot] = Field(default_factory=list)
    conflicts: List[ConflictReport] = Field(default_factory=list)
    locked_slots: List[str] = Field(default_factory=list)
    metadata: ScheduleMetadata


class ScheduleInput(BaseModel):
    teachers: List[Teacher]
    classes: List[ScheduleClass]
    rooms: List[Room]

    @model_validator(mode="after")
    def validate_references(self) -> "ScheduleInput":
        teacher_ids = {teacher.id for teacher in self.teachers}
        class_ids = {group.id for group in self.classes}
        room_ids = {room.id for room in self.rooms}
        if len(teacher_ids) != len(self.teachers):
            raise ValueError("Duplicate teacher ids detected")
        if len(class_ids) != len(self.classes):
            raise ValueError("Duplicate class ids detected")
        if len(room_ids) != len(self.rooms):
            raise ValueError("Duplicate room ids detected")
        if len(self.rooms) != 4:
            raise ValueError("This scheduler currently expects exactly 4 rooms")
        return self


class SlotMutation(BaseModel):
    class_id: str
    subject_id: str
    teacher_id: str
    room_id: str
    day: str
    time_start: str
    locked: bool = False
    color_tag: str = "blue"
    notes: str = ""
    recurrence_scope: Literal["this_session_only", "this_and_future", "entire_semester"] = "this_session_only"


class ChatRequest(BaseModel):
    message: str


class ChatResponse(BaseModel):
    reply: str
    state: ScheduleState


class AppSnapshot(BaseModel):
    state: ScheduleState
    catalog: Dict[str, Any]
    semester: Dict[str, Any]


def build_schedule_input(teachers: Dict[str, Any], classes: Dict[str, Any], rooms: Dict[str, Any]) -> ScheduleInput:
    return ScheduleInput(
        teachers=TeachersFile.model_validate(teachers).teachers,
        classes=ClassesFile.model_validate(classes).classes,
        rooms=RoomsFile.model_validate(rooms).rooms,
    )

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from pydantic import ValidationError

from models import ScheduleInput, ScheduleState


class StateManager:
    def __init__(self, db_path: str = "schedule.db") -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self._init_schema()

    def _init_schema(self) -> None:
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS schedule_versions (
                version INTEGER PRIMARY KEY AUTOINCREMENT,
                state_json TEXT NOT NULL,
                created_at TEXT DEFAULT (datetime('now')),
                source TEXT
            );
            CREATE TABLE IF NOT EXISTS locked_slots (
                slot_id TEXT PRIMARY KEY
            );
            CREATE TABLE IF NOT EXISTS dataset_store (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                dataset_json TEXT NOT NULL,
                updated_at TEXT DEFAULT (datetime('now'))
            );
            """
        )
        self.db.commit()

    def save(self, state: ScheduleState, source: str) -> int:
        payload = state.model_dump_json()
        cursor = self.db.execute(
            "INSERT INTO schedule_versions (state_json, source) VALUES (?, ?)",
            (payload, source),
        )
        self.db.commit()
        return int(cursor.lastrowid)

    def get_current(self) -> Optional[ScheduleState]:
        row = self.db.execute(
            "SELECT version, state_json FROM schedule_versions ORDER BY version DESC LIMIT 1"
        ).fetchone()
        if not row:
            return None
        state = ScheduleState.model_validate_json(row[1])
        state.version = int(row[0])
        return state

    def undo(self) -> ScheduleState:
        row = self.db.execute(
            "SELECT version, state_json FROM schedule_versions ORDER BY version DESC LIMIT 1 OFFSET 1"
        ).fetchone()
        if not row:
            raise ValueError("Nothing to undo")
        state = ScheduleState.model_validate_json(row[1])
        state.version = int(row[0])
        return state

    def lock_slot(self, slot_id: str) -> None:
        self.db.execute("INSERT OR IGNORE INTO locked_slots (slot_id) VALUES (?)", (slot_id,))
        self.db.commit()

    def unlock_slot(self, slot_id: str) -> None:
        self.db.execute("DELETE FROM locked_slots WHERE slot_id = ?", (slot_id,))
        self.db.commit()

    def replace_locked_slots(self, slot_ids) -> None:
        self.db.execute("DELETE FROM locked_slots")
        self.db.executemany("INSERT OR IGNORE INTO locked_slots (slot_id) VALUES (?)", [(slot_id,) for slot_id in slot_ids])
        self.db.commit()

    def get_locked_slots(self):
        rows = self.db.execute("SELECT slot_id FROM locked_slots ORDER BY slot_id").fetchall()
        return [row[0] for row in rows]

    def save_dataset(self, dataset: ScheduleInput) -> None:
        self.db.execute(
            "INSERT INTO dataset_store (id, dataset_json, updated_at) VALUES (1, ?, datetime('now')) "
            "ON CONFLICT(id) DO UPDATE SET dataset_json=excluded.dataset_json, updated_at=datetime('now')",
            (dataset.model_dump_json(),),
        )
        self.db.commit()

    def get_dataset(self) -> Optional[ScheduleInput]:
        row = self.db.execute("SELECT dataset_json FROM dataset_store WHERE id = 1").fetchone()
        if not row:
            return None
        try:
            return ScheduleInput.model_validate_json(row[0])
        except ValidationError:
            return None

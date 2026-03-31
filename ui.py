from __future__ import annotations

from pathlib import Path

import gradio as gr

from scheduler_webapp.exporters import ExcelExporter, ICalExporter
from scheduler_webapp.ingestion import load_schedule_input
from scheduler_webapp.solver import DAYS, TIME_SLOTS, SchedulerSolver
from scheduler_webapp.state_manager import StateManager

GRID_CSS = """
.conflict-hard { background: rgba(226,75,74,0.15); border: 1px solid #E24B4A; }
.slot-locked { border: 2px solid #1D9E75; }
"""


class SchedulerUI:
    def __init__(self) -> None:
        self.state = StateManager()
        self.solver = SchedulerSolver()
        self.excel = ExcelExporter()
        self.ical = ICalExporter()
        self.exports_dir = Path("scheduler_webapp/exports")
        self.exports_dir.mkdir(parents=True, exist_ok=True)

    def build(self):
        with gr.Blocks(css=GRID_CSS, title="Academic Scheduler") as app:
            gr.Markdown("# Academic Scheduler")
            gr.Markdown("Upload `teachers`, `classes`, and `rooms` as JSON or XLSX, then generate a schedule.")

            with gr.Row():
                teachers_file = gr.File(label="teachers", file_types=[".json", ".xlsx"])
                classes_file = gr.File(label="classes", file_types=[".json", ".xlsx"])
                rooms_file = gr.File(label="rooms", file_types=[".json", ".xlsx"])

            with gr.Row():
                generate_button = gr.Button("Generate Schedule", variant="primary")
                undo_button = gr.Button("Undo")
                export_excel_button = gr.Button("Export Excel")
                export_ical_button = gr.Button("Export iCal")

            status_box = gr.Textbox(label="Status", interactive=False)
            schedule_grid = gr.Dataframe(
                headers=["Time", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
                datatype=["str", "str", "str", "str", "str", "str"],
                interactive=False,
                wrap=True,
                label="Schedule Grid",
            )
            conflicts_panel = gr.JSON(label="Conflicts")
            locked_slot_box = gr.Textbox(
                label="Lock Slot ID",
                placeholder="Example: SLOT_001",
                interactive=True,
            )
            lock_button = gr.Button("Lock Current Slot")
            current_state_json = gr.JSON(label="Current State")
            file_download = gr.File(label="Export File", interactive=False)

            generate_button.click(
                fn=self.generate_schedule,
                inputs=[teachers_file, classes_file, rooms_file],
                outputs=[status_box, schedule_grid, conflicts_panel, current_state_json],
            )
            undo_button.click(
                fn=self.undo_schedule,
                outputs=[status_box, schedule_grid, conflicts_panel, current_state_json],
            )
            lock_button.click(
                fn=self.lock_slot,
                inputs=[locked_slot_box],
                outputs=[status_box, schedule_grid, conflicts_panel, current_state_json],
            )
            export_excel_button.click(fn=self.export_excel, outputs=[status_box, file_download])
            export_ical_button.click(fn=self.export_ical, outputs=[status_box, file_download])

        return app

    def generate_schedule(self, teachers_file, classes_file, rooms_file):
        if not teachers_file or not classes_file or not rooms_file:
            raise gr.Error("All three input files are required.")
        data = load_schedule_input(teachers_file.name, classes_file.name, rooms_file.name)
        current = self.state.get_current()
        locked_ids = set(self.state.get_locked_slots())
        locked_slots = []
        if current is not None:
            locked_slots = [slot for slot in current.slots if slot.id in locked_ids]
            for slot in locked_slots:
                slot.locked = True
        state = self.solver.solve(data, locked_slots=locked_slots)
        version = self.state.save(state, "solver")
        state.version = version
        return self._render_state("Generated version %s (%s)" % (version, state.metadata.solver_mode), state)

    def undo_schedule(self):
        state = self.state.undo()
        return self._render_state("Loaded previous version %s" % state.version, state)

    def lock_slot(self, slot_id: str):
        current = self.state.get_current()
        if current is None:
            raise gr.Error("No current schedule to lock.")
        matches = [slot for slot in current.slots if slot.id == slot_id.strip()]
        if not matches:
            raise gr.Error("Slot not found: %s" % slot_id)
        self.state.lock_slot(slot_id.strip())
        matches[0].locked = True
        current.locked_slots = sorted(set(current.locked_slots + [slot_id.strip()]))
        self.state.save(current, "ui_edit")
        return self._render_state("Locked slot %s" % slot_id.strip(), current)

    def export_excel(self):
        state = self.state.get_current()
        if state is None:
            raise gr.Error("No schedule available to export.")
        path = self.excel.export(state, str(self.exports_dir / "schedule.xlsx"))
        return "Excel export ready", path

    def export_ical(self):
        state = self.state.get_current()
        if state is None:
            raise gr.Error("No schedule available to export.")
        path = self.ical.export(state, str(self.exports_dir / "schedule.ics"))
        return "iCal export ready", path

    def _render_state(self, message: str, state):
        return message, self.build_grid(state), [conflict.model_dump() for conflict in state.conflicts], state.model_dump()

    def build_grid(self, state):
        by_cell = {}
        for slot in state.slots:
            cell_text = "%s\n%s\n%s%s" % (
                slot.subject_id,
                slot.teacher_id,
                slot.room_id,
                "\n[LOCKED]" if slot.locked else "",
            )
            by_cell[(slot.day, slot.time_start)] = cell_text
        rows = []
        for time_start in TIME_SLOTS:
            row = [time_start]
            for day in DAYS:
                row.append(by_cell.get((day, time_start), ""))
            rows.append(row)
        return rows

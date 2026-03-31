# Academic Scheduler

Local academic scheduling web app with a weekly calendar, semester summary, drag-and-drop editing, conflict review, exports, and a lightweight chatbot drawer.

## Run

```bash
cd /Users/fox/Desktop/personal/scheduler_webapp
source .venv/bin/activate
python3 main.py
```

Open [http://127.0.0.1:7860](http://127.0.0.1:7860).

## Features

- Google Calendar-style weekly grid with drag-and-drop session moves
- Right-side edit drawer for create, edit, delete, notes, color, lock, and recurrence scope
- Class, teacher, and room views from the same calendar
- Semester heatmap summary view
- Conflict sidebar with suggestions
- Bottom chatbot drawer for common scheduling commands
- OR-Tools optimization modes for class compression and teacher time consistency
- Excel and iCal export

## Locking

Locked sessions stay fixed when you regenerate the timetable. Use locking for sessions you have manually approved and do not want the solver to move.

## Optimization Modes

- `compact`: minimize active class days aggressively
- `balanced`: trade off class compression and teacher consistency
- `teacher_friendly`: prefer consistent teacher times across the week

## Mock Data

Regenerate the bundled sample JSON and Excel files:

```bash
cd /Users/fox/Desktop/personal/scheduler_webapp
source .venv/bin/activate
python3 mock_data_generator.py
```

Excel upload format:

- `teachers.xlsx`: `name`, `subjects`, `availability`
- `classes.xlsx`: `class_name`, `subjects_per_week`
- `rooms.xlsx`: `room_name`, `capacity`

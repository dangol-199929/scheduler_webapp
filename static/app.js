const stateStore = {
  snapshot: null,
  selectedViewMode: 'week',
  viewBy: 'classes',
  filterId: 'all',
  editingSlotId: null,
  dragSlotId: null,
  chatCollapsed: true,
  selectedWeekLabel: 'Week 7 - Sep 9-13, 2025',
};

const toneMap = {
  blue: 'tone-blue',
  indigo: 'tone-indigo',
  mint: 'tone-mint',
  amber: 'tone-amber',
  rose: 'tone-rose',
  stone: 'tone-stone',
};

const els = {};

document.addEventListener('DOMContentLoaded', async () => {
  cacheElements();
  bindEvents();
  await refresh('/api/bootstrap');
});

function cacheElements() {
  Object.assign(els, {
    statusText: document.getElementById('statusText'),
    weekTitle: document.getElementById('weekTitle'),
    viewBySelect: document.getElementById('viewBySelect'),
    filterSelect: document.getElementById('filterSelect'),
    filterChips: document.getElementById('filterChips'),
    weekView: document.getElementById('weekView'),
    semesterView: document.getElementById('semesterView'),
    conflictList: document.getElementById('conflictList'),
    conflictCount: document.getElementById('conflictCount'),
    lockHint: document.getElementById('lockHint'),
    editorDrawer: document.getElementById('editorDrawer'),
    drawerBackdrop: document.getElementById('drawerBackdrop'),
    drawerTitle: document.getElementById('drawerTitle'),
    drawerConflict: document.getElementById('drawerConflict'),
    slotForm: document.getElementById('slotForm'),
    subjectSelect: document.getElementById('subjectSelect'),
    classSelect: document.getElementById('classSelect'),
    teacherSelect: document.getElementById('teacherSelect'),
    daySelect: document.getElementById('daySelect'),
    timeSelect: document.getElementById('timeSelect'),
    roomSelect: document.getElementById('roomSelect'),
    colorRow: document.getElementById('colorRow'),
    colorTagInput: document.getElementById('colorTagInput'),
    notesInput: document.getElementById('notesInput'),
    lockedInput: document.getElementById('lockedInput'),
    chatLog: document.getElementById('chatLog'),
    chatForm: document.getElementById('chatForm'),
    chatInput: document.getElementById('chatInput'),
    chatDrawer: document.getElementById('chatDrawer'),
    chatFabBtn: document.getElementById('chatFabBtn'),
    toast: document.getElementById('toast'),
    deleteBtn: document.getElementById('deleteBtn'),
    toggleLockBtn: document.getElementById('toggleLockBtn'),
    saveBtn: document.getElementById('saveBtn'),
  });
}

function bindEvents() {
  document.getElementById('sampleGenerateBtn').addEventListener('click', async () => {
    await refresh('/api/generate/sample', { method: 'POST' });
    showToast('Generated from sample data');
  });

  document.getElementById('uploadGenerateBtn').addEventListener('click', async () => {
    const teachers = document.getElementById('teachersFile').files[0];
    const classes = document.getElementById('classesFile').files[0];
    const rooms = document.getElementById('roomsFile').files[0];
    if (!teachers || !classes || !rooms) {
      showToast('Select teachers, classes, and rooms files first.');
      return;
    }
    const form = new FormData();
    form.append('teachers', teachers);
    form.append('classes', classes);
    form.append('rooms', rooms);
    await refresh('/api/generate', { method: 'POST', body: form });
    showToast('Generated from uploaded data');
  });

  document.getElementById('undoBtn').addEventListener('click', async () => {
    await refresh('/api/undo', { method: 'POST' });
    showToast('Undo applied');
  });

  document.getElementById('regenerateBtn').addEventListener('click', async () => {
    await refresh('/api/regenerate', { method: 'POST' });
    showToast('Regenerated from current dataset');
  });

  document.getElementById('newSessionBtn').addEventListener('click', () => openDrawer());
  document.getElementById('closeDrawerBtn').addEventListener('click', closeDrawer);
  document.getElementById('cancelDrawerBtn').addEventListener('click', closeDrawer);
  els.drawerBackdrop.addEventListener('click', closeDrawer);
  document.getElementById('saveBtn').addEventListener('click', saveSlot);
  document.getElementById('deleteBtn').addEventListener('click', deleteCurrentSlot);
  document.getElementById('toggleLockBtn').addEventListener('click', toggleCurrentSlotLock);
  document.getElementById('toggleChatBtn').addEventListener('click', collapseChat);
  els.chatFabBtn.addEventListener('click', expandChat);
  document.getElementById('todayBtn').addEventListener('click', () => showToast('Week view is pinned to the current semester example.'));
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      closeDrawer();
    }
  });

  els.viewBySelect.addEventListener('change', () => {
    stateStore.viewBy = els.viewBySelect.value;
    stateStore.filterId = 'all';
    renderFilterOptions();
    render();
  });

  els.filterSelect.addEventListener('change', () => {
    stateStore.filterId = els.filterSelect.value;
    render();
  });

  document.querySelectorAll('#viewModeTabs button').forEach((button) => {
    button.addEventListener('click', () => {
      document.querySelectorAll('#viewModeTabs button').forEach((item) => item.classList.remove('active'));
      button.classList.add('active');
      stateStore.selectedViewMode = button.dataset.mode;
      render();
    });
  });

  els.chatForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const message = els.chatInput.value.trim();
    if (!message) return;
    appendChat('user', message);
    els.chatInput.value = '';
    try {
      const response = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Chat command failed');
      stateStore.snapshot = data.snapshot;
      appendChat('assistant', data.reply);
      expandChat();
      afterSnapshot();
      showToast(data.reply);
    } catch (error) {
      appendChat('assistant', error.message);
      showToast(error.message);
    }
  });
}

async function refresh(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || 'Request failed');
  }
  stateStore.snapshot = data;
  afterSnapshot();
}

function afterSnapshot() {
  renderViewByOptions();
  renderFilterOptions();
  renderFormOptions();
  renderChatState();
  render();
}

function render() {
  const snapshot = stateStore.snapshot;
  if (!snapshot) return;
  els.weekTitle.textContent = stateStore.selectedWeekLabel;
  els.statusText.textContent = snapshot.state.metadata.last_action || 'Schedule ready';
  els.lockHint.textContent = snapshot.catalog.lock_explainer;
  renderFilterChips();
  renderWeek();
  renderSemester();
  renderConflicts();
  if (stateStore.selectedViewMode === 'week') {
    els.weekView.classList.remove('hidden');
    els.semesterView.classList.add('hidden');
  } else {
    els.weekView.classList.add('hidden');
    els.semesterView.classList.remove('hidden');
  }
}

function renderViewByOptions() {
  const options = [
    { value: 'classes', label: 'All classes' },
    { value: 'teachers', label: 'Teacher view' },
    { value: 'rooms', label: 'Room view' },
  ];
  els.viewBySelect.innerHTML = options.map((option) => `<option value="${option.value}">${option.label}</option>`).join('');
  els.viewBySelect.value = stateStore.viewBy;
}

function renderFilterOptions() {
  const catalog = stateStore.snapshot.catalog;
  const items = stateStore.viewBy === 'classes' ? catalog.classes : stateStore.viewBy === 'teachers' ? catalog.teachers : catalog.rooms;
  const options = [{ value: 'all', label: stateStore.viewBy === 'classes' ? 'All classes' : stateStore.viewBy === 'teachers' ? 'All teachers' : 'All rooms' }]
    .concat(items.map((item) => ({ value: item.id, label: item.name })));
  els.filterSelect.innerHTML = options.map((option) => `<option value="${option.value}">${option.label}</option>`).join('');
  els.filterSelect.value = options.some((option) => option.value === stateStore.filterId) ? stateStore.filterId : 'all';
  stateStore.filterId = els.filterSelect.value;
}

function renderFilterChips() {
  const classes = stateStore.snapshot.catalog.classes;
  els.filterChips.innerHTML = ['all'].concat(classes.map((item) => item.id)).map((classId, index) => {
    const label = classId === 'all' ? 'All classes' : classes.find((item) => item.id === classId).name;
    const tone = ['blue', 'indigo', 'mint', 'amber', 'rose'][index % 5];
    return `<button class="chip" data-tone="${tone}" data-filter="${classId}">${label}</button>`;
  }).join('');
  els.filterChips.querySelectorAll('.chip').forEach((chip) => {
    chip.addEventListener('click', () => {
      stateStore.viewBy = 'classes';
      els.viewBySelect.value = 'classes';
      stateStore.filterId = chip.dataset.filter;
      renderFilterOptions();
      els.filterSelect.value = stateStore.filterId;
      render();
    });
  });
}

function renderWeek() {
  const catalog = stateStore.snapshot.catalog;
  const days = catalog.days;
  const times = catalog.time_slots;
  const filteredSlots = getFilteredSlots();
  const slotLookup = new Map();
  filteredSlots.forEach((slot) => {
    const key = `${slot.day}-${slot.time_start}`;
    const existing = slotLookup.get(key) || [];
    existing.push(slot);
    slotLookup.set(key, existing);
  });
  const header = ['<div class="header-cell"></div>']
    .concat(days.map((day, index) => `<div class="header-cell"><strong>${day.slice(0, 3).toUpperCase()}</strong><span>${9 + index}</span></div>`))
    .join('');
  const rows = times.map((time) => {
    const cells = [`<div class="time-cell">${formatTime(time)}</div>`];
    days.forEach((day) => {
      const slots = slotLookup.get(`${day}-${time}`) || [];
      cells.push(`<div class="drop-cell" data-day="${day}" data-time="${time}">${slots.map((slot) => renderCard(slot)).join('')}</div>`);
    });
    return cells.join('');
  }).join('');
  els.weekView.innerHTML = header + rows;
  bindWeekInteractions();
}

function renderCard(slot) {
  const teacherName = findName('teachers', slot.teacher_id);
  const roomName = findName('rooms', slot.room_id);
  const className = findName('classes', slot.class_id);
  return `
    <article class="session-card ${toneMap[slot.color_tag] || toneMap.blue} ${slot.status === 'conflict' ? 'conflict' : ''} ${slot.locked ? 'locked' : ''}" draggable="true" data-slot-id="${slot.id}">
      <h4>${slot.subject_id} - ${className}</h4>
      <p>${teacherName} - ${roomName}</p>
      <p>${slot.locked ? 'locked' : 'editable'}${slot.notes ? ' - notes' : ''}</p>
    </article>
  `;
}

function bindWeekInteractions() {
  document.querySelectorAll('.session-card').forEach((card) => {
    card.addEventListener('click', () => openDrawer(card.dataset.slotId));
    card.addEventListener('dragstart', () => {
      stateStore.dragSlotId = card.dataset.slotId;
      highlightDropTargets();
    });
    card.addEventListener('dragend', clearDropTargets);
  });

  document.querySelectorAll('.drop-cell').forEach((cell) => {
    cell.addEventListener('click', (event) => {
      if (event.target.closest('.session-card')) return;
      openDrawer(null, cell.dataset.day, cell.dataset.time);
    });
    cell.addEventListener('dragover', (event) => event.preventDefault());
    cell.addEventListener('drop', async (event) => {
      event.preventDefault();
      if (!stateStore.dragSlotId) return;
      await moveDraggedSlot(cell.dataset.day, cell.dataset.time);
    });
  });
}

function renderSemester() {
  const semester = stateStore.snapshot.semester;
  const days = stateStore.snapshot.catalog.days;
  const rows = [
    `<div class="semester-header"><h2>${semester.label}</h2><p>Click any row to review the week in the detail calendar.</p></div>`,
    '<div class="semester-grid">',
    '<div class="semester-day-head"></div>',
    ...days.map((day) => `<div class="semester-day-head">${day.slice(0, 3).toUpperCase()}</div>`),
  ];
  semester.weeks.forEach((week) => {
    rows.push(`<button class="semester-row-label semester-jump" data-week="${week.week}" data-label="${week.label}">${week.label}</button>`);
    week.cells.forEach((cell) => {
      const density = cell.count >= 7 ? 'high' : cell.count >= 5 ? 'medium' : 'low';
      rows.push(`<button class="semester-cell semester-jump ${cell.kind} ${cell.kind === 'sessions' ? density : ''}" data-week="${week.week}" data-label="${week.label}">${cell.label}</button>`);
    });
  });
  rows.push('</div>');
  els.semesterView.innerHTML = rows.join('');
  els.semesterView.querySelectorAll('.semester-jump').forEach((button) => {
    button.addEventListener('click', () => jumpToWeek(button.dataset.label));
  });
}

function renderConflicts() {
  const conflicts = stateStore.snapshot.state.conflicts;
  els.conflictCount.textContent = `${conflicts.length} issue${conflicts.length === 1 ? '' : 's'}`;
  els.conflictList.innerHTML = conflicts.map((conflict) => `
    <div class="conflict-item">
      <h4><span>•</span>${formatConflictTitle(conflict.type)}</h4>
      <p>${conflict.message}</p>
      ${conflict.suggestion ? `<p>${conflict.suggestion}</p>` : ''}
      ${conflict.slot_ids && conflict.slot_ids.length ? `<button data-slot-focus="${conflict.slot_ids[0]}">Open session</button>` : ''}
    </div>
  `).join('');
  els.conflictList.querySelectorAll('[data-slot-focus]').forEach((button) => {
    button.addEventListener('click', () => openDrawer(button.dataset.slotFocus));
  });
}

function renderFormOptions() {
  const snapshot = stateStore.snapshot;
  fillSelect(els.classSelect, snapshot.catalog.classes.map((item) => ({ value: item.id, label: item.name })));
  fillSelect(els.teacherSelect, snapshot.catalog.teachers.map((item) => ({ value: item.id, label: item.name })));
  fillSelect(els.roomSelect, snapshot.catalog.rooms.map((item) => ({ value: item.id, label: item.name })));
  fillSelect(els.daySelect, snapshot.catalog.days.map((item) => ({ value: item, label: capitalize(item) })));
  fillSelect(els.timeSelect, snapshot.catalog.time_slots.map((item) => ({ value: item, label: item })));
  renderSubjectOptions();
  renderColorRow();
  els.classSelect.onchange = renderSubjectOptions;
}

function renderSubjectOptions() {
  const group = stateStore.snapshot.catalog.classes.find((item) => item.id === els.classSelect.value) || stateStore.snapshot.catalog.classes[0];
  if (!group) return;
  fillSelect(els.subjectSelect, group.subjects.map((item) => ({ value: item.subject_id, label: item.subject_id })));
}

function renderColorRow() {
  const tones = ['blue', 'indigo', 'mint', 'amber', 'rose', 'stone'];
  els.colorRow.innerHTML = tones.map((tone) => `<button type="button" class="color-chip ${tone} ${els.colorTagInput.value === tone ? 'active' : ''}" data-tone="${tone}"></button>`).join('');
  els.colorRow.querySelectorAll('.color-chip').forEach((button) => {
    button.addEventListener('click', () => {
      els.colorTagInput.value = button.dataset.tone;
      renderColorRow();
    });
  });
}

function openDrawer(slotId = null, day = null, time = null) {
  stateStore.editingSlotId = slotId;
  const slot = slotId ? stateStore.snapshot.state.slots.find((item) => item.id === slotId) : null;
  els.drawerTitle.textContent = slot ? 'Edit session' : 'Create session';
  els.deleteBtn.style.visibility = slot ? 'visible' : 'hidden';
  els.toggleLockBtn.style.visibility = slot ? 'visible' : 'hidden';
  const classId = slot?.class_id || stateStore.snapshot.catalog.classes[0]?.id;
  els.classSelect.value = classId;
  renderSubjectOptions();
  els.subjectSelect.value = slot?.subject_id || stateStore.snapshot.catalog.classes[0]?.subjects[0]?.subject_id || '';
  els.teacherSelect.value = slot?.teacher_id || stateStore.snapshot.catalog.teachers[0]?.id || '';
  els.daySelect.value = slot?.day || day || 'monday';
  els.timeSelect.value = slot?.time_start || time || '09:00';
  els.roomSelect.value = slot?.room_id || stateStore.snapshot.catalog.rooms[0]?.id || '';
  els.lockedInput.checked = !!slot?.locked;
  els.notesInput.value = slot?.notes || '';
  els.colorTagInput.value = slot?.color_tag || 'blue';
  renderColorRow();
  const conflict = stateStore.snapshot.state.conflicts.find((item) => item.slot_ids?.includes(slotId));
  els.drawerConflict.textContent = conflict ? `${conflict.message}${conflict.suggestion ? ' ' + conflict.suggestion : ''}` : '';
  els.drawerConflict.classList.toggle('active', Boolean(conflict));
  els.editorDrawer.classList.add('open');
  els.drawerBackdrop.classList.add('open');
}

function closeDrawer() {
  els.editorDrawer.classList.remove('open');
  els.drawerBackdrop.classList.remove('open');
  stateStore.editingSlotId = null;
}

async function saveSlot() {
  const payload = Object.fromEntries(new FormData(els.slotForm).entries());
  payload.locked = els.lockedInput.checked;
  payload.notes = els.notesInput.value;
  payload.color_tag = els.colorTagInput.value;
  try {
    const endpoint = stateStore.editingSlotId ? `/api/slots/${stateStore.editingSlotId}` : '/api/slots';
    const method = stateStore.editingSlotId ? 'PUT' : 'POST';
    const response = await fetch(endpoint, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Save failed');
    stateStore.snapshot = data;
    closeDrawer();
    afterSnapshot();
    showToast(`${stateStore.editingSlotId ? 'Updated' : 'Created'} session - ${stateStore.snapshot.state.conflicts.length} conflicts`);
  } catch (error) {
    showToast(error.message);
  }
}

async function deleteCurrentSlot() {
  if (!stateStore.editingSlotId) return;
  const response = await fetch(`/api/slots/${stateStore.editingSlotId}`, { method: 'DELETE' });
  const data = await response.json();
  if (!response.ok) {
    showToast(data.detail || 'Delete failed');
    return;
  }
  stateStore.snapshot = data;
  closeDrawer();
  afterSnapshot();
  showToast('Session deleted');
}

async function toggleCurrentSlotLock() {
  if (!stateStore.editingSlotId) return;
  const response = await fetch(`/api/slots/${stateStore.editingSlotId}/toggle-lock`, { method: 'POST' });
  const data = await response.json();
  if (!response.ok) {
    showToast(data.detail || 'Lock update failed');
    return;
  }
  stateStore.snapshot = data;
  openDrawer(stateStore.editingSlotId);
  afterSnapshot();
  showToast('Lock updated');
}

async function moveDraggedSlot(day, time) {
  try {
    const response = await fetch(`/api/slots/${stateStore.dragSlotId}/move`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ day, time_start: time }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Move failed');
    stateStore.snapshot = data;
    afterSnapshot();
    showToast(`Moved to ${capitalize(day)} ${time} - ${data.state.conflicts.length} conflicts`);
  } catch (error) {
    showToast(error.message);
  } finally {
    stateStore.dragSlotId = null;
    clearDropTargets();
  }
}

function highlightDropTargets() {
  const slot = stateStore.snapshot.state.slots.find((item) => item.id === stateStore.dragSlotId);
  if (!slot) return;
  document.querySelectorAll('.drop-cell').forEach((cell) => {
    const valid = isValidTarget(slot, cell.dataset.day, cell.dataset.time);
    cell.classList.add(valid ? 'valid-target' : 'invalid-target');
  });
}

function clearDropTargets() {
  document.querySelectorAll('.drop-cell').forEach((cell) => cell.classList.remove('valid-target', 'invalid-target'));
}

function isValidTarget(slot, day, time) {
  const catalog = stateStore.snapshot.catalog;
  const teacher = catalog.teachers.find((item) => item.id === slot.teacher_id);
  const group = catalog.classes.find((item) => item.id === slot.class_id);
  const room = catalog.rooms.find((item) => item.id === slot.room_id);
  if (!teacher || !group || !room) return false;
  if (!teacher.availability[day].includes(time)) return false;
  if (room.capacity < group.student_count) return false;
  const others = stateStore.snapshot.state.slots.filter((item) => item.id !== slot.id);
  return !others.some((item) => (
    (item.teacher_id === slot.teacher_id && item.day === day && item.time_start === time) ||
    (item.room_id === slot.room_id && item.day === day && item.time_start === time) ||
    (item.class_id === slot.class_id && item.day === day && item.time_start === time)
  ));
}

function getFilteredSlots() {
  const slots = stateStore.snapshot.state.slots;
  if (stateStore.filterId === 'all') return slots;
  if (stateStore.viewBy === 'classes') return slots.filter((slot) => slot.class_id === stateStore.filterId);
  if (stateStore.viewBy === 'teachers') return slots.filter((slot) => slot.teacher_id === stateStore.filterId);
  return slots.filter((slot) => slot.room_id === stateStore.filterId);
}

function appendChat(role, text) {
  const entry = document.createElement('div');
  entry.className = `chat-message ${role}`;
  entry.textContent = text;
  els.chatLog.appendChild(entry);
  els.chatLog.scrollTop = els.chatLog.scrollHeight;
}

function jumpToWeek(label) {
  stateStore.selectedWeekLabel = label;
  stateStore.selectedViewMode = 'week';
  document.querySelectorAll('#viewModeTabs button').forEach((item) => item.classList.remove('active'));
  document.querySelector('#viewModeTabs button[data-mode="week"]').classList.add('active');
  render();
  showToast(`Jumped to detail calendar for ${label}`);
}

function renderChatState() {
  els.chatDrawer.classList.toggle('collapsed', stateStore.chatCollapsed);
  els.chatFabBtn.classList.toggle('hidden', !stateStore.chatCollapsed);
}

function collapseChat() {
  stateStore.chatCollapsed = true;
  renderChatState();
}

function expandChat() {
  stateStore.chatCollapsed = false;
  renderChatState();
  requestAnimationFrame(() => els.chatInput.focus());
}

function fillSelect(element, options) {
  element.innerHTML = options.map((option) => `<option value="${option.value}">${option.label}</option>`).join('');
}

function findName(kind, id) {
  const collection = stateStore.snapshot.catalog[kind];
  return collection.find((item) => item.id === id)?.name || id;
}

function formatTime(value) {
  const [hours, minutes] = value.split(':').map(Number);
  const suffix = hours >= 12 ? 'PM' : 'AM';
  const hour = hours % 12 || 12;
  return minutes === 0 ? `${hour} ${suffix}` : `${hour}:${String(minutes).padStart(2, '0')}`;
}

function formatConflictTitle(kind) {
  return kind.replaceAll('_', ' ');
}

function capitalize(value) {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

function showToast(text) {
  els.toast.textContent = text;
  els.toast.classList.add('show');
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => els.toast.classList.remove('show'), 4200);
}

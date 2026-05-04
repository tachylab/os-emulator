const API_URL = '/api/state';

async function fetchState() {
    try {
        const response = await fetch(API_URL);
        if (!response.ok) throw new Error('Network response was not ok');
        const state = await response.json();
        updateDashboard(state);
    } catch (error) {
        console.error('Error fetching state:', error);
    }
}

let currentGanttHistory = [];
let isClockPaused = false;

function updateDashboard(state) {
    document.getElementById('tick-counter').textContent = state.hardware.tick;
    if (state.kernel && state.kernel.scheduler_type) {
        document.getElementById('scheduler-type').textContent = state.kernel.scheduler_type;
    }

    document.getElementById('cpu-pc').textContent = state.hardware.cpu_pc;
    const runningPid = state.kernel.running_pcb ? state.kernel.running_pcb.pid : 'Idle';
    document.getElementById('cpu-pid').textContent = runningPid;

    document.getElementById('device-id').textContent = state.hardware.device.id;
    const deviceStatusEl = document.getElementById('device-status');
    if (state.hardware.device.idle) {
        deviceStatusEl.textContent = 'Idle';
        deviceStatusEl.className = 'status-badge idle';
    } else {
        deviceStatusEl.textContent = 'Busy';
        deviceStatusEl.className = 'status-badge busy';
    }

    renderMemory(state.hardware.memory, state.hardware.physical_pc);
    renderPcbTable(state.kernel.pcb_table);
    renderQueue('ready-queue', state.kernel.ready_queue, pcb => `PID ${pcb.pid} (PC: ${pcb.pc})`);
    renderQueue('waiting-queue', state.kernel.waiting_queue, item => `PID ${item.pcb.pid} — ${item.instruction}`);

    currentGanttHistory = state.gantt_history;
    renderGanttChart(state.gantt_history);

    isClockPaused = state.kernel.clock_paused;
    updateClockUI(isClockPaused);
}

function updateClockUI(isPaused) {
    const btn = document.getElementById('play-pause-btn');
    const icon = document.getElementById('play-pause-icon');
    const stepBtn = document.getElementById('step-btn');

    if (isPaused) {
        btn.classList.add('paused');
        icon.textContent = 'Resume';
        stepBtn.disabled = false;
        stepBtn.style.opacity = '1';
    } else {
        btn.classList.remove('paused');
        icon.textContent = 'Pause';
        stepBtn.disabled = true;
        stepBtn.style.opacity = '0.5';
    }
}

function renderMemory(memoryArray, currentPc) {
    const grid = document.getElementById('memory-grid');
    grid.innerHTML = '';

    memoryArray.forEach((val, index) => {
        const cell = document.createElement('div');
        cell.className = 'memory-cell';

        if (index === currentPc) {
            cell.classList.add('active');
        }

        if (val !== '') {
            cell.classList.add('has-data');
        }

        const addr = document.createElement('span');
        addr.className = 'addr';
        addr.textContent = index.toString().padStart(2, '0');

        const data = document.createElement('span');
        data.className = 'data';
        data.textContent = val || '··';

        cell.appendChild(addr);
        cell.appendChild(data);
        grid.appendChild(cell);
    });
}

function renderPcbTable(pcbs) {
    const tbody = document.getElementById('pcb-table-body');
    tbody.innerHTML = '';

    if (pcbs.length === 0) {
        tbody.innerHTML = '<tr><td colspan="4" style="text-align: center; color: var(--text-muted);">No active processes</td></tr>';
        return;
    }

    pcbs.forEach(pcb => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td><strong>${pcb.pid}</strong></td>
            <td><span class="status-badge ${pcb.state.toLowerCase()}">${pcb.state}</span></td>
            <td>${pcb.pc}</td>
            <td>${pcb.base_dir}</td>
        `;
        tbody.appendChild(tr);
    });
}

function renderQueue(elementId, items, textFormatter) {
    const ul = document.getElementById(elementId);
    ul.innerHTML = '';

    if (items.length === 0) {
        ul.innerHTML = '<li style="color: var(--text-muted); text-align: center; padding: 1rem; font-size: 0.8rem;">Queue Empty</li>';
        return;
    }

    items.forEach(item => {
        const li = document.createElement('li');
        li.className = 'queue-item';
        li.textContent = textFormatter(item);
        ul.appendChild(li);
    });
}

const pidColors = { 'Idle': 'var(--text-muted)' };
function getColorForPid(pid) {
    if (pidColors[pid]) return pidColors[pid];
    const hue = (Array.from(pid.toString()).reduce((a, b) => a + b.charCodeAt(0), 0) * 137) % 360;
    const color = `hsl(${hue}, 60%, 70%)`;
    pidColors[pid] = color;
    return color;
}

let lastHistoryLength = 0;
function renderGanttChart(history) {
    const container = document.getElementById('gantt-container');
    if (!history || history.length === 0) return;

    const pidsSet = new Set();
    history.forEach(entry => {
        if (entry.running !== 'Idle') pidsSet.add(entry.running);
        entry.ready.forEach(pid => pidsSet.add(pid));
        entry.waiting.forEach(pid => pidsSet.add(pid));
    });

    const sortedPids = Array.from(pidsSet).sort();
    let tableHtml = '<table class="gantt-table"><thead><tr><th>Process</th>';
    history.forEach(entry => {
        tableHtml += `<th>${entry.tick}</th>`;
    });
    tableHtml += '</tr></thead><tbody>';

    sortedPids.forEach(pid => {
        tableHtml += `<tr><td>${pid}</td>`;
        history.forEach(entry => {
            let cellContent = '';
            let cellClass = '';
            let style = '';

            if (entry.running === pid) {
                cellContent = 'RUN';
                cellClass = 'gantt-running';
                style = `color: ${getColorForPid(pid)}`;
            } else if (entry.ready.includes(pid)) {
                cellContent = 'RDY';
                cellClass = 'gantt-ready';
            } else if (entry.waiting.includes(pid)) {
                cellContent = 'WAI';
                cellClass = 'gantt-waiting';
            }

            tableHtml += `<td class="${cellClass}" style="${style}">${cellContent}</td>`;
        });
        tableHtml += '</tr>';
    });

    tableHtml += '</tbody></table>';
    container.innerHTML = tableHtml;

    if (history.length > lastHistoryLength) {
        container.scrollLeft = container.scrollWidth;
        lastHistoryLength = history.length;
    }
}

document.getElementById('play-pause-btn').addEventListener('click', async () => {
    const endpoint = isClockPaused ? '/api/clock/resume' : '/api/clock/pause';
    try {
        await fetch(endpoint, { method: 'POST' });
    } catch (e) { console.error(e); }
});

document.getElementById('step-btn').addEventListener('click', async () => {
    try {
        await fetch('/api/clock/step', { method: 'POST' });
    } catch (e) { console.error(e); }
});

document.getElementById('export-gantt-btn').addEventListener('click', () => {
    if (!currentGanttHistory || currentGanttHistory.length === 0) return;

    let txt = "Gantt\n=======\n\n";

    const pidsSet = new Set();
    currentGanttHistory.forEach(entry => {
        if (entry.running !== 'Idle') pidsSet.add(entry.running);
        entry.ready.forEach(pid => pidsSet.add(pid));
        entry.waiting.forEach(pid => pidsSet.add(pid));
    });

    const sortedPids = Array.from(pidsSet).sort();

    txt += "Proceso".padEnd(10) + "|";
    currentGanttHistory.forEach(entry => {
        txt += ` ${entry.tick.toString().padStart(2)} |`;
    });
    txt += "\n";

    txt += "-".repeat(11 + currentGanttHistory.length * 5) + "\n";

    sortedPids.forEach(pid => {
        txt += pid.toString().padEnd(10) + "|";
        currentGanttHistory.forEach(entry => {
            let symbol = "  ";
            if (entry.running === pid) symbol = "##";
            else if (entry.ready.includes(pid)) symbol = "..";
            else if (entry.waiting.includes(pid)) symbol = "WW";

            txt += ` ${symbol} |`;
        });
        txt += "\n";
    });

    const blob = new Blob([txt], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'gantt_chart.txt';
    a.click();
});

// Init
setInterval(fetchState, 500);
fetchState();

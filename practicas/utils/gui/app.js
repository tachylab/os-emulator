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

function updateDashboard(state) {
    document.getElementById('tick-counter').textContent = state.hardware.tick;
    if (state.kernel && state.kernel.scheduler_type) {
        document.getElementById('scheduler-type').textContent = state.kernel.scheduler_type;
    }

    document.getElementById('cpu-pc').textContent = state.hardware.cpu_pc;
    const runningPid = state.kernel.running_pcb ? state.kernel.running_pcb.pid : 'None';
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

    renderQueue('waiting-queue', state.kernel.waiting_queue, item => `PID ${item.pcb.pid} - Wait: ${item.instruction}`);

    currentGanttHistory = state.gantt_history;
    renderGanttChart(state.gantt_history);

    updateClockUI(state.kernel.clock_paused);
}

function updateClockUI(isPaused) {
    const btn = document.getElementById('play-pause-btn');
    const icon = document.getElementById('play-pause-icon');
    const stepBtn = document.getElementById('step-btn');

    if (isPaused) {
        btn.classList.add('paused');
        icon.textContent = 'Play';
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
        addr.textContent = index;

        const data = document.createElement('span');
        data.textContent = val || '-';

        cell.appendChild(addr);
        cell.appendChild(data);
        grid.appendChild(cell);
    });
}

function renderPcbTable(pcbs) {
    const tbody = document.getElementById('pcb-table-body');
    tbody.innerHTML = '';

    if (pcbs.length === 0) {
        tbody.innerHTML = '<tr><td colspan="4" style="text-align: center; color: var(--text-secondary);">No active processes</td></tr>';
        return;
    }

    pcbs.forEach(pcb => {
        const tr = document.createElement('tr');

        tr.innerHTML = `
            <td><strong>${pcb.pid}</strong></td>
            <td><span class="status-badge ${pcb.state.toLowerCase()}">${pcb.state}</span></td>
            <td style="font-family: monospace">${pcb.pc}</td>
            <td style="font-family: monospace">${pcb.base_dir}</td>
        `;
        tbody.appendChild(tr);
    });
}

function renderQueue(elementId, items, textFormatter) {
    const ul = document.getElementById(elementId);
    ul.innerHTML = '';

    if (items.length === 0) {
        ul.innerHTML = '<li style="color: var(--text-secondary); text-align: center; padding: 1rem;">Empty</li>';
        return;
    }

    items.forEach(item => {
        const li = document.createElement('li');
        li.className = 'queue-item';
        li.textContent = textFormatter(item);
        ul.appendChild(li);
    });
}

let lastHistoryLength = 0;
const pidColors = { 'Idle': 'rgba(255, 255, 255, 0.1)' };
function getColorForPid(pid) {
    if (pidColors[pid]) return pidColors[pid];
    const hue = Math.floor(Math.random() * 360);
    const color = `hsl(${hue}, 70%, 45%)`;
    pidColors[pid] = color;
    return color;
}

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

    let tableHtml = '<table class="gantt-table">';

    tableHtml += '<thead><tr><th>Proceso</th>';
    history.forEach(entry => {
        tableHtml += `<th>${entry.tick}</th>`;
    });
    tableHtml += '</tr></thead><tbody>';

    sortedPids.forEach(pid => {
        tableHtml += `<tr><td><strong>${pid}</strong></td>`;

        history.forEach(entry => {
            let cellContent = '';
            let cellClass = '';
            let cellStyle = '';

            if (entry.running === pid) {
                cellContent = '■';
                cellClass = 'gantt-running';
                cellStyle = `color: ${getColorForPid(pid)};`;
            } else if (entry.ready.includes(pid)) {
                cellContent = '.';
                cellClass = 'gantt-ready';
            } else if (entry.waiting.includes(pid)) {
                cellContent = 'W';
                cellClass = 'gantt-waiting';
            }

            tableHtml += `<td class="${cellClass}" style="${cellStyle}">${cellContent}</td>`;
        });

        tableHtml += '</tr>';
    });

    let maxReadySize = 0;
    history.forEach(entry => {
        if (entry.ready.length > maxReadySize) {
            maxReadySize = entry.ready.length;
        }
    });

    if (maxReadySize > 0) {
        tableHtml += `<tr class="gantt-separator"><td colspan="${history.length + 1}"></td></tr>`;

        for (let i = 0; i < maxReadySize; i++) {
            tableHtml += '<tr>';
            if (i === 0) {
                tableHtml += '<td><strong>Ready Q</strong></td>';
            } else {
                tableHtml += '<td></td>';
            }

            history.forEach(entry => {
                let content = entry.ready[i] || '';
                tableHtml += `<td>${content}</td>`;
            });
            tableHtml += '</tr>';
        }
    }

    tableHtml += '</tbody></table>';
    container.innerHTML = tableHtml;

    if (history.length > lastHistoryLength) {
        container.scrollLeft = container.scrollWidth;
        lastHistoryLength = history.length;
    }
}

setInterval(fetchState, 500);

fetchState();

let isClockPaused = false;

document.getElementById('play-pause-btn').addEventListener('click', async () => {
    const endpoint = isClockPaused ? '/api/clock/resume' : '/api/clock/pause';
    try {
        await fetch(endpoint, { method: 'POST' });
        isClockPaused = !isClockPaused;
        updateClockUI(isClockPaused);
    } catch (e) { console.error(e); }
});

document.getElementById('step-btn').addEventListener('click', async () => {
    try {
        await fetch('/api/clock/step', { method: 'POST' });
    } catch (e) { console.error(e); }
});

document.getElementById('export-gantt-btn').addEventListener('click', () => {
    if (!currentGanttHistory || currentGanttHistory.length === 0) return;

    let txt = "Gantt Chart Export\n===================\n\n";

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
        txt += pid.padEnd(10) + "|";
        currentGanttHistory.forEach(entry => {
            let symbol = "  ";
            if (entry.running === pid) symbol = "##";
            else if (entry.ready.includes(pid)) symbol = "..";
            else if (entry.waiting.includes(pid)) symbol = "WW";

            txt += ` ${symbol} |`;
        });
        txt += "\n";
    });

    let maxReadySize = 0;
    currentGanttHistory.forEach(entry => {
        if (entry.ready.length > maxReadySize) {
            maxReadySize = entry.ready.length;
        }
    });

    if (maxReadySize > 0) {
        txt += "-".repeat(11 + currentGanttHistory.length * 5) + "\n";
        for (let i = 0; i < maxReadySize; i++) {
            txt += (i === 0 ? "Ready Q" : "").padEnd(10) + "|";
            currentGanttHistory.forEach(entry => {
                let content = entry.ready[i] || "";
                txt += ` ${content.substring(0, 2).padStart(2)} |`;
            });
            txt += "\n";
        }
    }

    const blob = new Blob([txt], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'gantt_chart.txt';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
});

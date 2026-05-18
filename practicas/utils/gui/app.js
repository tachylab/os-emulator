const API_URL = '/api/state';

const SCHEDULER_MAPPING = {
    'FCFSScheduler': 'FCFS',
    'NonPreemptivePriorityScheduler': 'Priority',
    'PreemptivePriorityScheduler': 'PreemptivePriority',
    'RoundRobin': 'RoundRobin'
};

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

function applyVersionConstraints(version) {
    const constraints = [
        { id: 'pcb-table-card', min: 2 },
        { id: 'waiting-queue-wrapper', min: 2 },
        { id: 'device-card', min: 2 },
        { id: 'stats-card', min: 3 },
        { id: 'console-col', min: 3 },
        { id: 'gantt-card', min: 3 },
        { id: 'scheduler-selector', min: 3, isControl: true },
        { id: 'play-pause-btn', min: 3, isControl: true },
        { id: 'step-btn', min: 3, isControl: true }
    ];

    constraints.forEach(c => {
        const el = document.getElementById(c.id);
        if (!el) return;

        if (version < c.min) {
            if (c.isControl) {
                el.disabled = true;
                el.title = `Requires Kernel v${c.min}+`;
                el.style.opacity = '0.3';
            } else {
                if (!el.querySelector('.version-overlay')) {
                    const overlay = document.createElement('div');
                    overlay.className = 'version-overlay';
                    overlay.innerHTML = `Requires Kernel v${c.min}+`;
                    el.appendChild(overlay);
                }
            }
        } else {
            if (c.isControl) {
                if (el.title.startsWith('Requires')) el.title = '';
            } else {
                const overlay = el.querySelector('.version-overlay');
                if (overlay) overlay.remove();
            }
        }
    });
}

function updateDashboard(state) {
    if (state.kernel && state.kernel.version) {
        applyVersionConstraints(state.kernel.version);
    }
    document.getElementById('tick-counter').textContent = state.hardware.tick;
    if (state.kernel && state.kernel.scheduler_type) {
        const type = state.kernel.scheduler_type;
        document.getElementById('scheduler-type').textContent = type;

        const selector = document.getElementById('scheduler-selector');
        const mappedValue = SCHEDULER_MAPPING[type] || type.replace('Scheduler', '');
        if (selector.value !== mappedValue && Array.from(selector.options).some(o => o.value === mappedValue)) {
            selector.value = mappedValue;
        }

        const quantumWrapper = document.getElementById('quantum-control-wrapper');
        const quantumInput = document.getElementById('quantum-input');
        if (mappedValue === 'RoundRobin') {
            if (quantumWrapper) quantumWrapper.style.display = 'flex';
            if (quantumInput && state.hardware && state.hardware.quantum !== undefined) {
                if (document.activeElement !== quantumInput) {
                    quantumInput.value = state.hardware.quantum;
                }
            }
        } else {
            if (quantumWrapper) quantumWrapper.style.display = 'none';
        }
    }

    document.getElementById('cpu-pc').textContent = state.hardware.cpu_pc;
    const runningPid = state.kernel.running_pcb ? state.kernel.running_pcb.pid : 'Idle';
    document.getElementById('cpu-pid').textContent = runningPid;

    document.getElementById('mmu-logical').textContent = state.hardware.cpu_pc;
    document.getElementById('mmu-base').textContent = state.hardware.mmu_base;
    document.getElementById('mmu-physical').textContent = state.hardware.physical_pc;

    document.getElementById('device-id').textContent = state.hardware.device.id;
    const deviceStatusEl = document.getElementById('device-status');
    if (state.hardware.device.idle) {
        deviceStatusEl.textContent = 'Idle';
        deviceStatusEl.className = 'status-badge idle';
    } else {
        deviceStatusEl.textContent = 'Busy';
        deviceStatusEl.className = 'status-badge busy';
    }

    renderMemory(state.hardware.memory, state.hardware.physical_pc, state.hardware.memory_map);
    renderPcbTable(state.kernel.pcb_table);
    renderQueue('ready-queue', state.kernel.ready_queue, pcb => `PID ${pcb.pid} (PC: ${pcb.pc})`);
    renderQueue('waiting-queue', state.kernel.waiting_queue, item => `PID ${item.pcb.pid} — ${item.instruction}`);

    currentGanttHistory = state.gantt_history;
    renderGanttChart(state.gantt_history);

    const stats = calculateStats(state.gantt_history);
    renderStatsTable(stats);

    isClockPaused = state.kernel.clock_paused;
    updateClockUI(isClockPaused);

    if (state.kernel.console_output) {
        updateConsoleOutput('console-output', state.kernel.console_output);
    }
    if (state.kernel.system_logs) {
        updateConsoleOutput('logs-output', state.kernel.system_logs);
    }

    const consolePrompt = document.querySelector('#console-view .prompt');
    const consoleInput = document.getElementById('console-input');

    if (consolePrompt && consoleInput && state.kernel) {
        if (state.kernel.input_mode) {
            consolePrompt.textContent = `${state.kernel.current_file || 'program'} >`;
            consoleInput.placeholder = "Type instruction (e.g. CPU 2) or 'END'...";
            consolePrompt.style.color = "var(--accent)";
        } else {
            consolePrompt.textContent = "G01-DOS:\\>";
            consoleInput.placeholder = "Type command...";
            consolePrompt.style.color = "";
        }
    }

    const cpuIsIdle = !state.hardware.cpu || state.hardware.cpu.pid === -1;
    const readyIsEmpty = !state.kernel.ready_queue || state.kernel.ready_queue.length === 0;
    const waitingIsEmpty = !state.kernel.waiting_queue || state.kernel.waiting_queue.length === 0;

    const isActuallyIdle = cpuIsIdle && readyIsEmpty && waitingIsEmpty;

    const idleTag = document.getElementById('idle-tag');
    if (idleTag) {
        idleTag.style.display = isActuallyIdle ? 'inline-block' : 'none';
    }
}

let terminalState = {
    'console-output': [],
    'logs-output': []
};

function updateConsoleOutput(elementId, lines) {
    if (!lines) return;

    let currentLinesRef = terminalState[elementId];
    if (!currentLinesRef) {
        currentLinesRef = [];
        terminalState[elementId] = currentLinesRef;
    }

    if (lines.length === 0) {
        if (currentLinesRef.length > 0) {
            document.getElementById(elementId).innerHTML = '';
            terminalState[elementId] = [];
        }
        return;
    }

    let changed = false;
    if (lines.length !== currentLinesRef.length) {
        changed = true;
    } else {
        for (let i = 0; i < lines.length; i++) {
            if (lines[i] !== currentLinesRef[i]) {
                changed = true;
                break;
            }
        }
    }

    if (!changed) return;
    terminalState[elementId] = [...lines];

    const consoleEl = document.getElementById(elementId);
    if (!consoleEl) return;

    const isScrolledToBottom = consoleEl.scrollHeight - consoleEl.scrollTop <= consoleEl.clientHeight + 20;
    const currentScrollTop = consoleEl.scrollTop;

    consoleEl.innerHTML = '';
    lines.forEach(line => {
        const div = document.createElement('div');

        if (line.includes('[OK]') || line.includes('success')) div.style.color = 'var(--success)';
        else if (line.includes('[ERROR]') || line.includes('fail')) div.style.color = 'var(--danger)';
        else if (line.includes('G01-DOS') || line.includes('BIOS')) div.style.color = 'var(--accent)';
        else if (line.includes('[WARN]') || line.includes('warning')) div.style.color = 'var(--warning)';

        div.textContent = line;
        consoleEl.appendChild(div);
    });

    if (isScrolledToBottom) {
        consoleEl.scrollTop = consoleEl.scrollHeight;
    } else {
        consoleEl.scrollTop = currentScrollTop;
    }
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

function renderMemory(memoryArray, currentPc, memoryMap) {
    const grid = document.getElementById('memory-grid');
    grid.innerHTML = '';

    if (!memoryArray || memoryArray.length === 0) return;

    const blocks = [];
    let currentStart = 0;
    let currentOwner = memoryMap[0];

    for (let i = 1; i <= memoryArray.length; i++) {
        const owner = i < memoryArray.length ? memoryMap[i] : undefined;
        if (i === memoryArray.length || owner !== currentOwner) {
            blocks.push({
                start: currentStart,
                end: i,
                owner: currentOwner,
                size: i - currentStart,
                hasPc: (currentPc >= currentStart && currentPc < i)
            });
            currentStart = i;
            currentOwner = owner;
        }
    }

    blocks.forEach((b, index) => {
        const blockEl = document.createElement('div');
        blockEl.className = 'memory-block';
        if (b.owner === undefined || b.owner === null) blockEl.classList.add('free');
        if (b.hasPc) blockEl.classList.add('active');

        const baseHeight = 40;
        const extraHeight = Math.min(b.size * 10, 200);
        blockEl.style.height = `${baseHeight + extraHeight}px`;

        const label = document.createElement('div');
        label.className = 'block-label';

        if (b.owner !== undefined && b.owner !== null) {
            label.innerHTML = `<strong>PROCESS ${b.owner}</strong><br><small>${b.size} Cells</small>`;
            label.style.color = getColorForPid(b.owner);
        } else {
            label.innerHTML = `<span class="free-text">${b.size} Cells Free</span>`;
        }

        const addrStart = document.createElement('span');
        addrStart.className = 'block-addr start';
        addrStart.textContent = `${b.start}`;

        blockEl.appendChild(addrStart);
        blockEl.appendChild(label);

        if (b.hasPc) {
            const pcMarker = document.createElement('div');
            pcMarker.className = 'pc-marker';
            pcMarker.textContent = '➤ PC';
            blockEl.appendChild(pcMarker);
        }

        if (index === blocks.length - 1) {
            const addrEnd = document.createElement('span');
            addrEnd.className = 'block-addr end';
            addrEnd.textContent = `${b.end}`;
            blockEl.appendChild(addrEnd);
        }

        grid.appendChild(blockEl);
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

function calculateStats(history) {
    if (!history || history.length === 0) return [];

    const statsMap = {}; // pid -> { arrival, lastSeen, waitingTicks }

    history.forEach(entry => {
        const tick = entry.tick;
        const activeInTick = new Set();

        if (entry.running !== 'Idle') activeInTick.add(entry.running);
        entry.ready.forEach(pid => {
            activeInTick.add(pid);
            if (!statsMap[pid]) statsMap[pid] = { arrival: tick, lastSeen: tick, waitingTicks: 0 };
            statsMap[pid].waitingTicks++;
        });
        entry.waiting.forEach(pid => activeInTick.add(pid));

        if (entry.running !== 'Idle' && !statsMap[entry.running]) {
            statsMap[entry.running] = { arrival: tick, lastSeen: tick, waitingTicks: 0 };
        }
        entry.waiting.forEach(pid => {
            if (!statsMap[pid]) statsMap[pid] = { arrival: tick, lastSeen: tick, waitingTicks: 0 };
        });

        activeInTick.forEach(pid => {
            if (statsMap[pid]) statsMap[pid].lastSeen = tick;
        });
    });

    const stats = Object.keys(statsMap).map(pid => {
        const s = statsMap[pid];
        const finish = s.lastSeen + 1;
        const t = finish - s.arrival;
        const w = s.waitingTicks;
        return { pid, arrival: s.arrival, finish, t, w };
    });

    return stats.sort((a, b) => parseInt(a.pid) - parseInt(b.pid));
}

function renderStatsTable(stats) {
    const tbody = document.getElementById('stats-table-body');
    const tfoot = document.getElementById('stats-table-footer');
    tbody.innerHTML = '';
    tfoot.innerHTML = '';

    if (stats.length === 0) {
        tbody.innerHTML = '<tr><td colspan="5" style="text-align: center; color: var(--text-muted);">No stats available</td></tr>';
        return;
    }

    let totalT = 0;
    let totalW = 0;

    stats.forEach(s => {
        totalT += s.t;
        totalW += s.w;
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td><strong>${s.pid}</strong></td>
            <td>${s.arrival}</td>
            <td>${s.finish}</td>
            <td class="accent">${s.t}</td>
            <td>${s.w}</td>
        `;
        tbody.appendChild(tr);
    });

    const avgT = (totalT / stats.length).toFixed(2);
    const avgW = (totalW / stats.length).toFixed(2);

    tfoot.innerHTML = `
        <tr class="footer-row">
            <td colspan="3" style="text-align: right; color: var(--text-muted);">AVERAGE:</td>
            <td class="accent"><strong>${avgT}</strong></td>
            <td><strong>${avgW}</strong></td>
        </tr>
    `;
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
    if (!history || history.length === 0) {
        container.innerHTML = '';
        lastHistoryLength = 0;
        return;
    }

    const MAX_TICKS = 100;
    const renderHistory = history.length > MAX_TICKS ? history.slice(history.length - MAX_TICKS) : history;

    const pidsSet = new Set();
    renderHistory.forEach(entry => {
        if (entry.running !== 'Idle') pidsSet.add(entry.running);
        entry.ready.forEach(pid => pidsSet.add(pid));
        entry.waiting.forEach(pid => pidsSet.add(pid));
    });

    const sortedPids = Array.from(pidsSet).sort((a, b) => parseInt(a) - parseInt(b));
    let tableHtml = '<table class="gantt-table"><thead><tr><th>Process</th>';
    renderHistory.forEach(entry => {
        tableHtml += `<th>${entry.tick}</th>`;
    });
    tableHtml += '</tr></thead><tbody>';

    sortedPids.forEach(pid => {
        tableHtml += `<tr><td>${pid}</td>`;
        renderHistory.forEach(entry => {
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

    tableHtml += '<tr class="gantt-separator"><td colspan="' + (renderHistory.length + 1) + '"></td></tr>';

    tableHtml += '<tr><td><strong>READY</strong></td>';
    renderHistory.forEach(entry => {
        tableHtml += `<td class="gantt-queue-cell">[${entry.ready.join(',')}]</td>`;
    });
    tableHtml += '</tr>';

    tableHtml += '<tr><td><strong>WAITING</strong></td>';
    renderHistory.forEach(entry => {
        tableHtml += `<td class="gantt-queue-cell">[${entry.waiting.join(',')}]</td>`;
    });
    tableHtml += '</tr>';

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

    const title = document.querySelector('.brand h1').textContent;
    const scheduler = document.getElementById('scheduler-type').textContent;

    let txt = `${title}\n`;
    txt += `Scheduler: ${scheduler}\n`;
    txt += "=".repeat(Math.max(title.length, scheduler.length + 14)) + "\n\n";

    txt += "Gantt\n=======\n\n";

    const pidsSet = new Set();
    currentGanttHistory.forEach(entry => {
        if (entry.running !== 'Idle') pidsSet.add(entry.running);
        entry.ready.forEach(pid => pidsSet.add(pid));
        entry.waiting.forEach(pid => pidsSet.add(pid));
    });

    const sortedPids = Array.from(pidsSet).sort((a, b) => parseInt(a) - parseInt(b));

    txt += "Process".padEnd(10) + "|";
    currentGanttHistory.forEach(entry => {
        txt += ` ${entry.tick.toString().padStart(5)} |`;
    });
    txt += "\n";

    txt += "-".repeat(11 + currentGanttHistory.length * 8) + "\n";

    sortedPids.forEach(pid => {
        txt += pid.toString().padEnd(10) + "|";
        currentGanttHistory.forEach(entry => {
            let symbol = "  ";
            if (entry.running === pid) symbol = "##";
            else if (entry.ready.includes(pid)) symbol = "..";
            else if (entry.waiting.includes(pid)) symbol = "WW";

            txt += ` ${symbol.padStart(5)} |`;
        });
        txt += "\n";
    });

    txt += "-".repeat(11 + currentGanttHistory.length * 8) + "\n";

    txt += "READY".padEnd(10) + "|";
    currentGanttHistory.forEach(entry => {
        txt += ` ${('[' + entry.ready.join(',') + ']').padEnd(5)} |`;
    });
    txt += "\n";

    txt += "WAITING".padEnd(10) + "|";
    currentGanttHistory.forEach(entry => {
        txt += ` ${('[' + entry.waiting.join(',') + ']').padEnd(5)} |`;
    });
    txt += "\n";

    txt += "\n\nEstadísticas\n==========\n\n";
    txt += "PID".padEnd(5) + " | " + "Llegada".padEnd(8) + " | " + "Finalización".padEnd(8) + " | " + "T".padEnd(5) + " | " + "W".padEnd(5) + "\n";
    txt += "-".repeat(45) + "\n";

    const stats = calculateStats(currentGanttHistory);
    let totalT = 0;
    let totalW = 0;

    stats.forEach(s => {
        totalT += s.t;
        totalW += s.w;
        txt += s.pid.toString().padEnd(5) + " | " +
            s.arrival.toString().padEnd(8) + " | " +
            s.finish.toString().padEnd(8) + " | " +
            s.t.toString().padEnd(5) + " | " +
            s.w.toString().padEnd(5) + "\n";
    });

    txt += "-".repeat(45) + "\n";
    const avgT = (totalT / stats.length).toFixed(2);
    const avgW = (totalW / stats.length).toFixed(2);
    txt += "AVG".padEnd(5) + " | " + "".padEnd(8) + " | " + "".padEnd(8) + " | " + avgT.padEnd(5) + " | " + avgW.padEnd(5) + "\n";

    const blob = new Blob([txt], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'gantt.txt';
    a.click();
});

let commandHistory = [];
let historyIndex = -1;

document.getElementById('console-input').addEventListener('keydown', async (e) => {
    const input = e.target;

    if (e.key === 'Enter') {
        const command = input.value.trim();
        if (command) {
            if (commandHistory.length === 0 || commandHistory[commandHistory.length - 1] !== command) {
                commandHistory.push(command);
                if (commandHistory.length > 3) commandHistory.shift();
            }
            historyIndex = commandHistory.length;

            try {
                await fetch('/api/console/command', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ command })
                });
                input.value = '';
            } catch (err) {
                console.error('Error sending command:', err);
            }
        }
    } else if (e.key === 'ArrowUp') {
        if (historyIndex > 0) {
            historyIndex--;
            input.value = commandHistory[historyIndex];
            setTimeout(() => input.setSelectionRange(input.value.length, input.value.length), 0);
        }
        e.preventDefault();
    } else if (e.key === 'ArrowDown') {
        if (historyIndex < commandHistory.length - 1) {
            historyIndex++;
            input.value = commandHistory[historyIndex];
        } else {
            historyIndex = commandHistory.length;
            input.value = '';
        }
        e.preventDefault();
    }
});

document.getElementById('scheduler-selector').addEventListener('change', async (e) => {
    const type = e.target.value;
    const quantumInput = document.getElementById('quantum-input');
    const quantum = quantumInput ? parseInt(quantumInput.value, 10) || 3 : 3;

    const quantumWrapper = document.getElementById('quantum-control-wrapper');
    if (type === 'RoundRobin') {
        if (quantumWrapper) quantumWrapper.style.display = 'flex';
    } else {
        if (quantumWrapper) quantumWrapper.style.display = 'none';
    }

    try {
        await fetch('/api/kernel/scheduler', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ type, quantum })
        });
    } catch (err) {
        console.error('Error changing scheduler:', err);
    }
});

const quantumInput = document.getElementById('quantum-input');
if (quantumInput) {
    quantumInput.addEventListener('change', async (e) => {
        const selector = document.getElementById('scheduler-selector');
        const type = selector ? selector.value : 'RoundRobin';
        const quantum = parseInt(e.target.value, 10) || 3;
        try {
            await fetch('/api/kernel/scheduler', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ type, quantum })
            });
        } catch (err) {
            console.error('Error changing quantum:', err);
        }
    });
}

document.querySelectorAll('.console-tab').forEach(tab => {
    tab.addEventListener('click', (e) => {
        document.querySelectorAll('.console-tab').forEach(t => t.classList.remove('active'));
        document.querySelectorAll('.console-pane').forEach(p => {
            p.style.display = 'none';
            p.classList.remove('active');
        });

        const targetId = e.target.getAttribute('data-target');
        e.target.classList.add('active');
        const pane = document.getElementById(targetId);
        if (pane) {
            pane.style.display = 'flex';
            pane.classList.add('active');

            const output = pane.querySelector('.console-output');
            if (output) output.scrollTop = output.scrollHeight;
        }
    });
});

async function startBootSequence(state) {
    if (!state) return;

    const overlay = document.getElementById('boot-overlay');
    const logs = document.getElementById('boot-logs');

    const version = state.kernel.version || 3;
    const ramSize = state.hardware.memory ? state.hardware.memory.length : 0;
    const deviceId = state.hardware.device ? state.hardware.device.id : "Unknown";

    const lines = [
        `G01-DOS [v01.0${version}]`,
        "Copyright (C) 2026 Grupo 01 - UNQ.",
        "",
        "CPU: VNA-Compatible Processor... OK",
        `RAM: ${ramSize} Cells... OK`,
        `I/O: ${deviceId} Controller Found`,
        "STORAGE: 1 Virtual Disk Drive Detected",
        "",
        "Booting Kernel...",
        "System Ready.",
    ];

    for (const line of lines) {
        const div = document.createElement('div');
        div.className = 'boot-line';
        div.textContent = line ? `> ${line}` : "";
        logs.appendChild(div);
        logs.scrollTop = logs.scrollHeight;
        await new Promise(r => setTimeout(r, 100 + Math.random() * 150));
    }

    await new Promise(r => setTimeout(r, 800));
    overlay.style.transition = 'opacity 0.8s ease-out';
    overlay.style.opacity = '0';
    setTimeout(() => overlay.remove(), 800);
}

let bootStarted = false;
async function initApp() {
    try {
        const response = await fetch(API_URL);
        const state = await response.json();
        updateDashboard(state);

        if (!bootStarted) {
            bootStarted = true;
            await startBootSequence(state);
        }
    } catch (e) {
        console.error("Boot failed to fetch initial state:", e);
        startBootSequence({ kernel: { version: 3 }, hardware: { memory: { length: 25 }, device: { id: "Printer" } } });
    }

    setInterval(fetchState, 500);
}

initApp();

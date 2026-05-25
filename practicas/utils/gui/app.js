
const API = {
    URLS: {
        STATE: '/api/state',
        PAUSE: '/api/clock/pause',
        RESUME: '/api/clock/resume',
        STEP: '/api/clock/step',
        COMMAND: '/api/console/command',
        SCHEDULER: '/api/kernel/scheduler'
    },

    async fetchState() {
        const response = await fetch(this.URLS.STATE);
        if (!response.ok) throw new Error('Failed to fetch system state');
        return response.json();
    },

    async pauseClock() {
        return fetch(this.URLS.PAUSE, { method: 'POST' });
    },

    async resumeClock() {
        return fetch(this.URLS.RESUME, { method: 'POST' });
    },

    async stepClock() {
        return fetch(this.URLS.STEP, { method: 'POST' });
    },

    async sendCommand(command) {
        return fetch(this.URLS.COMMAND, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ command })
        });
    },

    async changeScheduler(type, quantum) {
        return fetch(this.URLS.SCHEDULER, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ type, quantum })
        });
    }
};

const SCHEDULER_MAPPING = {
    'FCFSScheduler': 'FCFS',
    'NonPreemptivePriorityScheduler': 'Priority',
    'PreemptivePriorityScheduler': 'PreemptivePriority',
    'RoundRobin': 'RoundRobin'
};

const VERSION_CONSTRAINTS = [
    { id: 'pcb-table-card', min: 2 },
    { id: 'waiting-queue-wrapper', min: 2 },
    { id: 'device-card', min: 2 },
    { id: 'stats-card', min: 3 },
    { id: 'console-col', min: 3 },
    { id: 'gantt-card', min: 3 },
    { id: 'scheduler-selector', min: 3, isControl: true },
    { id: 'play-pause-btn', min: 3, isControl: true },
    { id: 'step-btn', min: 3, isControl: true },
    { id: 'memory-tab-blocks', min: 3, isControl: true }
];

const ColorPalette = {
    pidColors: { 'Idle': 'var(--text-muted)' },

    getColorForPid(pid) {
        if (this.pidColors[pid]) return this.pidColors[pid];
        const hue = (Array.from(pid.toString()).reduce((sum, char) => sum + char.charCodeAt(0), 0) * 137) % 360;
        const color = `hsl(${hue}, 60%, 70%)`;
        this.pidColors[pid] = color;
        return color;
    }
};

class SimulatorApp {
    constructor() {
        this.state = null;
        this.bootStarted = false;
        this.lastHistoryLength = 0;
        this.commandHistory = [];
        this.historyIndex = -1;
        this.terminalState = {
            'console-output': [],
            'logs-output': []
        };
        this.activeMemoryView = 'blocks';
        this.memoryTabManuallySwitched = false;

        this.dom = {};
    }

    init() {
        this.cacheDOMElements();
        this.bindEvents();
        this.startUpdateLoop();
    }

    cacheDOMElements() {
        const ids = [
            'tick-counter', 'scheduler-type', 'scheduler-selector', 'quantum-control-wrapper',
            'quantum-input', 'cpu-pc', 'cpu-pid', 'mmu-logical', 'mmu-base', 'mmu-physical',
            'device-id', 'device-status', 'memory-grid', 'memory-cells-grid', 'pcb-table-body',
            'ready-queue', 'waiting-queue', 'gantt-container', 'stats-table-body', 'stats-table-footer',
            'console-output', 'logs-output', 'console-input', 'idle-tag', 'play-pause-btn',
            'play-pause-icon', 'step-btn', 'export-gantt-btn', 'boot-overlay', 'boot-logs'
        ];

        ids.forEach(id => {
            this.dom[id] = document.getElementById(id);
        });

        this.dom.consolePrompt = document.querySelector('#console-view .prompt');
        this.dom.consoleTabs = document.querySelectorAll('.console-tab');
        this.dom.consolePanes = document.querySelectorAll('.console-pane');
        this.dom.brandTitle = document.querySelector('.brand h1');
        this.dom.memoryTabs = document.querySelectorAll('.memory-tab');
    }

    bindEvents() {
        if (this.dom['play-pause-btn']) {
            this.dom['play-pause-btn'].addEventListener('click', () => this.toggleSimulation());
        }
        if (this.dom['step-btn']) {
            this.dom['step-btn'].addEventListener('click', () => this.stepTick());
        }

        if (this.dom['export-gantt-btn']) {
            this.dom['export-gantt-btn'].addEventListener('click', () => this.exportGanttText());
        }

        if (this.dom['console-input']) {
            this.dom['console-input'].addEventListener('keydown', (e) => this.handleConsoleKeydown(e));
        }

        if (this.dom['scheduler-selector']) {
            this.dom['scheduler-selector'].addEventListener('change', (e) => this.handleSchedulerChange(e));
        }
        if (this.dom['quantum-input']) {
            this.dom['quantum-input'].addEventListener('change', (e) => this.handleQuantumChange(e));
        }

        this.dom.consoleTabs.forEach(tab => {
            tab.addEventListener('click', (e) => this.handleTabSwitch(e));
        });

        this.dom.memoryTabs.forEach(tab => {
            tab.addEventListener('click', (e) => this.handleMemoryTabSwitch(e));
        });
    }

    async toggleSimulation() {
        const isClockPaused = this.state?.kernel?.clock_paused;
        try {
            if (isClockPaused) {
                await API.resumeClock();
            } else {
                await API.pauseClock();
            }
        } catch (e) {
            console.error('Error toggling simulation:', e);
        }
    }

    async stepTick() {
        try {
            await API.stepClock();
        } catch (e) {
            console.error('Error stepping simulation:', e);
        }
    }

    async handleConsoleKeydown(e) {
        const input = e.target;

        if (e.key === 'Enter') {
            const command = input.value.trim();
            if (command) {
                if (this.commandHistory.length === 0 || this.commandHistory[this.commandHistory.length - 1] !== command) {
                    this.commandHistory.push(command);
                    if (this.commandHistory.length > 3) this.commandHistory.shift();
                }
                this.historyIndex = this.commandHistory.length;

                try {
                    await API.sendCommand(command);
                    input.value = '';
                } catch (err) {
                    console.error('Error sending command:', err);
                }
            }
        } else if (e.key === 'ArrowUp') {
            if (this.historyIndex > 0) {
                this.historyIndex--;
                input.value = this.commandHistory[this.historyIndex];
                setTimeout(() => input.setSelectionRange(input.value.length, input.value.length), 0);
            }
            e.preventDefault();
        } else if (e.key === 'ArrowDown') {
            if (this.historyIndex < this.commandHistory.length - 1) {
                this.historyIndex++;
                input.value = this.commandHistory[this.historyIndex];
            } else {
                this.historyIndex = this.commandHistory.length;
                input.value = '';
            }
            e.preventDefault();
        }
    }

    async handleSchedulerChange(e) {
        const type = e.target.value;
        const quantum = this.dom['quantum-input'] ? parseInt(this.dom['quantum-input'].value, 10) || 3 : 3;

        this.toggleQuantumWrapper(type === 'RoundRobin');

        try {
            await API.changeScheduler(type, quantum);
        } catch (err) {
            console.error('Error changing scheduler:', err);
        }
    }

    async handleQuantumChange(e) {
        const type = this.dom['scheduler-selector'] ? this.dom['scheduler-selector'].value : 'RoundRobin';
        const quantum = parseInt(e.target.value, 10) || 3;
        try {
            await API.changeScheduler(type, quantum);
        } catch (err) {
            console.error('Error changing quantum:', err);
        }
    }

    handleTabSwitch(e) {
        this.dom.consoleTabs.forEach(t => t.classList.remove('active'));
        this.dom.consolePanes.forEach(p => {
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
    }

    setMemoryView(view) {
        this.activeMemoryView = view;

        this.dom.memoryTabs.forEach(t => {
            if (t.getAttribute('data-view') === view) {
                t.classList.add('active');
            } else {
                t.classList.remove('active');
            }
        });

        if (view === 'blocks') {
            if (this.dom['memory-grid']) this.dom['memory-grid'].style.display = 'flex';
            if (this.dom['memory-cells-grid']) this.dom['memory-cells-grid'].style.display = 'none';
        } else {
            if (this.dom['memory-grid']) this.dom['memory-grid'].style.display = 'none';
            if (this.dom['memory-cells-grid']) this.dom['memory-cells-grid'].style.display = 'grid';
        }
    }

    handleMemoryTabSwitch(e) {
        this.memoryTabManuallySwitched = true;
        const view = e.target.getAttribute('data-view');
        this.setMemoryView(view);

        if (this.state && this.state.hardware) {
            this.renderMemory(this.state.hardware.memory, this.state.hardware.physical_pc, this.state.hardware.memory_map);
        }
    }

    toggleQuantumWrapper(show) {
        if (this.dom['quantum-control-wrapper']) {
            this.dom['quantum-control-wrapper'].style.display = show ? 'flex' : 'none';
        }
    }

    startUpdateLoop() {
        this.fetchAndUpdate();
        setInterval(() => this.fetchAndUpdate(), 500);
    }

    async fetchAndUpdate() {
        try {
            const state = await API.fetchState();
            this.state = state;
            this.updateDashboard(state);

            if (!this.bootStarted) {
                this.bootStarted = true;
                await this.startBootSequence(state);
            }
        } catch (e) {
            console.error('Error updating state:', e);
            if (!this.bootStarted) {
                this.bootStarted = true;
                this.startBootSequence({ kernel: { version: 3 }, hardware: { memory: { length: 25 }, device: { id: "Printer" } } });
            }
        }
    }

    updateDashboard(state) {
        if (state.kernel && state.kernel.version) {
            this.applyVersionConstraints(state.kernel.version);
        }

        if (this.dom['tick-counter']) {
            this.dom['tick-counter'].textContent = state.hardware.tick;
        }

        if (state.kernel && state.kernel.scheduler_type) {
            const type = state.kernel.scheduler_type;
            if (this.dom['scheduler-type']) {
                this.dom['scheduler-type'].textContent = type;
            }

            const mappedValue = SCHEDULER_MAPPING[type] || type.replace('Scheduler', '');
            if (this.dom['scheduler-selector'] && this.dom['scheduler-selector'].value !== mappedValue) {
                if (Array.from(this.dom['scheduler-selector'].options).some(o => o.value === mappedValue)) {
                    this.dom['scheduler-selector'].value = mappedValue;
                }
            }

            this.toggleQuantumWrapper(mappedValue === 'RoundRobin');
            if (mappedValue === 'RoundRobin' && this.dom['quantum-input']) {
                if (document.activeElement !== this.dom['quantum-input'] && state.hardware.quantum !== undefined) {
                    this.dom['quantum-input'].value = state.hardware.quantum;
                }
            }
        }

        if (this.dom['cpu-pc']) this.dom['cpu-pc'].textContent = state.hardware.cpu_pc;

        const runningPid = state.kernel.running_pcb ? state.kernel.running_pcb.pid : 'Idle';
        if (this.dom['cpu-pid']) this.dom['cpu-pid'].textContent = runningPid;

        if (this.dom['mmu-logical']) this.dom['mmu-logical'].textContent = state.hardware.cpu_pc;
        if (this.dom['mmu-base']) this.dom['mmu-base'].textContent = state.hardware.mmu_base;
        if (this.dom['mmu-physical']) this.dom['mmu-physical'].textContent = state.hardware.physical_pc;

        if (this.dom['device-id']) this.dom['device-id'].textContent = state.hardware.device.id;
        if (this.dom['device-status']) {
            if (state.hardware.device.idle) {
                this.dom['device-status'].textContent = 'Idle';
                this.dom['device-status'].className = 'status-badge idle';
            } else {
                this.dom['device-status'].textContent = 'Busy';
                this.dom['device-status'].className = 'status-badge busy';
            }
        }

        this.renderMemory(state.hardware.memory, state.hardware.physical_pc, state.hardware.memory_map);

        this.renderPcbTable(state.kernel.pcb_table);
        this.renderQueue('ready-queue', state.kernel.ready_queue, pcb => `PID ${pcb.pid} (PC: ${pcb.pc})`);
        this.renderQueue('waiting-queue', state.kernel.waiting_queue, item => `PID ${item.pcb.pid} — ${item.instruction}`);

        this.renderGanttChart(state.gantt_history);
        const stats = this.calculateStats(state.gantt_history);
        this.renderStatsTable(stats);

        this.updateClockUI(state.kernel.clock_paused);

        if (state.kernel.console_output) {
            this.updateConsoleOutput('console-output', state.kernel.console_output);
        }
        if (state.kernel.system_logs) {
            this.updateConsoleOutput('logs-output', state.kernel.system_logs);
        }

        if (this.dom.consolePrompt && this.dom['console-input'] && state.kernel) {
            if (state.kernel.input_mode) {
                this.dom.consolePrompt.textContent = `${state.kernel.current_file || 'program'} >`;
                this.dom['console-input'].placeholder = "Type instruction (e.g. CPU 2) or 'END'...";
                this.dom.consolePrompt.style.color = "var(--accent)";
            } else {
                this.dom.consolePrompt.textContent = "G01-DOS:\\>";
                this.dom['console-input'].placeholder = "Type command...";
                this.dom.consolePrompt.style.color = "";
            }
        }

        const cpuIsIdle = !state.hardware.cpu || state.hardware.cpu.pid === -1;
        const readyIsEmpty = !state.kernel.ready_queue || state.kernel.ready_queue.length === 0;
        const waitingIsEmpty = !state.kernel.waiting_queue || state.kernel.waiting_queue.length === 0;
        const isActuallyIdle = cpuIsIdle && readyIsEmpty && waitingIsEmpty;

        if (this.dom['idle-tag']) {
            this.dom['idle-tag'].style.display = isActuallyIdle ? 'inline-block' : 'none';
        }
    }

    applyVersionConstraints(version) {
        if (!this.memoryTabManuallySwitched) {
            const defaultView = version < 3 ? 'cells' : 'blocks';
            if (this.activeMemoryView !== defaultView) {
                this.setMemoryView(defaultView);
            }
        }

        VERSION_CONSTRAINTS.forEach(c => {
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

    updateClockUI(isPaused) {
        if (!this.dom['play-pause-btn'] || !this.dom['play-pause-icon'] || !this.dom['step-btn']) return;

        if (isPaused) {
            this.dom['play-pause-btn'].classList.add('paused');
            this.dom['play-pause-icon'].textContent = 'Resume';
            this.dom['step-btn'].disabled = false;
            this.dom['step-btn'].style.opacity = '1';
        } else {
            this.dom['play-pause-btn'].classList.remove('paused');
            this.dom['play-pause-icon'].textContent = 'Pause';
            this.dom['step-btn'].disabled = true;
            this.dom['step-btn'].style.opacity = '0.5';
        }
    }

    updateConsoleOutput(elementId, lines) {
        if (!lines) return;

        let currentLinesRef = this.terminalState[elementId] || [];

        if (lines.length === 0) {
            if (currentLinesRef.length > 0) {
                const el = this.dom[elementId];
                if (el) el.innerHTML = '';
                this.terminalState[elementId] = [];
            }
            return;
        }

        let changed = lines.length !== currentLinesRef.length;
        if (!changed) {
            for (let i = 0; i < lines.length; i++) {
                if (lines[i] !== currentLinesRef[i]) {
                    changed = true;
                    break;
                }
            }
        }

        if (!changed) return;
        this.terminalState[elementId] = [...lines];

        const consoleEl = this.dom[elementId];
        if (!consoleEl) return;

        const isScrolledToBottom = consoleEl.scrollHeight - consoleEl.scrollTop <= consoleEl.clientHeight + 20;
        const currentScrollTop = consoleEl.scrollTop;

        consoleEl.innerHTML = '';
        const rules = [
            { patterns: ['[OK]', 'success'], color: 'var(--success)' },
            { patterns: ['[ERROR]', 'fail'], color: 'var(--danger)' },
            { patterns: ['G01-DOS', 'BIOS'], color: 'var(--accent)' },
            { patterns: ['[WARN]', 'warning'], color: 'var(--warning)' }
        ];

        lines.forEach(line => {
            const div = document.createElement('div');
            const match = rules.find(r => r.patterns.some(p => line.includes(p)));
            if (match) {
                div.style.color = match.color;
            }
            div.textContent = line;
            consoleEl.appendChild(div);
        });

        if (isScrolledToBottom) {
            consoleEl.scrollTop = consoleEl.scrollHeight;
        } else {
            consoleEl.scrollTop = currentScrollTop;
        }
    }

    renderMemory(memoryArray, currentPc, memoryMap) {
        if (!memoryArray || memoryArray.length === 0) return;

        if (this.activeMemoryView === 'blocks') {
            this.renderBlocksView(memoryArray, currentPc, memoryMap);
        } else {
            this.renderCellsView(memoryArray, currentPc, memoryMap);
        }
    }

    renderBlocksView(memoryArray, currentPc, memoryMap) {
        const grid = this.dom['memory-grid'];
        if (!grid) return;
        grid.innerHTML = '';

        const version = this.state?.kernel?.version || 3;
        const frameSize = this.state?.hardware?.frame_size || 4;

        if (version >= 4) {
            const frameAmount = Math.ceil(memoryArray.length / frameSize);
            const blocks = [];

            for (let f = 0; f < frameAmount; f++) {
                const start = f * frameSize;
                const end = Math.min((f + 1) * frameSize, memoryArray.length);
                const size = end - start;

                let owner = null;
                for (let i = start; i < end; i++) {
                    if (memoryMap[i] !== undefined && memoryMap[i] !== null) {
                        owner = memoryMap[i];
                        break;
                    }
                }

                blocks.push({
                    start: start,
                    end: end,
                    owner: owner,
                    size: size,
                    hasPc: (currentPc >= start && currentPc < end),
                    frameIndex: f
                });
            }

            blocks.forEach((b) => {
                const blockEl = document.createElement('div');
                blockEl.className = 'memory-block';
                if (b.owner === undefined || b.owner === null) blockEl.classList.add('free');
                if (b.hasPc) blockEl.classList.add('active');

                blockEl.style.height = '36px';

                const label = document.createElement('div');
                label.className = 'block-label';

                if (b.owner !== undefined && b.owner !== null) {
                    label.innerHTML = `<strong>FRAME ${b.frameIndex}</strong> — <span style="color: ${ColorPalette.getColorForPid(b.owner)}">PID ${b.owner}</span> <span style="font-size: 0.6rem; opacity: 0.7;">(${b.size} cells)</span>`;
                } else {
                    label.innerHTML = `<strong>FRAME ${b.frameIndex}</strong> — <span class="free-text">FREE</span>`;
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

                grid.appendChild(blockEl);
            });
            return;
        }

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
                label.style.color = ColorPalette.getColorForPid(b.owner);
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

    renderCellsView(memoryArray, currentPc, memoryMap) {
        const grid = this.dom['memory-cells-grid'];
        if (!grid) return;
        grid.innerHTML = '';

        const version = this.state?.kernel?.version || 3;
        const frameSize = this.state?.hardware?.frame_size || 4;

        memoryArray.forEach((val, index) => {
            const cell = document.createElement('div');
            cell.className = 'memory-cell';

            if (index === currentPc) {
                cell.classList.add('active');
            }

            const pid = memoryMap[index];
            if (pid !== undefined && pid !== null) {
                cell.classList.add('has-data');

                const tag = document.createElement('span');
                tag.className = 'pid-tag';
                tag.textContent = `P${pid}`;
                tag.style.color = ColorPalette.getColorForPid(pid);
                cell.appendChild(tag);
            }

            const addr = document.createElement('span');
            addr.className = 'addr';

            if (version >= 4) {
                const frameId = Math.floor(index / frameSize);
                addr.textContent = `${index.toString().padStart(2, '0')} (F${frameId})`;
            } else {
                addr.textContent = index.toString().padStart(2, '0');
            }

            const data = document.createElement('span');
            data.className = 'data';
            data.textContent = (val !== undefined && val !== null && val !== '') ? val : '··';

            cell.appendChild(addr);
            cell.appendChild(data);
            grid.appendChild(cell);
        });
    }

    renderPcbTable(pcbs) {
        const tbody = this.dom['pcb-table-body'];
        if (!tbody) return;
        tbody.innerHTML = '';

        if (!pcbs || pcbs.length === 0) {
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

    renderQueue(elementId, items, textFormatter) {
        const ul = this.dom[elementId];
        if (!ul) return;
        ul.innerHTML = '';

        if (!items || items.length === 0) {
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

    renderGanttChart(history) {
        const container = this.dom['gantt-container'];
        if (!container) return;

        if (!history || history.length === 0) {
            container.innerHTML = '';
            this.lastHistoryLength = 0;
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
                    style = `color: ${ColorPalette.getColorForPid(pid)}`;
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

        if (history.length > this.lastHistoryLength) {
            container.scrollLeft = container.scrollWidth;
            this.lastHistoryLength = history.length;
        }
    }

    calculateStats(history) {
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

    renderStatsTable(stats) {
        const tbody = this.dom['stats-table-body'];
        const tfoot = this.dom['stats-table-footer'];
        if (!tbody || !tfoot) return;

        tbody.innerHTML = '';
        tfoot.innerHTML = '';

        if (!stats || stats.length === 0) {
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

    exportGanttText() {
        const history = this.state?.gantt_history;
        if (!history || history.length === 0) return;

        const title = this.dom.brandTitle ? this.dom.brandTitle.textContent : "G01-DOS - Simulador";
        const scheduler = this.dom['scheduler-type'] ? this.dom['scheduler-type'].textContent : "Unknown";

        let txt = `${title}\n`;
        txt += `Scheduler: ${scheduler}\n`;
        txt += "=".repeat(Math.max(title.length, scheduler.length + 14)) + "\n\n";
        txt += "Gantt\n=======\n\n";

        const pidsSet = new Set();
        history.forEach(entry => {
            if (entry.running !== 'Idle') pidsSet.add(entry.running);
            entry.ready.forEach(pid => pidsSet.add(pid));
            entry.waiting.forEach(pid => pidsSet.add(pid));
        });

        const sortedPids = Array.from(pidsSet).sort((a, b) => parseInt(a) - parseInt(b));

        txt += "Process".padEnd(10) + "|";
        history.forEach(entry => {
            txt += ` ${entry.tick.toString().padStart(5)} |`;
        });
        txt += "\n";
        txt += "-".repeat(11 + history.length * 8) + "\n";

        sortedPids.forEach(pid => {
            txt += pid.toString().padEnd(10) + "|";
            history.forEach(entry => {
                const symbol = entry.running === pid ? "##"
                    : entry.ready.includes(pid) ? ".."
                        : entry.waiting.includes(pid) ? "WW"
                            : "  ";

                txt += ` ${symbol.padStart(5)} |`;
            });
            txt += "\n";
        });

        txt += "-".repeat(11 + history.length * 8) + "\n";

        txt += "READY".padEnd(10) + "|";
        history.forEach(entry => {
            txt += ` ${('[' + entry.ready.join(',') + ']').padEnd(5)} |`;
        });
        txt += "\n";

        txt += "WAITING".padEnd(10) + "|";
        history.forEach(entry => {
            txt += ` ${('[' + entry.waiting.join(',') + ']').padEnd(5)} |`;
        });
        txt += "\n";

        txt += "\n\nEstadísticas\n==========\n\n";
        txt += "PID".padEnd(5) + " | " + "Llegada".padEnd(8) + " | " + "Finalización".padEnd(8) + " | " + "T".padEnd(5) + " | " + "W".padEnd(5) + "\n";
        txt += "-".repeat(45) + "\n";

        const stats = this.calculateStats(history);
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
    }


    async startBootSequence(state) {
        if (!state) return;

        const overlay = this.dom['boot-overlay'];
        const logs = this.dom['boot-logs'];
        if (!overlay || !logs) return;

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
}

document.addEventListener('DOMContentLoaded', () => {
    const app = new SimulatorApp();
    app.init();
});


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
    { id: 'memory-tab-blocks', min: 3, isControl: true },
    { id: 'memory-tab-page-tables', min: 5, isControl: true }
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
        this.selectedPidToInspect = 'active';

        this.dom = {};
    }

    init() {
        this.cacheDOMElements();
        this.bindEvents();

        if (typeof GanttManager !== 'undefined') {
            this.ganttManager = new GanttManager({
                container: this.dom['gantt-container'],
                statsTableBody: this.dom['stats-table-body'],
                statsTableFooter: this.dom['stats-table-footer'],
                exportBtn: this.dom['export-gantt-btn'],
                brandTitle: this.dom.brandTitle,
                schedulerType: this.dom['scheduler-type']
            });
        }

        this.startUpdateLoop();
    }

    cacheDOMElements() {
        const ids = [
            'tick-counter', 'scheduler-type', 'scheduler-selector', 'quantum-control-wrapper',
            'quantum-input', 'cpu-pc', 'cpu-pid', 'mmu-logical', 'mmu-base', 'mmu-physical',
            'device-id', 'device-status', 'memory-grid', 'memory-cells-grid', 'pcb-table-body',
            'ready-queue', 'waiting-queue', 'gantt-container', 'stats-table-body', 'stats-table-footer',
            'console-output', 'logs-output', 'console-input', 'idle-tag', 'play-pause-btn',
            'play-pause-icon', 'step-btn', 'export-gantt-btn', 'boot-overlay', 'boot-logs',
            'page-tables-container', 'page-table-pid-select', 'page-replacement-algo-info',
            'page-table-body', 'mmu-card'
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

        if (this.dom['page-table-pid-select']) {
            this.dom['page-table-pid-select'].addEventListener('change', (e) => {
                this.selectedPidToInspect = e.target.value;
                if (this.state) {
                    this.renderPageTablesView(this.state);
                }
            });
        }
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
                    if (this.commandHistory.length > 50) this.commandHistory.shift();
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

        if (this.dom['memory-grid']) this.dom['memory-grid'].style.display = view === 'blocks' ? 'flex' : 'none';
        if (this.dom['memory-cells-grid']) this.dom['memory-cells-grid'].style.display = view === 'cells' ? 'grid' : 'none';
        if (this.dom['page-tables-container']) this.dom['page-tables-container'].style.display = view === 'page-tables' ? 'flex' : 'none';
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

        const mmuCard = this.dom['mmu-card'];
        if (mmuCard) {
            const mmuViz = mmuCard.querySelector('.mmu-viz');
            if (mmuViz) {
                if (state.hardware.mmu_paging) {
                    const pageId = state.hardware.mmu_page_id;
                    const offset = state.hardware.mmu_offset;
                    const frameId = state.hardware.mmu_frame_id;
                    const physicalPc = state.hardware.physical_pc;

                    const isPageFault = physicalPc === -1 || frameId === null;

                    if (isPageFault) {
                        mmuCard.classList.add('mmu-card-page-fault');
                    } else {
                        mmuCard.classList.remove('mmu-card-page-fault');
                    }

                    const frameText = isPageFault ? 'MISS' : `f${frameId}`;
                    const physText = isPageFault ? 'FAULT' : `Addr:${physicalPc}`;

                    const frameClass = isPageFault ? 'danger' : 'accent';
                    const physClass = isPageFault ? 'danger' : 'success';

                    mmuViz.innerHTML = `
                        <div class="mmu-flow" style="padding: 0.35rem 0.2rem; display: flex; justify-content: space-between; width: 100%; align-items: center; min-height: 48px;">
                            <div class="mmu-node paging-logical" style="min-width: 65px; text-align: center;">
                                <span class="label">Page / Off</span>
                                <span class="value" style="font-size: 0.75rem;">p${pageId} : o${offset}</span>
                            </div>
                            <div class="mmu-arrow">→</div>
                            <div class="mmu-node mmu-tlb" style="min-width: 50px; text-align: center;">
                                <span class="label">Frame</span>
                                <span class="value ${frameClass}" style="font-size: 0.75rem;">${frameText}</span>
                            </div>
                            <div class="mmu-arrow">→</div>
                            <div class="mmu-node paging-physical" style="min-width: 65px; text-align: center;">
                                <span class="label">Physical</span>
                                <span class="value ${physClass}" style="font-size: 0.75rem;">${physText}</span>
                            </div>
                        </div>
                    `;
                } else {
                    mmuCard.classList.remove('mmu-card-page-fault');
                    mmuViz.innerHTML = `
                        <div class="mmu-flow">
                            <div class="mmu-node logical">
                                <span class="label">Log</span>
                                <span class="value" id="mmu-logical">${state.hardware.cpu_pc}</span>
                            </div>
                            <div class="mmu-operator">+</div>
                            <div class="mmu-node base">
                                <span class="label">Base</span>
                                <span class="value accent" id="mmu-base">${state.hardware.mmu_base}</span>
                            </div>
                            <div class="mmu-arrow">→</div>
                            <div class="mmu-node physical">
                                <span class="label">Phys</span>
                                <span class="value success" id="mmu-physical">${state.hardware.physical_pc}</span>
                            </div>
                        </div>
                    `;
                }
            }
        }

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
        this.updatePidSelector(state);

        this.renderPcbTable(state.kernel.pcb_table);
        this.renderQueue('ready-queue', state.kernel.ready_queue, pcb => `PID ${pcb.pid} (PC: ${pcb.pc})`);
        this.renderQueue('waiting-queue', state.kernel.waiting_queue, item => `PID ${item.pcb.pid} — ${item.instruction}`);

        if (this.ganttManager) {
            this.ganttManager.update(state.gantt_history);
        }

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
        } else if (this.activeMemoryView === 'cells') {
            this.renderCellsView(memoryArray, currentPc, memoryMap);
        } else if (this.activeMemoryView === 'page-tables') {
            this.renderPageTablesView(this.state);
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

                let pageInfo = '';
                const usedFrames = this.state?.hardware?.used_frames;
                if (usedFrames && usedFrames[b.frameIndex.toString()] !== undefined) {
                    const uf = usedFrames[b.frameIndex.toString()];
                    pageInfo = ` <span style="font-size: 0.65rem; color: var(--accent); font-weight: 600; margin-left: 5px;">(Page ${uf.page_id})</span>`;
                }

                if (b.owner !== undefined && b.owner !== null) {
                    label.innerHTML = `<strong>FRAME ${b.frameIndex}</strong> — <span style="color: ${ColorPalette.getColorForPid(b.owner)}">PID ${b.owner}</span>${pageInfo} <span style="font-size: 0.6rem; opacity: 0.7;">(${b.size} cells)</span>`;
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

    updatePidSelector(state) {
        const select = this.dom['page-table-pid-select'];
        if (!select) return;

        const currentVal = select.value;
        const pcbs = state.kernel.pcb_table || [];
        const activePids = pcbs.filter(p => p.state !== 'TERMINATED').map(p => p.pid.toString());

        const currentOptions = Array.from(select.options).map(o => o.value);
        const desiredOptions = ['active', ...activePids];

        const needsUpdate = currentOptions.length !== desiredOptions.length ||
            !currentOptions.every((v, i) => v === desiredOptions[i]);

        if (needsUpdate) {
            select.innerHTML = '<option value="active">Active Process</option>';
            activePids.forEach(pid => {
                const opt = document.createElement('option');
                opt.value = pid;
                opt.textContent = `PID ${pid}`;
                select.appendChild(opt);
            });

            if (desiredOptions.includes(currentVal)) {
                select.value = currentVal;
            } else {
                select.value = 'active';
                this.selectedPidToInspect = 'active';
            }
        }
    }

    renderPageTablesView(state) {
        const tbody = this.dom['page-table-body'];
        if (!tbody) return;
        tbody.innerHTML = '';

        const pcbs = state.kernel.pcb_table || [];
        const runningPcb = state.kernel.running_pcb;
        const runningPid = runningPcb ? runningPcb.pid.toString() : null;

        let pidToInspect = this.selectedPidToInspect;
        if (pidToInspect === 'active') {
            pidToInspect = runningPid;
        }

        const algoInfo = this.dom['page-replacement-algo-info'];
        if (algoInfo) {
            const algo = state.hardware.replacement_algorithm;
            if (algo && algo.name) {
                let queueHtml = '';
                if (algo.queue && algo.queue.length > 0) {
                    queueHtml = algo.queue.map((fid, idx) => {
                        const isNextVictim = idx === 0;
                        return `<span class="replacement-frame-badge ${isNextVictim ? 'next-victim' : ''}" title="${isNextVictim ? 'Next victim for eviction' : ''}">F${fid}</span>`;
                    }).join(' → ');
                } else {
                    queueHtml = '<span style="font-style: italic; opacity: 0.5;">Empty</span>';
                }
                algoInfo.innerHTML = `
                    <div class="replacement-queue-container">
                        <span class="replacement-queue-title">${algo.name.replace('Scheduler', '')}:</span>
                        <span class="replacement-queue-items">${queueHtml}</span>
                    </div>
                `;
            } else {
                algoInfo.innerHTML = '';
            }
        }

        if (!pidToInspect) {
            tbody.innerHTML = '<tr><td colspan="5" style="text-align: center; color: var(--text-muted); padding: 1.5rem;">No active process running</td></tr>';
            return;
        }

        const pcb = pcbs.find(p => p.pid.toString() === pidToInspect);
        if (!pcb || !pcb.page_table || Object.keys(pcb.page_table).length === 0) {
            tbody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: var(--text-muted); padding: 1.5rem;">No page table found for PID ${pidToInspect}</td></tr>`;
            return;
        }

        const currentPc = state.hardware.cpu_pc;
        const frameSize = state.hardware.frame_size || 4;
        const runningPage = (runningPid === pidToInspect && currentPc > -1) ? Math.floor(currentPc / frameSize) : -1;

        const sortedPageIds = Object.keys(pcb.page_table).map(Number).sort((a, b) => a - b);

        sortedPageIds.forEach(pageId => {
            const entry = pcb.page_table[pageId.toString()];
            const isCurrentPage = pageId === runningPage;

            const frameIdStr = entry.frame_id !== null ? `Frame ${entry.frame_id}` : '-';
            const statusClass = entry.valid ? 'valid' : 'invalid';
            const statusText = entry.valid ? 'VALID' : 'INVALID';

            const refDot = `<span class="dot-badge ${entry.ref_bit ? 'active-ref' : ''}" title="${entry.ref_bit ? 'Referenced' : 'Unreferenced'}"></span>`;
            const dirtyDot = `<span class="dot-badge ${entry.dirty ? 'active-dirty' : ''}" title="${entry.dirty ? 'Dirty (Modified)' : 'Clean'}"></span>`;
            const lastRefStr = entry.last_ref !== null ? entry.last_ref : '-';

            const tr = document.createElement('tr');
            if (isCurrentPage) {
                tr.style.backgroundColor = 'var(--accent-dim)';
                tr.style.borderLeft = '3px solid var(--accent)';
            }

            tr.innerHTML = `
                <td><strong>Page ${pageId}</strong> ${isCurrentPage ? '<span style="font-size: 0.6rem; color: var(--accent); margin-left: 4px;">➤ Active</span>' : ''}</td>
                <td><span style="font-family: var(--font-data); font-weight: 500;">${frameIdStr}</span></td>
                <td><span class="status-badge ${statusClass}">${statusText}</span></td>
                <td>${refDot}</td>
                <td>${dirtyDot}</td>
                <td style="text-align: center; font-family: var(--font-data);">${entry.ref_counter}</td>
                <td style="text-align: center; font-family: var(--font-data);">${lastRefStr}</td>
            `;
            tbody.appendChild(tr);
        });
    }
}

document.addEventListener('DOMContentLoaded', () => {
    const app = new SimulatorApp();
    app.init();
});

class GanttManager {
    constructor(config = {}) {
        this.container = config.container || document.getElementById('gantt-container');
        this.statsTableBody = config.statsTableBody || document.getElementById('stats-table-body');
        this.statsTableFooter = config.statsTableFooter || document.getElementById('stats-table-footer');
        this.exportBtn = config.exportBtn || document.getElementById('export-gantt-btn');
        this.brandTitle = config.brandTitle || document.querySelector('.brand h1') || { textContent: "G01-DOS - Simulador" };
        this.schedulerType = config.schedulerType || document.getElementById('scheduler-type') || { textContent: "Unknown" };

        this.lastHistoryLength = 0;
        this.history = [];

        this.pidColors = { 'Idle': 'var(--text-muted)' };

        if (this.exportBtn) {
            this.exportBtn.addEventListener('click', () => this.exportText());
        }
    }

    getColorForPid(pid) {
        if (this.pidColors[pid]) return this.pidColors[pid];
        const hue = (Array.from(pid.toString()).reduce((sum, char) => sum + char.charCodeAt(0), 0) * 137) % 360;
        const color = `hsl(${hue}, 60%, 70%)`;
        this.pidColors[pid] = color;
        return color;
    }

    update(history) {
        this.history = history || [];
        this.render();
        const stats = this.calculateStats();
        this.renderStats(stats);
    }

    render() {
        if (!this.container) return;

        if (this.history.length === 0) {
            this.container.innerHTML = '';
            this.lastHistoryLength = 0;
            return;
        }

        const MAX_TICKS = 100;
        const renderHistory = this.history.length > MAX_TICKS
            ? this.history.slice(this.history.length - MAX_TICKS)
            : this.history;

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
                    style = `color: ${this.getColorForPid(pid)}`;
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
        this.container.innerHTML = tableHtml;

        if (this.history.length > this.lastHistoryLength) {
            this.container.scrollLeft = this.container.scrollWidth;
            this.lastHistoryLength = this.history.length;
        }
    }

    calculateStats() {
        if (this.history.length === 0) return [];

        const statsMap = {}; // pid -> { arrival, lastSeen, waitingTicks }

        this.history.forEach(entry => {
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

    renderStats(stats) {
        if (!this.statsTableBody || !this.statsTableFooter) return;

        this.statsTableBody.innerHTML = '';
        this.statsTableFooter.innerHTML = '';

        if (!stats || stats.length === 0) {
            this.statsTableBody.innerHTML = '<tr><td colspan="5" style="text-align: center; color: var(--text-muted);">No stats available</td></tr>';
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
            this.statsTableBody.appendChild(tr);
        });

        const avgT = (totalT / stats.length).toFixed(2);
        const avgW = (totalW / stats.length).toFixed(2);

        this.statsTableFooter.innerHTML = `
            <tr class="footer-row">
                <td colspan="3" style="text-align: right; color: var(--text-muted);">AVERAGE:</td>
                <td class="accent"><strong>${avgT}</strong></td>
                <td><strong>${avgW}</strong></td>
            </tr>
        `;
    }

    exportText() {
        if (this.history.length === 0) return;
        window.location.href = '/api/gantt/export';
    }
}

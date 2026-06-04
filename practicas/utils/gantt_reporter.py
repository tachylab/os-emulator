class GanttReporter:
    @staticmethod
    def calculate_stats(history):
        if not history:
            return []

        stats_map = {} # pid -> { arrival, last_seen, waiting_ticks }

        for entry in history:
            tick = entry.get("tick", 0)
            active_in_tick = set()

            running = entry.get("running", "Idle")
            ready = entry.get("ready", [])
            waiting = entry.get("waiting", [])

            if running != "Idle":
                active_in_tick.add(running)
            
            for pid in ready:
                active_in_tick.add(pid)
                if pid not in stats_map:
                    stats_map[pid] = {"arrival": tick, "last_seen": tick, "waiting_ticks": 0}
                stats_map[pid]["waiting_ticks"] += 1

            for pid in waiting:
                active_in_tick.add(pid)

            if running != "Idle" and running not in stats_map:
                stats_map[running] = {"arrival": tick, "last_seen": tick, "waiting_ticks": 0}

            for pid in waiting:
                if pid not in stats_map:
                    stats_map[pid] = {"arrival": tick, "last_seen": tick, "waiting_ticks": 0}

            for pid in active_in_tick:
                if pid in stats_map:
                    stats_map[pid]["last_seen"] = tick

        stats = []
        for pid, s in stats_map.items():
            finish = s["last_seen"] + 1
            t = finish - s["arrival"]
            w = s["waiting_ticks"]
            stats.append({
                "pid": pid,
                "arrival": s["arrival"],
                "finish": finish,
                "t": t,
                "w": w
            })

        return sorted(stats, key=lambda x: int(x["pid"]) if x["pid"].isdigit() else x["pid"])

    @staticmethod
    def generate_report(history, scheduler_name="Unknown"):
        if not history:
            return "No history recorded in gantt_history."

        txt = "Diagrama de Gantt\n"
        txt += f"Scheduler: {scheduler_name}\n"
        txt += "=" * 30 + "\n\n"

        pids_set = set()
        for entry in history:
            running = entry.get("running", "Idle")
            if running != "Idle":
                pids_set.add(running)
            for pid in entry.get("ready", []):
                pids_set.add(pid)
            for pid in entry.get("waiting", []):
                pids_set.add(pid)

        sorted_pids = sorted(list(pids_set), key=lambda x: int(x) if x.isdigit() else x)

        txt += "Proceso".ljust(10) + "|"
        for entry in history:
            txt += f" {str(entry['tick']).rjust(5)} |"
        txt += "\n"
        txt += "-" * (11 + len(history) * 8) + "\n"

        for pid in sorted_pids:
            txt += str(pid).ljust(10) + "|"
            for entry in history:
                running = entry.get("running", "Idle")
                ready = entry.get("ready", [])
                waiting = entry.get("waiting", [])

                if running == pid:
                    symbol = "##" # Running
                elif pid in ready:
                    symbol = ".." # Ready
                elif pid in waiting:
                    symbol = "WW" # Waiting
                else:
                    symbol = "  "
                txt += f" {symbol.rjust(5)} |"
            txt += "\n"

        txt += "-" * (11 + len(history) * 8) + "\n"

        txt += "READY".ljust(10) + "|"
        for entry in history:
            ready_str = f"[{','.join(entry.get('ready', []))}]"
            txt += f" {ready_str.ljust(5)} |"
        txt += "\n"

        txt += "WAITING".ljust(10) + "|"
        for entry in history:
            waiting_str = f"[{','.join(entry.get('waiting', []))}]"
            txt += f" {waiting_str.ljust(5)} |"
        txt += "\n\n"

        txt += "Estadísticas de Procesos\n"
        txt += "=" * 25 + "\n\n"
        txt += "PID".ljust(5) + " | " + "Llegada".ljust(8) + " | " + "Fin".ljust(5) + " | " + "T".ljust(5) + " | " + "W".ljust(5) + "\n"
        txt += "-" * 42 + "\n"

        stats = GanttReporter.calculate_stats(history)
        total_t = 0
        total_w = 0

        for s in stats:
            total_t += s["t"]
            total_w += s["w"]
            txt += f"{str(s['pid']).ljust(5)} | {str(s['arrival']).ljust(8)} | {str(s['finish']).ljust(5)} | {str(s['t']).ljust(5)} | {str(s['w']).ljust(5)}\n"

        txt += "-" * 42 + "\n"
        if stats:
            avg_t = total_t / len(stats)
            avg_w = total_w / len(stats)
            txt += f"{'AVG'.ljust(5)} | {''.ljust(8)} | {''.ljust(5)} | {f'{avg_t:.2f}'.ljust(5)} | {f'{avg_w:.2f}'.ljust(5)}\n"

        return txt

    @staticmethod
    def export_to_file(history, filename="gantt.txt", scheduler_name="Unknown"):
        report = GanttReporter.generate_report(history, scheduler_name)
        with open(filename, "w", encoding="utf-8") as f:
            f.write(report)
        print(f"[OK] Gantt report exported to {filename}")

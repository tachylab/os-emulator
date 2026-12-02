# OS Emulator

An operating system emulator written in Python, built incrementally across five stages as part of the **Operating Systems** course at Universidad Nacional de Quilmes (UNQ), Argentina.

Each stage adds a core OS concept on top of the previous one, going from simple batch processing to demand paging.

## Stages

| # | Stage | What it adds |
|---|-------|--------------|
| 1 | **Batch processing** | Sequential execution of programs and a basic process lifecycle. |
| 2 | **Multiprogramming** | Multiple processes in memory, interrupt handling (I/O, process termination), PCB table and context switching. |
| 3 | **CPU scheduling** | Implemented FIFO, Round Robin, and preemptive and non-preemptive priority schedulers, using aging to prevent starvation. |
| 4 | **Paging** | Logical-to-physical address translation with page tables and frame allocation. |
| 5 | **Demand paging** | Page faults, lazy loading and page replacement. |

## Project structure

```
practicas/
├── practica_1/   # Batch processing
├── practica_2/   # Multiprogramming
├── practica_3/   # Scheduling
├── practica_4/   # Paging
└── practica_5/   # Demand paging
```

## Running it

Requirements: Python 3.x (no external dependencies).

```bash
git clone https://github.com/tachylab/os-emulator.git
cd os-emulator/practicas/practica_5
python main.py
```

## Key concepts

- Interrupt handling and the kernel / hardware separation
- Process states and the PCB table
- CPU scheduling algorithms and their trade-offs
- Memory management: paging, page faults and page replacement
- Debugging concurrency-related issues in the emulated hardware

Based on the emulator skeleton provided by the Operating Systems course staff at UNQ.

Includes a web-based visualizer with a Gantt chart of process execution (built by a teammate)

![GUI](assets/gui.png)

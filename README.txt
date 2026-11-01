# CDDAP – Coordinated Deadline-Driven Action Protocol

## 1. Project Overview

CDDAP (Coordinated Deadline-Driven Action Protocol) is a UDP-based protocol designed to coordinate the execution of a simulated action across multiple distributed clients at a specific time.

The system uses a central server as the master clock and coordinator. Clients synchronize their clocks with the server, calculate their clock offsets, and execute scheduled actions based on future timestamps.

The project solve the challenges of distributed clock synchronization and deadline-based communication under different network conditions, including delay, jitter, and packet loss.

## 2. Project Objectives

- Implement communication between a central server and multiple clients using UDP.
- Calculate Round-Trip Time (RTT) and clock offset.
- Coordinate actions using future execution timestamps.
- Detect and handle commands received after their deadlines.
- Handle packet duplication, loss, and reordering.
- Evaluate synchronization accuracy and execution performance.

## 3. System Architecture

The project consists of:

| Component | Responsibility |
|---|---|
| `server.py` | Server-side coordination and time authority |
| `client.py` | Client communication and scheduled action execution |
| `protocol.py` | Message definitions, packet encoding, and decoding |
| `clock_sync.py` | RTT and clock-offset calculations |
| `logger.py` | Logging communication and execution events |
| `run_baseline.py` | Automates the baseline test with multiple clients |

The system uses UDP sockets and a custom binary protocol.

## 4. Project Structure

```text
CDDAP_networks_project/
│
├── docs/                 # Project documentation
│   ├── proposal.md       # Full project proposal
│   └── mini-rfc.md       # Protocol specification
│
├── results/              # Logs and experimental results
│
├── client.py             # Client implementation
├── clock_sync.py         # Clock synchronization
├── logger.py             # Logging utilities
├── protocol.py           # Protocol message handling
├── run_baseline.py       # Automated baseline test
├── server.py             # Server implementation
│
├── requirements.txt      # Python dependencies
├── .gitignore
└── README.md
```

## 5. Requirements

- Python 3
- Git
- A computer capable of running multiple local client processes

The initial prototype uses Python's built-in modules. Additional dependencies, if required, will be listed in `requirements.txt`.

## 6. Installation and Setup

**1. Clone the repository**

```bash
git clone https://github.com/faridahmed44/-CDDAP_networks_project.git
```

**2. Navigate to the project directory**

```bash
cd CDDAP_networks_project
```

**3. Create a virtual environment**

```bash
python -m venv .venv
```

**4. Activate the virtual environment**

Windows:

```bash
.venv\Scripts\activate
```

Linux/macOS:

```bash
source .venv/bin/activate
```

**5. Install dependencies**

```bash
pip install -r requirements.txt
```

## 7. Running the Project

The project includes an baseline script intended to start the server and four clients, execute the baseline scenario, and collect their output.

Run:

```bash
python run_baseline.py
```

The exact execution commands and configuration options will be updated as the server and client implementations are completed.

## 8. Testing and Evaluation

The project will be evaluated using four clients and 50 coordinated commands under different network conditions.

Planned test scenarios:

- **Baseline LAN:** Normal communication without additional network impairment.
- **Symmetric Delay:** Tests synchronization under equal network delays.
- **Asymmetric Delay:** Tests synchronization under different request and response delays.
- **High Jitter:** Evaluates synchronization stability under varying delays.
- **Bursty Packet Loss:** Tests packet-loss handling and deadline detection.

The following metrics will be collected:

| Metric | Description |
|---|---|
| Execution Divergence | Difference between the earliest and latest client execution times |
| Clock Offset | Estimated difference between client and server clocks |
| Deadline Miss Count | Number of commands dropped after their deadlines |
| RTT Variance | Variation in measured round-trip time |

Testing will primarily use Linux `tc netem` for network impairment and Wireshark or `tcpdump` for packet capture.

Results, logs, CSV measurements, and relevant packet captures will be stored in the `results/` directory.

## 9. Team Contributions

| Member | Responsibilities |
|---|---|
| Member A | Protocol design, message formats, and Mini-RFC |
| Member B | UDP server implementation and server-side logging |
| Member C | UDP client implementation and clock synchronization |
| Member D | Project setup, baseline automation, proposal, README, and demo coordination |

## 10. Demonstration Video

Project demonstration video:

**[Insert video link here]**


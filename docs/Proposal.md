# Coordinated Deadline-Driven Action Protocol (CDDAP)
## Project Proposal

### 1. Introduction and Motivation

The **Coordinated Deadline-Driven Action Protocol (CDDAP)** is a UDP-based protocol designed to coordinate the execution of a simulated action across multiple distributed clients. Based on the *Synchronized Tactical Breach* scenario, a central server coordinates several clients and instructs them to perform an action at the same scheduled time.

Coordinating distributed machines is challenging because their local clocks may differ, while network communication introduces delay, jitter, and packet loss. Sending a command to all clients simultaneously does not guarantee simultaneous execution.

CDDAP addresses this problem by synchronizing client clocks with a central server and using future execution timestamps. The project aims to evaluate how accurately clients can execute coordinated actions under different network conditions.

### 2. Project Objectives and Scope

The main objectives are to:

- Develop a UDP-based server and multiple client applications.
- Calculate RTT and estimate each client's clock offset relative to the server.
- Schedule coordinated actions using future absolute timestamps.
- Detect and drop commands received after their deadlines.
- Handle packet loss, duplication, and reordering.
- Evaluate synchronization accuracy and execution performance.

The project will be completed in two main milestones:

- **Milestone 1 – Prototype Development:** Implement the basic server-client communication, clock synchronization, scheduled execution, logging, and an automated baseline test.
- **Milestone 2 – Feature Completion and Testing:** Complete reliability and deadline-handling mechanisms, run network impairment experiments, and collect performance measurements.

### 3. Proposed System Architecture

CDDAP follows a client-server architecture consisting of one central server and multiple distributed clients communicating through UDP.

- **Master Server:** Acts as the authoritative time source. It handles client registration, responds to synchronization requests, broadcasts scheduled actions, and collects execution confirmations.
- **Clients:** Synchronize their clocks with the server, calculate RTT and clock offset, receive execution commands, and perform actions at the specified deadlines.
- **UDP Communication Layer:** Uses custom binary messages containing timestamps, sequence numbers, client identifiers, and control flags.

The general communication workflow is:

1. Clients register with the server.
2. Clients exchange synchronization messages with the server.
3. Each client calculates its RTT and clock offset.
4. The server broadcasts an `EXECUTE_AT` command containing a future execution timestamp.
5. Clients execute the action at the corresponding local time.
6. Clients send `ACTION_CONFIRM` messages reporting their execution timestamps and status.

### 4. Protocol Design and Message Format

CDDAP uses a custom binary message format over UDP. Each message contains a fixed **14-byte header**, encoded in big-endian byte order using Python's `struct` module.

The header contains:

| Field | Size | Description |
|---|---:|---|
| Version | 1 byte | Protocol version |
| Message Type | 1 byte | Identifies the message |
| Sequence Number | 2 bytes | Tracks messages and helps detect duplicates |
| Client ID | 1 byte | Identifies the client |
| Flags | 1 byte | Additional control information |
| Timestamp | 8 bytes | Timestamp in microseconds |

The protocol defines four main message types:

- `SYNC_REQ`: Client requests clock synchronization.
- `SYNC_RESP`: Server returns timing information.
- `EXECUTE_AT`: Server announces a scheduled action and its target timestamp.
- `ACTION_CONFIRM`: Client reports its execution timestamp and status.

Messages may include additional payloads containing timestamps, action codes, repeat indices, or confirmation information. The current implementation uses a maximum packet size of 64 bytes.

### 5. Clock Synchronization and Scheduled Execution

Clock synchronization is performed using four timestamps:

- \(t_1\): Client sends the synchronization request.
- \(t_2\): Server receives the request.
- \(t_3\): Server sends the synchronization response.
- \(t_4\): Client receives the response.

The client calculates:

**Round-Trip Time (RTT):**

\[
RTT=(t_4-t_1)-(t_3-t_2)
\]

**Clock Offset:**

\[
Offset=\frac{(t_2-t_1)+(t_3-t_4)}{2}
\]

The offset represents the estimated difference between the server and client clocks:

\[
ServerTime=ClientTime+Offset
\]

The server then selects a future execution timestamp, with a command lead time between **300 and 1000 milliseconds**. Each client converts this server timestamp into its local clock reference and waits until the corresponding deadline before executing the action.

### 6. Reliability and Deadline Handling

Since UDP does not guarantee packet delivery or ordering, CDDAP will include mechanisms to reduce the effects of network problems.

The server can send repeated copies of an execution command using the same sequence number. Clients use sequence numbers to identify duplicates and prevent an action from executing more than once.

Clients also check whether an execution command arrives before its deadline. If the target time has already passed, the command is dropped and a deadline miss is recorded. Execution confirmations allow the server to collect actual execution timestamps and evaluate the results.

### 7. Experimental Evaluation

The protocol will be evaluated using four clients and automated tests involving **50 coordinated commands** under different network conditions.

The planned scenarios include:

- **Baseline LAN:** Tests normal communication without additional network impairment.
- **Symmetric Delay:** Introduces network delay to evaluate clock-offset correction.
- **Asymmetric Delay:** Tests synchronization when request and response delays differ.
- **High Jitter:** Evaluates synchronization stability using a rolling average of clock offsets.
- **Bursty Packet Loss:** Tests duplicate handling, packet recovery, and deadline-miss detection.

The experiments will collect the following metrics:

- **Execution Divergence:** Difference between the earliest and latest client execution times.
- **Calculated Clock Offset:** Estimated difference between each client clock and the server clock.
- **Deadline Miss Count:** Number of commands dropped because their deadlines had passed.
- **RTT Variance:** Variation in measured round-trip time.

The main target is to maintain execution within the required **±15 ms synchronization tolerance**, while also evaluating the scenario-specific acceptance criteria under different network conditions.

Network impairment will primarily be tested using Linux `tc netem`. Packet captures will be collected using Wireshark or `tcpdump`, and scripts will save logs and measurements as CSV files for analysis and plotting.

### 8. Implementation Plan and Expected Outcome

The project will be implemented in Python using UDP sockets and custom packet encoding.

**Milestone 1 – Prototype Development (Week 7):**
- Develop the initial server and client communication.
- Implement clock synchronization and scheduled execution.
- Prepare the Mini-RFC draft, project README, and automated baseline script.
- Demonstrate the prototype with four clients.

**Milestone 2 – Feature Completion and Testing (Week 12):**
- Complete deadline handling and reliability mechanisms.
- Run the required network impairment scenarios.
- Collect logs, packet captures, and CSV measurements.
- Analyze results and compare performance against acceptance criteria.

The final project will provide a working protocol implementation, reproducible testing scripts, a complete Mini-RFC, and a technical evaluation report. The expected outcome is a practical demonstration of how clock synchronization and deadline-aware communication can coordinate actions across distributed clients, while identifying the limitations introduced by network conditions.
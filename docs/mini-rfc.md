# CDDAP Mini-RFC
## Clock Distribution and Distributed Action Protocol

**Protocol Version:** 1  
**Transport Protocol:** UDP  
**Time Unit:** Microseconds (µs)  
**Byte Order:** Big-endian  
**Project:** CSE361 Computer Networks – Fall 2026

---

# 1. Introduction

## 1.1 Project Overview

CDDAP is a communication protocol designed to help a server and multiple clients synchronize their clocks and execute scheduled actions at nearly the same time.

The main challenge is that clients communicate over a network, where packets may be delayed, lost, or received out of order. This can cause clients to execute an action at different times.

To solve this problem, CDDAP uses clock synchronization messages to help clients estimate the difference between their clocks and the server's clock. The server can then send scheduled actions, and clients can report whether they executed them successfully.

The protocol uses UDP because it has low communication overhead and is suitable for fast communication. Since UDP does not guarantee packet delivery, CDDAP introduces additional mechanisms to improve reliability and handle network delays.

## 1.2 Main Goals

The protocol is designed to:

- Synchronize all client clocks with the server.
- Allow the server to schedule actions for a specific future time.
- Reduce the effect of packet loss by supporting repeated action messages.
- Prevent clients from executing the same action more than once.
- Detect commands that arrive after their execution deadline.
- Allow clients to send confirmation messages after execution.
- Measure execution divergence under different network conditions.

## 1.3 Communication Overview

The server acts as the main time reference and controls the scheduled actions.

The communication process consists of four main stages:

1. **Client Registration:** Clients identify themselves to the server.
2. **Clock Synchronization:** Clients exchange synchronization messages with the server to calculate their clock offset and RTT.
3. **Scheduled Execution:** The server broadcasts an action with a future execution timestamp.
4. **Execution Confirmation:** Clients execute the action and report their actual execution timestamps.

The server uses the confirmation messages to calculate the difference between client execution times.

---

# 2. Protocol Architecture

## 2.1 Network Architecture

CDDAP follows a centralized client-server architecture.

The system consists of:

- **One Server:** Acts as the authoritative clock, registers clients, distributes scheduled commands, and collects execution confirmations.
- **Four Clients:** Synchronize their clocks with the server, receive scheduled commands, execute actions, and report their results.

All communication takes place using UDP datagrams.

## 2.2 Communication Flow

The normal communication sequence is:

1. A client sends a JOIN message to the server.
2. The server responds with JOIN_ACK.
3. The client sends SYNC_REQ containing its local send timestamp (t1).
4. The server records its receive timestamp (t2) and sends SYNC_RESP containing t1 and t2, with t3 in its header.
5. The client records its receive timestamp (t4) and calculates its clock offset and RTT.
6. The server broadcasts EXECUTE_AT with a future target timestamp.
7. Each client converts the server timestamp into its local clock domain and schedules the action.
8. Each client executes the action and sends ACTION_CONFIRM.
9. The server collects confirmations and calculates execution divergence.

## 2.3 Client and Server States

**Server states:**

- WAITING_FOR_CLIENTS: Waiting for clients to register.
- SYNCHRONIZATION: Responding to clock synchronization requests.
- SCHEDULING: Preparing and broadcasting scheduled actions.
- COLLECTING_CONFIRMATIONS: Receiving ACTION_CONFIRM messages.
- COMPLETED: Finishing the current command or experiment.

**Client states:**

- UNREGISTERED: Client has not joined the server.
- SYNCHRONIZING: Client is calculating its clock offset.
- WAITING_FOR_COMMAND: Client is waiting for EXECUTE_AT.
- SCHEDULED: Client has received and scheduled an action.
- EXECUTING: Client is executing the action.
- CONFIRMING: Client is sending its execution confirmation.

A client returns to WAITING_FOR_COMMAND after completing an action.

---

# 3. Message Formats

Every CDDAP message consists of two parts:

1. Header: Contains general information about the message.
2. Payload: Contains additional information depending on the message type.

## 3.1 Header Format

The header has a fixed size of 14 bytes.

| Field | Data Type | Size | Offset | Description |
|---|---|---:|---:|---|
| version | uint8 | 1 byte | 0 | Protocol version (currently 1). |
| msg_type | uint8 | 1 byte | 1 | Defines the message type. |
| seq | uint16 | 2 bytes | 2 | Message sequence number. |
| client_id | uint8 | 1 byte | 4 | Identifies the client. 0 represents the server or an unassigned client. |
| flags | uint8 | 1 byte | 5 | Contains additional message information. |
| timestamp_us | uint64 | 8 bytes | 6 | Timestamp in microseconds. |

**Total header size: 14 bytes (112 bits).**

## 3.2 Header Encoding

The header is encoded using Python's struct module:

```python
HEADER = struct.Struct("!B B H B B Q")
```

The `!` indicates big-endian byte order (network byte order).

| Symbol | Meaning | Size |
|---|---|---:|
| B | Unsigned 8-bit integer | 1 byte |
| H | Unsigned 16-bit integer | 2 bytes |
| Q | Unsigned 64-bit integer | 8 bytes |

## 3.3 Flags

The flags field indicates additional information about a message.

| Flag | Value | Description |
|---|---|---|
| FLAG_REPEAT | 0x01 | Indicates that an EXECUTE_AT message is a repeated copy of the same command. |
| FLAG_LATE | 0x02 | Indicates that the client missed the execution deadline. |

## 3.4 Sequence Number

The sequence number (seq) identifies messages and scheduled commands.

When the server sends multiple copies of the same scheduled action, all copies use the same sequence number.

This allows clients to recognize duplicate commands and avoid executing the same action more than once.

The sequence number is a 16-bit unsigned integer, with a range of 0 to 65535.

## 3.5 Timestamp

All timestamps are stored as unsigned 64-bit integers and measured in microseconds.

Timestamps are generated using:

```python
time.time_ns() // 1000
```

The timestamp field has a different meaning depending on the message:

- SYNC_REQ: Client request send time (t1).
- SYNC_RESP: Server response send time (t3).
- EXECUTE_AT: Server command send time.
- ACTION_CONFIRM: Actual client execution time.

## 3.6 Message Types

CDDAP uses six message types in the current implementation.

| Message | Value | Direction | Purpose |
|---|---:|---|---|
| JOIN | 5 | Client → Server | Registers a client with the server. |
| JOIN_ACK | 6 | Server → Client | Acknowledges client registration. |
| SYNC_REQ | 1 | Client → Server | Requests clock synchronization. |
| SYNC_RESP | 2 | Server → Client | Provides timestamps for synchronization. |
| EXECUTE_AT | 3 | Server → Clients | Sends a scheduled action. |
| ACTION_CONFIRM | 4 | Client → Server | Reports the action execution result. |

## 3.7 SYNC_REQ

The client sends this message to request synchronization with the server.

- Direction: Client → Server.
- Header timestamp: t1, the time when the client sends the request.
- Payload: No payload.

```python
PAYLOADS[SYNC_REQ] = struct.Struct("!")
```

Total packet size: 14 bytes.

## 3.8 SYNC_RESP

After receiving a synchronization request, the server sends this response.

- Direction: Server → Client.
- Header timestamp: t3, the time when the server sends the response.

The payload contains:

| Field | Data Type | Size | Description |
|---|---|---:|---|
| t1_echo | uint64 | 8 bytes | Original client send timestamp. |
| t2 | uint64 | 8 bytes | Time when the server received the request. |

The payload is encoded using:

```python
struct.Struct("!QQ")
```

The client uses four timestamps:

- t1: Client sends the request.
- t2: Server receives the request.
- t3: Server sends the response.
- t4: Client receives the response.

**Clock offset calculation:**

\[
Offset = \frac{(t_2-t_1)+(t_3-t_4)}{2}
\]

**Round-trip time calculation:**

\[
RTT=(t_4-t_1)-(t_3-t_2)
\]

These calculations assume that the network delays in both directions are approximately equal.

Total packet size: 14 + 16 = 30 bytes.

## 3.9 EXECUTE_AT

The server uses this message to tell clients when to execute a specific action.

- Direction: Server → Clients.
- Header timestamp: Time when the server sends the message.

The payload contains:

| Field | Data Type | Size | Description |
|---|---|---:|---|
| target_us | uint64 | 8 bytes | Scheduled execution time according to the server clock. |
| action | uint8 | 1 byte | Action to be executed. |
| repeat_idx | uint8 | 1 byte | Identifies which copy of the command is being sent. |

The payload is encoded using:

```python
struct.Struct("!QBB")
```

Available actions:

| Action | Value | Meaning |
|---|---:|---|
| ACTION_NOP | 0 | Do nothing. |
| ACTION_FIRE | 1 | Execute the scheduled action. |

**Repeated messages:**

- All copies of the same command use the same sequence number.
- The first copy has repeat_idx = 0.
- Each additional copy has an increased repeat_idx.
- Repeated copies use FLAG_REPEAT.
- Clients must execute the action only once.

Total packet size: 14 + 10 = 24 bytes.

## 3.10 ACTION_CONFIRM

After receiving and executing a scheduled action, the client sends this message to inform the server about the result.

- Direction: Client → Server.
- Header timestamp: Actual execution time according to the client's clock.

The payload contains:

| Field | Data Type | Size | Description |
|---|---|---:|---|
| status | uint8 | 1 byte | Indicates whether the action was successful or late. |
| offset_us | int64 | 8 bytes | Clock offset used by the client. |

The payload is encoded using:

```python
struct.Struct("!Bq")
```

Available status values:

| Status | Value | Meaning |
|---|---:|---|
| STATUS_OK | 0 | Action was executed successfully. |
| STATUS_DEADLINE_MISS | 1 | Client missed the execution deadline. |

The offset is signed because the client clock can be either ahead of or behind the server clock.

In our implementation, the offset follows this rule:

\[
ServerTime = ClientTime + Offset
\]

For example, if the client clock is 300,000 microseconds ahead of the server clock, the offset is -300,000 microseconds.

The server converts the client's execution timestamp into server time using:

\[
ExecutionTime_{server} = ExecutionTime_{client} + Offset
\]

Total packet size: 14 + 9 = 23 bytes.

## 3.11 JOIN and JOIN_ACK

JOIN and JOIN_ACK are additional message types present in the current implementation.

- JOIN: Sent by a client to register with the server.
- JOIN_ACK: Sent by the server to acknowledge registration.

JOIN_ACK has a total packet size of 15 bytes according to the implementation handoff.

The exact payload definitions and JOIN packet size must be documented from the current protocol.py implementation before the final RFC is submitted.

## 3.12 Packet Size Summary

| Message | Header | Payload | Total |
|---|---:|---:|---:|
| SYNC_REQ | 14 bytes | 0 bytes | 14 bytes |
| SYNC_RESP | 14 bytes | 16 bytes | 30 bytes |
| EXECUTE_AT | 14 bytes | 10 bytes | 24 bytes |
| ACTION_CONFIRM | 14 bytes | 9 bytes | 23 bytes |
| JOIN | 14 bytes | To be verified | To be verified |
| JOIN_ACK | 14 bytes | 1 byte | 15 bytes |

The implementation defines:

```python
MAX_PACKET = 64
```

This establishes a maximum packet size of 64 bytes, leaving additional space for future protocol changes. It is below the project's 256-byte application payload limit.

## 3.13 Sample Packets

The following examples demonstrate the binary representation of the main message types.

**SYNC_REQ**

```text
01 01 00 01 02 00 00 00 00 00 00 0f 42 40
```

Size: 14 bytes.

**SYNC_RESP**

```text
01 02 00 01 02 00 00 00 00 00 00 0b 5e 28
00 00 00 00 00 0f 42 40
00 00 00 00 00 0b 4a a0
```

Size: 30 bytes.

**EXECUTE_AT**

```text
01 03 00 07 00 01 00 00 00 00 00 0b 5e 28
00 00 00 00 00 12 ff 48 01 01
```

Size: 24 bytes.

**ACTION_CONFIRM**

```text
01 04 00 07 02 00 00 00 00 00 00 17 93 28
00 ff ff ff ff ff fb 6c 20
```

Size: 23 bytes.

## 3.14 Error Handling

The protocol uses a custom exception called ProtocolError to handle invalid packets.

The unpack() function checks received packets and raises an error if:

- The packet is shorter than the header.
- The protocol version is incorrect.
- The message type is unsupported.
- The payload size does not match the expected size.

The implementation also includes self-tests to verify that valid messages can be packed and unpacked correctly and that invalid packets are rejected.

---

# 4. Communication Procedures

## 4.1 Client Registration

When a client starts, it sends a JOIN message to the server.

The server receives the registration request, records the client's address and identification information, and sends JOIN_ACK.

After receiving the acknowledgment, the client can continue with clock synchronization.

## 4.2 Clock Synchronization Procedure

The synchronization process uses four timestamps to estimate the clock difference between the client and the server.

1. The client records t1 and sends SYNC_REQ.
2. The server receives the request and records t2.
3. The server records t3 and sends SYNC_RESP containing t1_echo and t2.
4. The client receives the response and records t4.
5. The client calculates RTT and clock offset using the formulas in Section 3.8.
6. The client uses the calculated offset when converting scheduled server timestamps into local timestamps.

The synchronization process can be repeated to improve clock estimation.

## 4.3 Scheduled Action Procedure

After registering clients and performing synchronization, the server prepares a scheduled action.

1. The server selects an action and a future target timestamp.
2. The server constructs an EXECUTE_AT message.
3. The server broadcasts the command to the registered clients.
4. Each client extracts target_us and action.
5. Each client converts the server target time into its local clock domain.
6. The client waits until the scheduled execution time.
7. The client executes the action.

The current experiment configuration uses a 500 ms command lead time.

## 4.4 Late Command Handling

If an EXECUTE_AT message arrives after its target execution time, the client must drop the command instead of executing it late.

The client records a deadline miss and reports the result using ACTION_CONFIRM with STATUS_DEADLINE_MISS, where supported by the implementation.

## 4.5 Execution Confirmation

After executing an action, the client sends ACTION_CONFIRM containing:

- The actual execution timestamp.
- The execution status.
- The clock offset used by the client.

The server receives the confirmations and calculates execution divergence.

The server can then identify whether the clients executed the action within the required synchronization tolerance.

## 4.6 Shutdown

After the scheduled commands have been processed and the experiment is completed, the server and clients stop their execution loops and close their UDP sockets.

---

# 5. Reliability and Performance Features

## 5.1 Clock Offset Estimation

CDDAP estimates the difference between client and server clocks using the four-timestamp synchronization method.

The calculated offset is used to convert server timestamps into client timestamps.

The implementation initially selects the lowest-RTT sample from five startup synchronization rounds.

This helps reduce the effect of network queuing delays because lower-RTT samples are generally less affected by variable network delay.

## 5.2 Repeated EXECUTE_AT Messages

UDP does not guarantee packet delivery. Therefore, CDDAP supports sending repeated copies of EXECUTE_AT.

All copies of the same scheduled command use the same sequence number.

Clients use the sequence number to identify duplicates and prevent multiple executions of the same action.

The repeat mechanism is intended to improve command delivery under packet loss.

The current experiment configuration uses one copy by default. The exact retry count and retransmission interval should be documented if additional repetitions are enabled.

## 5.3 Duplicate Detection

Clients identify repeated commands using their sequence numbers.

When a command with an already-processed sequence number is received, the client should ignore it rather than executing the action again.

This prevents duplicate execution when the server sends repeated packets.

## 5.4 Deadline Handling

CDDAP uses future execution timestamps to allow clients to prepare before an action is executed.

If a command arrives after its target timestamp, the client drops it and records a deadline miss.

This prevents clients from executing outdated commands and introducing additional execution divergence.

## 5.5 Performance Limitations

The initial implementation uses only the lowest-RTT sample from five startup synchronization rounds.

Under variable network delay, this approach may not provide sufficiently accurate clock estimates.

The planned improvement for Member C's Milestone 2 is to introduce:

- Rolling-average clock offset estimation that favours low-RTT samples.
- Periodic clock synchronization.
- Improved deadline buffering and execution precision.

These improvements are intended to reduce divergence under jitter and other changing network conditions.

---

# 6. Experimental Evaluation Plan

## 6.1 Test Environment

Experiments are performed using the following environment:

| Component | Configuration |
|---|---|
| Operating System | Ubuntu on WSL2 |
| Host System | Windows |
| Python Version | Python 3.14.4 |
| Transport | UDP |
| Network Interface | Loopback (lo) |
| Server | One server process |
| Clients | Four client processes |
| Network Emulation | tc (iproute2) |
| Packet Capture | tcpdump |
| Packet Analysis | Wireshark / tshark |

The server and four clients run on the same machine using the loopback interface.

To test clock offset calculations, each client uses an artificial clock offset configured through FAKE_MS in run_baseline.py.

| Client | Injected Clock Offset |
|---|---:|
| Client 1 | +2300 ms |
| Client 2 | -1000 ms |
| Client 3 | 0 ms |
| Client 4 | +500 ms |

The experiment uses the following server configuration:

| Parameter | Value |
|---|---:|
| Command lead time | 500 ms |
| Time between commands | 200 ms |
| Default tolerance | 5 ms |
| EXECUTE_AT copies | 1 by default |
| Commands per run | 50 |
| Clients per run | 4 |

## 6.2 Network Test Scenarios

Four network scenarios are evaluated.

### Scenario 1: Baseline

No network impairment is applied.

```bash
# No netem configuration
```

Acceptance criterion: All clients should execute actions within ±5 ms of each other.

### Scenario 2: Symmetric Delay

A 50 ms network delay is introduced.

```bash
tc qdisc add dev lo root netem delay 50ms seed "$SEED"
```

Acceptance criterion: Execution divergence should remain within ±15 ms.

### Scenario 3: High Jitter

A 40 ms delay with 20 ms variation is introduced.

```bash
tc qdisc add dev lo root netem delay 40ms 20ms seed "$SEED"
```

Acceptance criterion: Execution divergence should remain within ±25 ms.

### Scenario 4: Bursty Packet Loss

The original project specification suggests:

```bash
loss 5% burst 10%
```

However, the installed tc netem implementation does not support the burst keyword in that syntax.

Therefore, the experiment uses the Gilbert-Elliott loss model:

```bash
tc qdisc add dev lo root netem loss gemodel 0.53% 10% seed "$SEED"
```

This provides a reproducible burst-loss model with an expected average packet-loss rate close to 5%.

Acceptance criterion: Clients must identify and drop EXECUTE_AT packets that arrive after their execution deadlines.

### Removing Network Emulation

Before applying a scenario and after completing an experiment, existing network emulation rules are removed using:

```bash
tc qdisc del dev "$DEV" root 2>/dev/null || true
```

The active configuration can be checked using:

```bash
tc qdisc show dev lo
```

## 6.3 Experiment Procedure

Each scenario follows the same procedure:

1. Apply the selected network impairment using netem.
2. Start packet capture using tcpdump.
3. Run run_baseline.py with the server and four clients.
4. Execute 50 scheduled commands.
5. Stop packet capture.
6. Save network queue statistics.
7. Remove the network impairment rule.
8. Store the experiment output.

Packet capture command:

```bash
sudo tcpdump -i lo -w <file>.pcap udp port 12000
```

## 6.4 Repetitions and Reproducibility

Each scenario is repeated five times.

The base seed is 100, and the seed formula is:

\[
Seed = BASE\_SEED + Run\_Number
\]

The seeds used are:

101, 102, 103, 104, 105.

The same seed sequence is used across all four scenarios to support reproducibility.

Each run produces:

- Client logs.
- Experiment results.
- One packet capture.
- Network emulation statistics.

## 6.5 Output Organization

The experiment outputs are organized as follows:

```text
results/
    <timestamp>_<scenario>_seed<N>_run<R>/
    pcaps/
        <scenario>_seed<N>_run<R>.pcap
        <scenario>_seed<N>_run<R>.tcstats.txt

logs/
    <scenario>_seed<N>_run<R>/
```

Each scenario produces five packet captures, exceeding the project requirement of at least two packet captures per scenario.

## 6.6 Metrics

The following metrics are collected:

| Metric | Description | Source |
|---|---|---|
| execution_divergence_ms | Difference between the latest and earliest client execution times for each command. | Execution logs and analyze.py |
| calculated_clock_offset | Clock offset estimated by each client. | client_N_sync.csv |
| deadline_miss_count | Number of commands dropped because their deadlines were missed. | commands.csv |
| rtt_variance | Variance of RTT measurements during synchronization. | client_N_sync.csv |

Two divergence measurements are available:

1. **Server-computed divergence:** Uses the clock offsets reported by clients to convert execution timestamps into server time.
2. **True divergence:** Uses the known injected clock offsets to reconstruct the actual execution times.

True divergence is used for the acceptance checks because all processes run on the same machine and share the same underlying system clock. It provides a more reliable measurement of the actual difference between client execution times.

## 6.7 Experiment Results

The following results were obtained on 7 December 2026, using five runs of 50 commands per scenario.

| Scenario | Minimum (ms) | Median (ms) | Maximum (ms) | Acceptance Limit | Result |
|---|---:|---:|---:|---:|---|
| Baseline | 0.02 | 0.08 | 0.93 | 5 ms | PASS |
| Delay 50 ms | 0.05 | 0.14 | 0.57 | 15 ms | PASS |
| High Jitter | 8.2 | 14.4 | 26.4 | 25 ms | FAIL |
| Bursty Loss | 0.02 | 0.37 | 0.75 | Late-packet handling | INFO |

### Baseline Results

The baseline scenario achieved a maximum true execution divergence of 0.93 ms.

This is within the required ±5 ms tolerance, showing that the clients can execute scheduled actions with very small differences under normal local network conditions.

### Symmetric Delay Results

The 50 ms delay scenario achieved a maximum divergence of 0.57 ms.

This is within the ±15 ms tolerance.

The results indicate that the synchronization mechanism can compensate for the introduced network delay under this test configuration.

### High Jitter Results

The high-jitter scenario achieved a maximum divergence of 26.4 ms, exceeding the ±25 ms acceptance limit.

The current implementation uses only the lowest-RTT sample from five startup synchronization rounds.

Variable network delay can make this estimate insufficiently accurate.

Rolling-average synchronization and periodic synchronization are planned improvements for Member C's Milestone 2.

The jitter experiment should be repeated after these improvements are integrated.

### Bursty Loss Results

The five loss-scenario runs recorded:

- Total packets sent: 3,465.
- Total packets dropped by netem: 173.
- Observed packet-loss rate: approximately 4.99%.
- Application deadline misses: 0.

The packet-drop statistics confirm that packet loss was actually introduced during testing.

No deadline misses were recorded in the tested runs, indicating that the observed packet loss did not cause missed execution deadlines in these experiments.

This result does not establish that every late-packet case is handled correctly; that behavior should also be verified with a test that deliberately delivers a command after its deadline.

---

# 7. Example Use Case Walkthrough

## 7.1 Scenario

The following example is taken from a real baseline experiment:

**Run:** 20261102_154414_baseline  
**Client:** Client 1  
**Injected clock offset:** +2300 ms  
**Command:** First scheduled command

The purpose of this example is to demonstrate how synchronization allows a client with an inaccurate local clock to execute an action at the server's requested time.

## 7.2 Clock Synchronization Trace

The client performs a synchronization exchange with the server.

The four timestamps from synchronization round 1 are:

| Step | Event | Clock | Timestamp (µs) |
|---|---|---|---:|
| t1 | Client sends SYNC_REQ | Client | 1793627057365292 |
| t2 | Server receives request | Server | 1793627055065375 |
| t3 | Server sends SYNC_RESP | Server | 1793627055065437 |
| t4 | Client receives response | Client | 1793627057365504 |

This synchronization round has an RTT of 150 µs.

**RTT calculation:**

\[
RTT=(t_4-t_1)-(t_3-t_2)
\]

\[
RTT=212-62=150\ \mu s
\]

**Offset calculation:**

\[
Offset=\frac{(t_2-t_1)+(t_3-t_4)}{2}
\]

\[
Offset=\frac{-2299917-2300067}{2}
\]

\[
Offset=-2299992\ \mu s
\]

The injected fake offset was +2300000 µs.

Therefore, the synchronization estimation error was only 8 µs.

The negative offset indicates that the client clock is ahead of the server clock.

## 7.3 Scheduled Command Trace

After synchronization, the server sends the first EXECUTE_AT command.

The target execution timestamp is:

\[
Target=1793627057607083\ \mu s
\]

The client converts the server timestamp into its local clock domain.

Using:

\[
ClientTime=ServerTime-Offset
\]

The converted target is:

\[
1793627057607083-(-2299992)
\]

\[
=1793627059907075\ \mu s
\]

The client waits until the converted target time and executes the action.

| Event | Clock | Value (µs) |
|---|---|---:|
| Server sends EXECUTE_AT | Server | Target: 1793627057607083 |
| Client converts target | Client | 1793627059907075 |
| Client executes action | Client | 1793627059907075 |
| Server converts reported execution time | Server | 1793627057607083 |

The client reports its actual execution timestamp using ACTION_CONFIRM.

The server adds the client's estimated offset to the reported execution timestamp.

The resulting server-time timestamp matches the scheduled target.

This demonstrates how CDDAP compensates for differences between client and server clocks to coordinate scheduled actions.

## 7.4 Packet Capture Evidence

Packet captures are collected using tcpdump and can be inspected using Wireshark or tshark.

The captures provide evidence of:

- Client registration.
- SYNC_REQ and SYNC_RESP exchanges.
- EXECUTE_AT broadcasts.
- ACTION_CONFIRM responses.
- Repeated commands, where enabled.
- Packet drops under network impairment.

A packet capture excerpt from a jitter or loss experiment should be included in the appendix to demonstrate the actual communication behavior.

---

# 8. Team Contributions and Responsibilities

The project is divided into four main areas to distribute the workload.

| Member | Role | Main Responsibilities |
|---|---|---|
| Member A | Protocol Architect and Documentation | protocol.py, protocol constants, message formats, pack/unpack functions, proposal, Mini-RFC, README and documentation. |
| Member B | Server Engineer | server.py, UDP server, client registry, SYNC_RESP handling, command broadcasting, ACTION_CONFIRM verification and logging. |
| Member C | Client and Clock-Sync Engineer | client.py, clock_sync.py, synchronization mathematics, clock offset estimation, scheduled execution, deadline buffering and duplicate detection. |
| Member D | Experiments and Analysis | run_baseline.py, run_experiments.sh, netem scripts, packet captures, experiment automation, analyze.py, result analysis and plots. |

---

# 9. References

1. CSE361 Computer Networks Major Task – Fall 2026, Project 3: CDDAP.
2. CDDAP Team Plan.
3. Linux tc-netem network emulation documentation.
4. Python struct module documentation.
5. Python socket module documentation.
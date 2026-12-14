# CDDAP Mini-RFC
## Coordinated Deadline-Driven Action Protocol 

**Protocol Version:** 1  
**Transport Protocol:** UDP  
**Time Unit:** Microseconds (µs)  
**Byte Order:** Big-endian  
**Project:** CSE361 Computer Networks – Fall 2026
**Team:**
| ID | Name | Role | Files |
|---|---|---|---|
| 24P0200 | Jana Karara | Protocol architect and documentation | protocol.py, proposal, Mini-RFC, README.txt, docs/ |
| 24P0232 | Laila Tarek | UDP server, server logging | server.py, logger.py |
| 24P0296 | Farida Ahmed | Client and clock-sync | client.py, clock_sync.py |
| 24P0125 | Natalie David | Experiments and analysis | run_experiments.sh, run_baseline.py, netem scripts, pcaps, analyze.py |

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

CDDAP estimates the difference between the client clock and the server clock using the four-timestamp synchronization method described in Section 3.8.

Each synchronization exchange produces:
- An RTT measurement.
- A clock offset estimate.

To reduce the effect of network delay and jitter, the client uses a rolling-average clock offset estimation mechanism.

The current implementation:
1. Stores the most recent 10 synchronization samples.
2. Sorts the samples according to their RTT.
3. Selects the 5 samples with the lowest RTT.
4. Calculates the average offset of these selected samples.
5. Uses the resulting offset to convert server execution timestamps into the client's local clock domain.

The rolling window automatically removes the oldest sample when a new sample is added after the window reaches its maximum size.

This approach gives more weight to synchronization samples that experienced lower network delay.

## 5.2 Periodic Clock Synchronization

Clients perform multiple synchronization exchanges to maintain an updated clock offset.

The current configuration uses:
- 5 initial synchronization rounds.
- 200 ms between the initial synchronization requests.
- 1 second between subsequent synchronization requests.
- A rolling window of 10 synchronization samples.

The client continues synchronization while waiting for scheduled commands.

This allows the offset estimate to be updated as network conditions change, rather than relying only on the initial synchronization exchanges.

## 5.3 Repeated EXECUTE_AT Messages

UDP does not guarantee packet delivery. CDDAP therefore supports sending multiple copies of the same EXECUTE_AT command to improve the probability of delivery.

The server supports a configurable number of copies using the `--repeats` argument.

All copies of the same scheduled command:
- Use the same sequence number.
- Contain the same target execution timestamp.
- Carry the same action.
- Use an increasing repeat_idx value.
- Set FLAG_REPEAT on copies after the first transmission.

The default configuration sends one copy. When multiple copies are enabled, the default interval between transmissions is 5 ms.

This mechanism is intended to reduce the effect of packet loss without causing the action to execute more than once.

## 5.4 Duplicate Detection

Clients maintain a collection of sequence numbers for EXECUTE_AT commands that have already been handled.

When a client receives a command whose sequence number is already in this collection, it ignores the packet.

This prevents repeated copies of the same command from creating multiple scheduled execution threads or executing the same action more than once.

## 5.5 Deadline Handling

CDDAP uses future execution timestamps to allow clients to prepare before an action is executed.

When an EXECUTE_AT packet arrives, the client converts the server target timestamp into its local clock domain using the current estimated offset.

If the converted target time has already passed when the packet is received:
1. The client drops the command.
2. Increments its deadline-miss counter.
3. Records the event in its packet and execution logs.
4. Sends ACTION_CONFIRM with STATUS_DEADLINE_MISS and FLAG_LATE.

If the command arrives before its deadline, the client schedules the action in a separate thread.

The client waits until the converted target time is reached. It sleeps while the remaining time is relatively large and uses a short busy-wait near the target to improve execution precision.

After execution, it sends ACTION_CONFIRM containing the actual local execution timestamp and the clock offset used.

## 5.6 Confirmation Reliability and Missing Responses

The server collects ACTION_CONFIRM messages for each scheduled command.

It waits until all expected clients respond or the configured confirmation grace period expires.

The default confirmation grace period is 300 ms after the scheduled target time.

If a client does not send a confirmation within this period, the server:
- Records the client as missing for that command.
- Logs a confirmation timeout.
- Continues processing subsequent commands.

This allows the experiment to continue even when a client fails to respond.

## 5.7 Adaptive Lead Time

The server also supports an optional adaptive lead-time mechanism.

When enabled using `--adaptive`:
- The lead time increases by 25% when a command has a deadline miss or missing confirmation.
- The lead time decreases by 10 ms when all clients respond successfully.
- The lead time is restricted to the range of 300–1000 ms.

This mechanism helps the server adjust the time available for command delivery according to observed execution results.

It is optional and is not enabled in the default experiment configuration.

## 5.8 Performance Limitations

Although CDDAP uses rolling-average clock synchronization and repeated command transmission, some limitations remain.

- UDP does not guarantee that every command or confirmation will arrive.
- Repeated transmissions improve delivery probability but cannot guarantee delivery.
- Clock offset estimates can still be affected by asymmetric network delays.
- High jitter can increase RTT variation and reduce the accuracy of individual synchronization samples.
- Missing confirmations may prevent the server from calculating execution divergence for a command.

These limitations are evaluated through the baseline, symmetric-delay, high-jitter, and bursty-loss experiments described in Section 6.

---


# 6. Experimental Evaluation Plan

## 6.1 Test Environment

Experiments are performed using the following environment:

| Component | Configuration |
|---|---|
| Operating System | Ubuntu on WSL2 |
| Host System | Windows |
| Python Version | Python 3.14.x (confirm exact version before submission) |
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

Four network scenarios are evaluated using Linux traffic control (tc) and the netem network emulator.

### Scenario 1: Baseline

No network impairment is applied.

```bash
# No netem configuration
```

Acceptance criterion: All clients should execute actions within 5 ms of each other.

### Scenario 2: Symmetric Delay

A fixed 50 ms network delay is introduced.

```bash
tc qdisc add dev lo root netem delay 50ms seed "$SEED"
```

Acceptance criterion: Execution divergence should remain within 15 ms.

### Scenario 3: High Jitter

A 40 ms delay with 20 ms variation is introduced.

```bash
tc qdisc add dev lo root netem delay 40ms 20ms seed "$SEED"
```

Acceptance criterion: Execution divergence should remain within 25 ms.

### Scenario 4: Bursty Packet Loss

The original project specification suggests a packet-loss scenario using:

```text
loss 5% burst 10%
```

The experiment script instead uses the Gilbert-Elliott loss model supported by the installed tc netem implementation:

```bash
tc qdisc add dev lo root netem loss gemodel 0.53% 10% seed "$SEED"
```

This configures a reproducible burst-loss experiment using the parameters specified in netem_apply.sh.

Acceptance criterion: Clients must identify and drop EXECUTE_AT packets that arrive after their execution deadlines. Missing confirmations must also be recorded by the server.

The loss scenario does not use a numeric execution-divergence acceptance limit in analyze.py. Its results are reported using deadline misses and missing confirmations.

### Removing Network Emulation

Before applying a scenario and after completing an experiment, existing network emulation rules are removed using:

```bash
tc qdisc del dev lo root 2>/dev/null || true
```

The active configuration can be checked using:

```bash
tc qdisc show dev lo
```

## 6.3 Experiment Procedure

Each scenario follows the same procedure:

1. Remove any previously configured network impairment.
2. Apply the selected network condition using netem.
3. Start packet capture using tcpdump on the loopback interface and UDP port 12000.
4. Run run_baseline.py to start one server and four clients.
5. Execute 50 scheduled commands.
6. Stop packet capture after the experiment finishes.
7. Save network emulation statistics using tc -s qdisc show.
8. Remove the network impairment rule.
9. Store the experiment output, client logs, and raw measurement CSVs.

The packet capture is started using:

```bash
sudo tcpdump -i lo -U -n -Z "$(id -un)" \
-w <file>.pcap "udp port 12000"
```

The -U option writes packets to the capture file immediately, while -Z ensures that the output file is owned by the current user.

## 6.4 Repetitions and Reproducibility

Each scenario is repeated five times, with 50 commands per run.

The base seed is 100, and the seed formula is:

\[
Seed = BASE\_SEED + Run\_Number
\]

The seeds used are:

101, 102, 103, 104, 105.

The same seed sequence is used across all four scenarios to support reproducibility.

The experiment script uses the following scenario order:

1. Baseline
2. Delay 50 ms
3. High Jitter
4. Bursty Loss

A total of 20 experiment runs are performed, producing 1,000 scheduled command measurements across the four scenarios.

Each run produces:
- Server execution measurements in commands.csv.
- Client standard-output logs.
- Client synchronization measurements.
- Client packet and execution measurements.
- One PCAP capture.
- Network emulation statistics.

## 6.5 Output Organization

The experiment outputs are organized as follows:

```text
results/
    <timestamp>_<scenario>_seed<N>_run<R>/
        commands.csv

    pcaps/
        <scenario>_seed<N>_run<R>.pcap
        <scenario>_seed<N>_run<R>.pcap.log
        <scenario>_seed<N>_run<R>.tcstats.txt

    summary.csv

logs/
    <scenario>_seed<N>_run<R>/
        client_1_stdout.txt
        client_1_sync.csv
        client_1_packets.csv
        ...
```

Five PCAP files are collected for each scenario, exceeding the project requirement of at least two packet captures per scenario.

The analyze.py script processes the raw CSV files and generates results/summary.csv.

## 6.6 Metrics

The following metrics are collected:

| Metric | Description | Source |
|---|---|---|
| Reported execution divergence | Difference between the latest and earliest client execution timestamps after applying the clients' reported clock offsets. | commands.csv |
| True execution divergence | Difference between the latest and earliest reconstructed actual client execution times. | client_N_packets.csv and analyze.py |
| Calculated clock offset | Clock offset estimated during synchronization. | client_N_sync.csv |
| Deadline misses | Number of commands dropped because their deadlines were missed. | commands.csv |
| Missing confirmations | Number of expected client confirmations not received by the server. | commands.csv |
| RTT variance | Variance of the recorded round-trip time measurements. | client_N_sync.csv |
| Clock offset estimation error | Difference between the selected synchronization sample's offset and the expected offset based on the injected clock value. | client_N_sync.csv and analyze.py |

Two execution-divergence measurements are available:

1. **Reported divergence:** Calculated by the server using the clock offsets reported by the clients.
2. **True divergence:** Reconstructed using the known artificial clock offsets injected into each client.

True divergence is calculated by removing each client's artificial clock offset from its recorded local execution timestamp, then calculating the difference between the latest and earliest execution times.

Since all processes run on the same machine, they share the underlying system clock. This allows the experiment to reconstruct actual execution times and evaluate synchronization independently of the clients' estimated clock offsets.

The analysis script also reports missing confirmations separately because a command with fewer than two execution confirmations cannot produce a meaningful divergence measurement.

## 6.7 Experiment Results

The following results were obtained from the five experiment runs per scenario, using 50 commands per run. The results were generated from results/summary.csv on 10 December 2026.

| Scenario | True Divergence Minimum (ms) | Median (ms) | Maximum (ms) | Acceptance Limit | Result |
|---|---:|---:|---:|---:|---|
| Baseline | 0.114 | 0.664 | 1.792 | 5 ms | PASS |
| Delay 50 ms | 0.179 | 0.544 | 1.753 | 15 ms | PASS |
| High Jitter | 1.112 | 6.426 | 15.869 | 25 ms | PASS |
| Bursty Loss | 0.021 | 0.559 | 1.154 | No numeric limit | INFO |

### Baseline Results

The baseline scenario achieved a maximum true execution divergence of 1.792 ms.

This is within the 5 ms acceptance limit, showing that the clients can execute scheduled actions with small differences under normal local network conditions.

All 250 scheduled commands across the five runs had valid divergence measurements, with no recorded deadline misses or missing confirmations.

### Symmetric Delay Results

The 50 ms delay scenario achieved a maximum true execution divergence of 1.753 ms.

This is within the 15 ms acceptance limit.

The results indicate that the synchronization mechanism can compensate for the introduced network delay under this test configuration.

All 250 scheduled commands had valid divergence measurements, with no recorded deadline misses or missing confirmations.

### High Jitter Results

The high-jitter scenario achieved a maximum true execution divergence of 15.869 ms.

This is within the 25 ms acceptance limit.

The results indicate that the current clock synchronization mechanism maintained execution divergence within the required tolerance under the tested jitter conditions.

All 250 scheduled commands had valid divergence measurements, with no recorded deadline misses or missing confirmations.

### Bursty Loss Results

The five loss-scenario runs produced the following results:

- Total scheduled commands: 250.
- Total missing client confirmations: 106.
- Commands without a valid divergence measurement: 24.
- Recorded deadline misses: 0.
- Maximum true divergence among commands with sufficient execution measurements: 1.154 ms.

Although the network emulator introduced packet loss, the experiment recorded missing confirmations from clients.

No application-level deadline misses were recorded. Therefore, these results demonstrate that the server records missing confirmations, but they do not demonstrate successful late-packet detection.

The loss scenario requires further testing to evaluate the effect of repeated EXECUTE_AT transmissions and to verify deadline handling under packet loss.

The loss results are therefore reported as informational rather than as a numerical PASS or FAIL.

---


# 7. Example Use Case Walkthrough

## 7.1 Scenario

This section demonstrates how CDDAP synchronizes a client whose local clock differs from the server clock and allows it to execute a scheduled action at the requested time.

The example is taken from an actual baseline experiment:

**Run:** `baseline_seed201_run1`  
**Client:** Client 1  
**Injected clock offset:** +2300 ms  
**Command:** First scheduled command (sequence number 1)

The client clock is artificially shifted 2300 ms ahead of the server clock. CDDAP uses clock synchronization to estimate this difference and convert the server's scheduled execution timestamp into the client's local clock domain.

## 7.2 Clock Synchronization Evidence

The client performs repeated synchronization exchanges with the server using `SYNC_REQ` and `SYNC_RESP` messages. Each exchange records four timestamps:

- \(t_1\): Client sends the synchronization request.
- \(t_2\): Server receives the request.
- \(t_3\): Server sends the synchronization response.
- \(t_4\): Client receives the response.

The client calculates the round-trip time and clock offset using:

\[
RTT=(t_4-t_1)-(t_3-t_2)
\]

\[
Offset=\frac{(t_2-t_1)+(t_3-t_4)}{2}
\]

For synchronization round 1, the recorded timestamps were:

| Timestamp | Value (µs) |
|---|---:|
| \(t_1\) | 1797248122250270 |
| \(t_2\) | 1797248119951165 |
| \(t_3\) | 1797248119951549 |
| \(t_4\) | 1797248122251617 |

The calculated RTT was **963 µs**, and the calculated clock offset was **−2,299,587 µs**. The negative offset indicates that the client's clock was approximately 2.3 seconds ahead of the server's clock.

Rather than relying on a single sample, the implementation maintains a rolling window and calculates a filtered offset using the five lowest-RTT samples. After synchronization round 5, the recorded filtered offset was **−2,296,717 µs**.

The client uses the offset to convert between its local clock and server time:

\[
ServerTime=ClientTime+Offset
\]

The synchronization CSV provides evidence of the measured timestamps, RTT values, individual offset estimates, and filtered offsets over repeated synchronization rounds.

## 7.3 Scheduled Command Trace

After synchronization, the server sends the first `EXECUTE_AT` command with sequence number 1.

The target execution timestamp recorded by the server was:

\[
Target_{server}=1797248122539052\ \mu s
\]

The client converts this server timestamp into its local clock domain using:

\[
ClientTarget=ServerTime-Offset
\]

For this command, the client execution log records an offset of **−2,299,339 µs**.

Therefore:

\[
ClientTarget=1797248122539052-(-2299339)
\]

\[
ClientTarget=1797248124838391\ \mu s
\]

The execution log records:

| Event | Clock | Timestamp (µs) |
|---|---|---:|
| Server scheduled target | Server | 1797248122539052 |
| Client converted target | Client | 1797248124838391 |
| Client actual execution | Client | 1797248124838392 |

The execution error is:

\[
Error=ActualExecution-TargetExecution
\]

\[
Error=1797248124838392-1797248124838391
\]

\[
Error=1\ \mu s
\]

The client therefore executed the action only **1 µs after its calculated target time**.

To compare the client's execution timestamp with the server's record, the client timestamp is converted back to server time:

\[
ServerExecution=ClientExecution+Offset
\]

\[
=1797248124838392-2299339
\]

\[
=1797248122539053\ \mu s
\]

This matches the server's recorded execution timestamp for Client 1 in `commands.csv`.

After execution, the client sends `ACTION_CONFIRM` to report its execution timestamp and the clock offset used.

This example demonstrates how CDDAP compensates for an artificial clock difference and schedules an action close to the requested execution time.

## 7.4 Packet Capture Evidence

Packet captures are collected using `tcpdump` and decoded using the `pcap_excerpt.py` utility.

The packet capture for `baseline_seed201_run1` is stored at:

`results/pcaps/baseline_seed201_run1.pcap`

The following excerpt shows Client 1's first synchronization exchange and its first scheduled command. The `t (ms)` column represents elapsed time since the beginning of packet capture, while the timestamps inside packet details are protocol timestamps in microseconds.

| Capture time (ms) | Direction | Message | Sequence | Details |
|---:|---|---|---:|---|
| 0.000 | Client → Server | SYNC_REQ | 1 | \(t_1=1797248122250270\) |
| 1.267 | Server → Client | SYNC_RESP | 1 | \(t_1\) echoed; \(t_2=1797248119951165\), \(t_3=1797248119951549\) |
| 2088.814 | Server → Client | EXECUTE_AT | 1 | Target = 1797248122539052 µs |
| 2589.898 | Client → Server | ACTION_CONFIRM | 1 | Status = 0; execution = 1797248124838392 µs; offset = −2299339 µs |

The packet capture confirms that the server sends the scheduled command with the same target timestamp recorded in `commands.csv`. The client subsequently sends an `ACTION_CONFIRM` containing the same execution timestamp and offset recorded in `client_1_exec.csv`.

The execution timestamp can also be converted back into server time:

\[
1797248124838392-2299339
=1797248122539053\ \mu s
\]

This agrees with the server's recorded execution timestamp of **1797248122539053 µs**.

Together, the packet capture, synchronization log, client execution log, and server command log provide consistent evidence of the complete synchronization and scheduled execution process.

---

# 8. Team Contributions and Responsibilities

The project is divided into four main areas to distribute the workload.

| Member | Role | Main Responsibilities |
|---|---|---|
| Jana Haytham Karara | Protocol Architect and Documentation | protocol.py, protocol constants, message formats, pack/unpack functions, proposal, Mini-RFC, README and documentation. |
| Laila Tarek | Server Engineer | server.py, UDP server, client registry, SYNC_RESP handling, command broadcasting, ACTION_CONFIRM verification and logging. |
| Farida Ahmed | Client and Clock-Sync Engineer | client.py, clock_sync.py, synchronization mathematics, clock offset estimation, scheduled execution, deadline buffering and duplicate detection. |
| Natalie David | Experiments and Analysis | run_baseline.py, run_experiments.sh, netem scripts, packet captures, experiment automation, analyze.py, result analysis and plots. |

---

# 9. References

1. CSE361 Computer Networks Major Task – Fall 2026, Project 3: CDDAP.
2. Linux tc-netem network emulation documentation.
3. Python struct module documentation.
4. Python socket module documentation.
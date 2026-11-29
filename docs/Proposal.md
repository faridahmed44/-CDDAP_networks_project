Coordinated Deadline-Driven Action Protocol (CDDAP)
Project Proposal 

1. Introduction and Motivation

CDDAP is a UDP-based protocol that makes several distributed clients perform an action at the same moment. A central server tells the clients when to act, and each client executes at that time on its own clock.

This is hard because client clocks differ from the server's, and the network adds delay, jitter and loss. Sending a command to everyone at once does not make them act at once. CDDAP solves this by measuring each client's clock offset and sending a future absolute timestamp instead of "do it now". The project measures how closely the clients can act together under different network conditions.

2. Objectives and Scope

Build a UDP server and four or more clients with a custom binary protocol.
Measure RTT and each client's clock offset relative to the server.
Schedule actions using future absolute timestamps (lead time 300 to 1000 ms).
Drop commands that arrive after their deadline and log a deadline miss.
Handle duplicate and lost packets.
Evaluate accuracy: ±5 ms on a LAN baseline, ±15 ms or better under delay.

Milestone 1: server and client prototype (join, clock sync, EXECUTE_AT, ACTION_CONFIRM), logging, baseline test script, Mini-RFC sections 1 to 3, README and demo video. 
Milestone 2: rolling-average offset, periodic sync, netem experiments, pcaps, CSV results, full RFC. Milestone 3 (Week 14): final RFC, report, slides and final video.

3. System Architecture

Server: registers clients, answers sync requests with timestamps, broadcasts EXECUTE_AT, collects ACTION_CONFIRM and measures divergence.
Clients: join, sync their clock, convert the target time to their own clock, wait, act, and report the real execution time.

Workflow:

Client sends JOIN; server replies JOIN_ACK (this is the INIT step).
Client sends SYNC_REQ; server replies SYNC_RESP. Client computes RTT and offset (DATA step).
Server sends EXECUTE_AT with target = now + lead time.
Client converts the target to its local clock and waits. If the target already passed, it drops the packet and logs a deadline miss.
Client executes and sends ACTION_CONFIRM with its execution time.

4. Protocol Design and Message Format

Every message has a fixed 14-byte header (big-endian, struct "!B B H B B Q") plus a small payload. Maximum packet size is 64 bytes (limit: 256).

Field	Size	Description
Version	1 byte	Protocol version (1)
Message Type	1 byte	Message identifier
Sequence Number	2 bytes	Matches replies, detects duplicates
Client ID	1 byte	Client identifier (0 = server)
Flags	1 byte	REPEAT (redundant copy), LATE (deadline missed)
Timestamp	8 bytes	Microseconds since epoch

Six message types: JOIN, JOIN_ACK, SYNC_REQ, SYNC_RESP, EXECUTE_AT, ACTION_CONFIRM. Timestamps use 64-bit microseconds (time.time_ns() // 1000).

Original mechanisms

Redundant EXECUTE_AT: the server can send several copies with the same sequence number; clients execute once and ignore duplicates.
Adaptive lead time: the server increases the lead time after deadline misses and slowly reduces it otherwise.
Clients prefer the lowest-RTT sync sample, since it is the least affected by queuing delay.

5. Clock Synchronization

Four timestamps: t1 (client sends), t2 (server receives), t3 (server sends), t4 (client receives).

RTT = (t4 − t1) − (t3 − t2)

Offset = ((t2 − t1) + (t3 − t4)) / 2, so ServerTime = ClientTime + Offset.

Example: t1=1000, t2=740, t3=745, t4=1085 ms gives RTT 80 ms and offset −300 ms (client clock is 300 ms ahead). On one machine we test this by adding a fake clock error (--fake-offset-ms) and checking that the computed offset matches.

6. Reliability and Deadline Handling

UDP may lose, duplicate or delay packets. Lost sync replies time out and the round is counted as lost. Duplicate EXECUTE_AT packets are ignored by sequence number. A command that arrives after its target time is dropped, logged as a deadline miss, and reported to the server with STATUS_DEADLINE_MISS. The server marks a command as failed if a client misses or never confirms.

7. Experimental Evaluation

Four clients, 50 commands per run, at least 5 repeats, Linux tc netem, captures with Wireshark or tcpdump, results in CSV.

Scenario	netem	Target
Baseline LAN	none	within ±5 ms
Symmetric delay	delay 50ms	within ±15 ms
High jitter	delay 40ms 20ms	within ±25 ms (rolling average, Milestone 2)
Bursty loss	loss 5% burst 10%	late packets detected and dropped

Metrics: execution divergence, calculated clock offset, deadline miss count, RTT variance.

8. Current Status and Expected Outcome

The Milestone 1 prototype runs with four clients on localhost. run_baseline.py starts the server and clients, sends 50 commands with different fake clock errors, and checks that all clients act within ±5 ms. Logs are written as CSV. The expected outcome is a working protocol, reproducible test scripts, a full Mini-RFC and a report that explains where accuracy is lost under delay, jitter and loss.
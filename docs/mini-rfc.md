# CDDAP Mini-RFC
## Clock Distribution and Distributed Action Protocol

**Protocol Version:** 1  
**Transport Protocol:** UDP  
**Time Unit:** Microseconds (µs)  
**Byte Order:** Big-endian

## 1. Introduction

### 1.1 Project Overview

CDDAP is a communication protocol designed to help a server and multiple clients synchronize their clocks and execute scheduled actions at nearly the same time.

The main challenge is that the clients communicate over a network, where packets may be delayed or lost. This can cause clients to execute an action at different times.

To solve this problem, CDDAP uses clock synchronization messages to help clients estimate the difference between their clocks and the server's clock. The server can then send scheduled actions, and clients can report whether they executed them successfully.

### 1.2 Main Goals

The protocol is designed to:

- Synchronize all client clocks with the server.
- Allow the server to schedule actions for a specific time.
- Reduce the effect of packet loss by sending repeated action messages.
- Prevent clients from executing the same action more than once.
- Allow clients to send confirmation messages after execution.

### 1.3 Communication Overview

The server acts as the main reference for time and controls the scheduled actions. Clients first synchronize their clocks with the server, then wait for scheduled commands.

The communication uses UDP because it has low overhead and is suitable for fast communication. However, since UDP does not guarantee that packets will arrive, the protocol uses additional mechanisms to improve reliability.

---

## 2. Packet Structure

Every CDDAP message consists of two parts:

1. **Header:** Contains general information about the message.
2. **Payload:** Contains additional information depending on the message type.

### 2.1 Header Format

The header has a fixed size of **14 bytes**.

| Field | Data Type | Size | Offset | Description |
|---|---|---:|---:|---|
| `version` | uint8 | 1 byte | 0 | Protocol version (currently 1). |
| `msg_type` | uint8 | 1 byte | 1 | Defines the type of message. |
| `seq` | uint16 | 2 bytes | 2 | Message sequence number. |
| `client_id` | uint8 | 1 byte | 4 | Identifies the client. 0 is used for the server or an unassigned client. |
| `flags` | uint8 | 1 byte | 5 | Contains extra information about the message. |
| `timestamp_us` | uint64 | 8 bytes | 6 | Timestamp in microseconds. |

**Total size: 14 bytes.**

### 2.2 Header Encoding

The header is encoded using Python's `struct` module:

```python
HEADER = struct.Struct("!B B H B B Q")
```

The `!` means that all values are stored in big-endian order (network byte order).

| Symbol | Meaning | Size |
|---|---|---:|
| `B` | Unsigned 8-bit integer | 1 byte |
| `H` | Unsigned 16-bit integer | 2 bytes |
| `Q` | Unsigned 64-bit integer | 8 bytes |

### 2.3 Flags

The flags field is used to indicate additional information about a message.

| Flag | Value | Description |
|---|---|---|
| `FLAG_REPEAT` | `0x01` | Indicates that an `EXECUTE_AT` message is a repeated copy of the same command. |
| `FLAG_LATE` | `0x02` | Indicates that the client missed the execution deadline. |

### 2.4 Sequence Number

The sequence number (`seq`) is used to identify messages.

For example, when the server sends multiple copies of the same scheduled action, all copies use the same sequence number. This helps the client recognize that they belong to the same command and avoid executing it multiple times.

The sequence number is a 16-bit unsigned integer, so its range is 0 to 65535.

### 2.5 Timestamp

All timestamps are stored as unsigned 64-bit integers and measured in microseconds.

The timestamp field has a different meaning depending on the message:

- `SYNC_REQ`: Time when the client sends the request.
- `SYNC_RESP`: Time when the server sends the response.
- `EXECUTE_AT`: Time when the server sends the command.
- `ACTION_CONFIRM`: Actual time when the client executes the action.

The timestamps are generated using:

```python
time.time_ns() // 1000
```

---

## 3. Message Types

CDDAP uses four main message types.

| Message | Value | Direction | Purpose |
|---|---:|---|---|
| `SYNC_REQ` | 1 | Client → Server | Requests clock synchronization. |
| `SYNC_RESP` | 2 | Server → Client | Sends the timestamps needed for synchronization. |
| `EXECUTE_AT` | 3 | Server → Clients | Sends a scheduled action. |
| `ACTION_CONFIRM` | 4 | Client → Server | Reports the result of an action. |

### 3.1 SYNC_REQ

The client sends this message to request synchronization with the server.

- **Direction:** Client → Server
- **Header timestamp:** `t1`, the time when the client sends the request.
- **Payload:** No payload.

```python
PAYLOADS[SYNC_REQ] = struct.Struct("!")
```

The message only contains the 14-byte header.

**Total packet size: 14 bytes.**

### 3.2 SYNC_RESP

After receiving a synchronization request, the server sends this response to the client.

- **Direction:** Server → Client
- **Header timestamp:** `t3`, the time when the server sends the response.

The payload contains:

| Field | Data Type | Size | Description |
|---|---|---:|---|
| `t1_echo` | uint64 | 8 bytes | The original client send time received from the request. |
| `t2` | uint64 | 8 bytes | The time when the server received the request. |

The payload is encoded using:

```python
struct.Struct("!QQ")
```

The client uses four timestamps to estimate the clock difference and network delay:

- `t1`: Client sends the request.
- `t2`: Server receives the request.
- `t3`: Server sends the response.
- `t4`: Client receives the response.

**Clock offset calculation:**

\[
Offset = \frac{(t_2-t_1)+(t_3-t_4)}{2}
\]

**Round-trip time (RTT) calculation:**

\[
RTT=(t_4-t_1)-(t_3-t_2)
\]

These calculations assume that the network delay in both directions is approximately equal.

**Total packet size: 14 + 16 = 30 bytes.**

### 3.3 EXECUTE_AT

The server uses this message to tell clients when to execute a specific action.

- **Direction:** Server → Clients
- **Header timestamp:** Time when the server sends the message.

The payload contains:

| Field | Data Type | Size | Description |
|---|---|---:|---|
| `target_us` | uint64 | 8 bytes | The scheduled execution time according to the server clock. |
| `action` | uint8 | 1 byte | The action that the client should execute. |
| `repeat_idx` | uint8 | 1 byte | Indicates which copy of the command this is. |

The payload is encoded using:

```python
struct.Struct("!QBB")
```

**Available actions:**

| Action | Value | Meaning |
|---|---:|---|
| `ACTION_NOP` | 0 | Do nothing. |
| `ACTION_FIRE` | 1 | Execute the scheduled action. |

**Handling repeated messages:**

Since UDP packets can be lost, the server can send more than one copy of the same command.

To handle this:

- All copies have the same sequence number.
- The first copy has `repeat_idx = 0`.
- Each additional copy has an increased `repeat_idx`.
- Repeated copies use `FLAG_REPEAT`.
- The client should execute the action only once, even if it receives multiple copies.

**Total packet size: 14 + 10 = 24 bytes.**

### 3.4 ACTION_CONFIRM

After receiving and executing a scheduled action, the client sends this message to inform the server about the result.

- **Direction:** Client → Server
- **Header timestamp:** Actual execution time according to the client's clock.

The payload contains:

| Field | Data Type | Size | Description |
|---|---|---:|---|
| `status` | uint8 | 1 byte | Indicates whether the action was successful or late. |
| `offset_us` | int64 | 8 bytes | Clock offset used by the client. |

The payload is encoded using:

```python
struct.Struct("!Bq")
```

**Available status values:**

| Status | Value | Meaning |
|---|---:|---|
| `STATUS_OK` | 0 | Action was executed successfully. |
| `STATUS_DEADLINE_MISS` | 1 | The client missed the execution deadline. |

The offset is a signed value because the client clock can be either ahead of or behind the server clock.

In our implementation, the offset follows this rule:

\[
ServerTime = ClientTime + Offset
\]

For example, if the client clock is 300,000 microseconds ahead of the server clock, the offset will be -300,000 microseconds.

The server can use the reported offset to convert the client's execution time into server time:

\[
ExecutionTime_{server} = ExecutionTime_{client} + Offset
\]

**Total packet size: 14 + 9 = 23 bytes.**

---

## 4. Packet Size Summary

The following table shows the total size of each message, including its header and payload.

| Message | Header | Payload | Total |
|---|---:|---:|---:|
| `SYNC_REQ` | 14 bytes | 0 bytes | 14 bytes |
| `SYNC_RESP` | 14 bytes | 16 bytes | 30 bytes |
| `EXECUTE_AT` | 14 bytes | 10 bytes | 24 bytes |
| `ACTION_CONFIRM` | 14 bytes | 9 bytes | 23 bytes |

The implementation also defines:

```python
MAX_PACKET = 64
```

This sets a maximum packet size of 64 bytes, leaving some extra space for possible future changes.

---

## 5. Sample Packets

The following examples are taken from the self-test section in `protocol.py`. They show how the messages look after being converted into hexadecimal bytes.

### 5.1 SYNC_REQ

```python
Message(
    SYNC_REQ,
    seq=1,
    client_id=2,
    timestamp_us=1000000
)
```

Hex representation:

```text
01 01 00 01 02 00 00 00 00 00 00 0f 42 40
```

**Size: 14 bytes.**

### 5.2 SYNC_RESP

```python
Message(
    SYNC_RESP,
    seq=1,
    client_id=2,
    timestamp_us=745000,
    t1_echo_us=1000000,
    t2_us=740000
)
```

Hex representation:

```text
01 02 00 01 02 00 00 00 00 00 00 0b 5e 28
00 00 00 00 00 0f 42 40
00 00 00 00 00 0b 4a a0
```

**Size: 30 bytes.**

### 5.3 EXECUTE_AT

```python
Message(
    EXECUTE_AT,
    seq=7,
    timestamp_us=745000,
    target_us=1245000,
    action=ACTION_FIRE,
    repeat_idx=1,
    flags=FLAG_REPEAT
)
```

Hex representation:

```text
01 03 00 07 00 01 00 00 00 00 00 0b 5e 28
00 00 00 00 00 12 ff 48 01 01
```

**Size: 24 bytes.**

### 5.4 ACTION_CONFIRM

```python
Message(
    ACTION_CONFIRM,
    seq=7,
    client_id=2,
    timestamp_us=1545000,
    status=STATUS_OK,
    offset_us=-300000
)
```

Hex representation:

```text
01 04 00 07 02 00 00 00 00 00 00 17 93 28
00 ff ff ff ff ff fb 6c 20
```

**Size: 23 bytes.**

---

## 6. Error Handling

The protocol uses a custom exception called `ProtocolError` to handle invalid packets.

The `unpack()` function checks the received packet before processing it. It raises an error if:

- The packet is shorter than the header.
- The protocol version is incorrect.
- The message type is not supported.
- The payload size does not match the expected size.

The project also includes a self-test that checks whether valid messages can be packed and unpacked correctly and whether invalid packets are rejected.

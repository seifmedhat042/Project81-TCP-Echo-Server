# Project 81 — Concurrent TCP Echo Server (Go)

**Systems Programming · Project Catalog #81 · Intermediate**

A raw TCP byte-stream echo server written in Go, with a local browser dashboard for interactive testing and concurrent load measurement. The server echoes each received byte unchanged and demonstrates correct socket I/O, timeouts, concurrency control, admission control, and graceful process shutdown.

## 1. Features

### TCP server
- Configurable TCP listener (default `0.0.0.0:8080`).
- Exact byte-for-byte echoing for arbitrary TCP payloads; the server does not assume that one `Read` equals one application message.
- A 4 KiB read buffer and a `writeAll` loop that continues until the complete chunk has been written.
- Per-connection read and write deadlines (default idle timeout: 10 seconds).
- One Go goroutine per accepted client, protected by a `sync.WaitGroup` and concurrency-safe counters.
- Graceful `SIGINT` / `SIGTERM` shutdown: stop accepting, close active sockets, wait for session cleanup, and print a final server summary.

### Meaningful systems extension: connection admission control
- **Per-IP Token Bucket:** each source IP receives a configurable burst of connection tokens. A token is consumed when a new connection is admitted and replenished continuously at the configured rate.
- **Bounded active sessions:** a semaphore caps the maximum number of simultaneous client sessions, preventing unbounded goroutine and socket growth.
- Stale per-IP buckets are periodically removed to prevent the limiter's bookkeeping map from growing indefinitely.
- Rejected connections are closed immediately and counted separately in the server summary.

Default admission settings: `128` active clients, token-bucket burst `20`, and refill rate `5` new connections per second per IP.

### ECHO//PULSE dashboard
- Python standard-library HTTP bridge bound to `127.0.0.1` only; opens the dashboard in Edge/Chrome app mode when available, otherwise in the default browser.
- Connect/disconnect controls, custom text, UTF-8/Arabic and JSON examples, 32 KiB and 128 KiB payload presets.
- Verified byte counters, round-trip latency graph, live connection status, and a hex/ASCII payload inspector.
- **Concurrent Load Benchmark:** creates independent TCP client connections, verifies every echoed byte, and reports completed/failed requests, throughput, requests per second, and P50/P95/P99 latency.
- Request-size and benchmark-workload validation; the dashboard does not use mocked server responses.

## 2. Project Structure

```text
Project81_TCP_Echo_Server_Go/
├── src/
│   ├── server.go             # TCP server, deadlines, token bucket, shutdown
│   └── server_test.go        # Go unit tests for config and admission algorithm
├── gui/
│   └── tcp_client_gui.py     # Local Python bridge + HTML/CSS/JS dashboard
├── tests/
│   ├── test_server.py        # TCP integration and edge-case tests
│   └── test_gui.py           # Dashboard bridge and load-test integration tests
├── report/
│   ├── Project_81_Final_Report_With_Screenshots.docx
│   ├── Project_81_Report_Go.docx       # Original report version
│   ├── architecture.png
│   └── screenshots/                    # Runtime and test evidence
├── go.mod
├── Makefile
├── build_windows.bat
├── .gitignore
└── README.md
```

## 3. Requirements

- Go `1.21` or newer.
- Python `3.10` or newer (standard library only).
- A modern browser. Microsoft Edge and Google Chrome are supported; the default browser is used as a fallback.

No third-party Go modules or Python packages are required.

## 4. Build and Run

### Windows (PowerShell / CMD)

```bat
build_windows.bat
server.exe
```

Start the dashboard in a second terminal:

```bat
python gui\tcp_client_gui.py
```

### Linux / macOS

```bash
make build
./server
```

Start the dashboard in a second terminal:

```bash
python3 gui/tcp_client_gui.py
```

The dashboard prints the local URL when it starts. It listens on the loopback interface only and does not need to be exposed to the network.

## 5. Server Configuration

The server accepts optional positional arguments in this order:

```text
server [port] [timeout_sec] [max_clients] [rate_burst] [rate_per_sec]
```

| Argument | Default | Meaning |
|---|---:|---|
| `port` | `8080` | TCP listening port (`1–65535`) |
| `timeout_sec` | `10` | Per-client read/write deadline (`1–3600` seconds) |
| `max_clients` | `128` | Maximum simultaneous client sessions (`1–10000`) |
| `rate_burst` | `20` | Initial token capacity for each source IP |
| `rate_per_sec` | `5` | Tokens replenished per second for each source IP |

Example (Windows):

```bat
server.exe 9000 15 64 12 3
```

Example (Linux / macOS):

```bash
./server 9000 15 64 12 3
```

This example listens on port `9000`, uses a 15-second socket deadline, allows up to 64 active sessions, and permits a burst of 12 new connections per IP with 3 tokens replenished per second.

The dashboard's **Expected Idle Timeout** is only a client-side countdown estimate. The actual timeout is configured when the server starts; changing that dashboard field does not reconfigure a running server.

## 6. Use the Dashboard

1. Start the Go server.
2. Run `python gui/tcp_client_gui.py` (or `python3` on Linux/macOS).
3. Enter the server host and port, then choose **Connect Server**.
4. Send a custom payload or use the UTF-8, JSON, 32 KiB, and 128 KiB presets.
5. Open **Hex + ASCII Frame Dump** to inspect the returned bytes.
6. Use **Concurrent Load Benchmark** to run independent clients against the actual Go server. The default workload is 8 clients × 10 requests × 16 KiB.
7. Compare throughput and P50/P95/P99 latency. A successful run reports all requests completed and integrity verified.

## 7. Tests

Build first, then run the full reproducible suite:

```bash
# Linux / macOS
make test

# Windows (after build_windows.bat)
go test ./...
python tests\test_server.py
python tests\test_gui.py
```

Coverage includes:
- Go unit tests for token-bucket burst/refill behavior, per-IP isolation, CLI defaults/overrides, and invalid configuration.
- ASCII and UTF-8 echo integrity.
- Fragmented transmission of a 64 KiB random payload.
- Eight simultaneous client sessions.
- Idle timeout and TCP half-close behavior.
- Invalid CLI argument rejection.
- End-to-end per-IP rate-limit rejection and maximum active-client enforcement.
- Graceful shutdown and final summary output.
- Dashboard serving, connect/send/status/disconnect, concurrent load benchmark integrity, request validation, and oversized-body rejection.

## 8. Design Notes and Limitations

- TCP is a byte stream. The server echoes each chunk as it is read; it does not provide message boundaries or line framing.
- The token bucket limits **new connections**, not bytes per second or the rate of messages on an established connection.
- The server binds to all IPv4 interfaces by default. Use the host firewall and trusted network settings when exposing it beyond a local development machine.
- The echo protocol is intentionally unencrypted and unauthenticated; TLS, application-level framing, and authentication are outside this project's scope.
- The dashboard is a local client/control panel. The Go TCP server remains the actual system under test.

## 9. Final Report and Evidence

The completed course report, including the nine supplied runtime/test screenshots, is available at:

- `report/Project_81_Final_Report_With_Screenshots.docx`
- `report/screenshots/` contains the original screenshot evidence files.

The report records the observed test outcomes: 9 Go/TCP integration tests and 5 GUI bridge integration tests passed in the captured run. Re-run the commands in Section 7 to verify the current checkout.

## 10. Course Alignment

The implementation covers the Project Catalog #81 brief: TCP echoing, partial reads/writes, timeouts, and graceful shutdown. The additional Token Bucket admission algorithm, active-session bound, reproducible integration tests, and concurrency benchmark extend the implementation without changing the raw TCP echo protocol.

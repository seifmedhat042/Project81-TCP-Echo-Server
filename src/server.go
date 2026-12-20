// Project 81: Concurrent TCP Echo Server with per-IP admission control.
// The data plane remains a raw TCP byte-stream echo server. New connections
// are protected by a token bucket, while a semaphore bounds active sessions.
package main

import (
	"errors"
	"fmt"
	"io"
	"math"
	"net"
	"os"
	"os/signal"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
)

const (
	defaultPort          = 8080
	defaultTimeoutSec    = 10
	defaultMaxClients    = 128
	defaultRateBurst     = 20
	defaultRatePerSecond = 5.0
	bufferSize           = 4096
)

type Config struct {
	Port          int
	TimeoutSec    int
	MaxClients    int
	RateBurst     int
	RatePerSecond float64
}

func defaultConfig() Config {
	return Config{
		Port:          defaultPort,
		TimeoutSec:    defaultTimeoutSec,
		MaxClients:    defaultMaxClients,
		RateBurst:     defaultRateBurst,
		RatePerSecond: defaultRatePerSecond,
	}
}

// parseConfig preserves the original [port] [timeout_sec] CLI arguments and
// adds [max_clients] [rate_burst] [rate_per_sec] as optional system controls.
func parseConfig(args []string) (Config, error) {
	cfg := defaultConfig()
	if len(args) > 6 {
		return Config{}, fmt.Errorf("too many arguments")
	}

	parseInt := func(index int, name string, min, max int, target *int) error {
		if len(args) <= index {
			return nil
		}
		value, err := strconv.Atoi(args[index])
		if err != nil || value < min || value > max {
			return fmt.Errorf("invalid %s %q: must be between %d and %d", name, args[index], min, max)
		}
		*target = value
		return nil
	}

	if err := parseInt(1, "port", 1, 65535, &cfg.Port); err != nil {
		return Config{}, err
	}
	if err := parseInt(2, "timeout", 1, 3600, &cfg.TimeoutSec); err != nil {
		return Config{}, err
	}
	if err := parseInt(3, "max_clients", 1, 10000, &cfg.MaxClients); err != nil {
		return Config{}, err
	}
	if err := parseInt(4, "rate_burst", 1, 100000, &cfg.RateBurst); err != nil {
		return Config{}, err
	}
	if len(args) > 5 {
		rate, err := strconv.ParseFloat(args[5], 64)
		if err != nil || math.IsNaN(rate) || math.IsInf(rate, 0) || rate <= 0 || rate > 100000 {
			return Config{}, fmt.Errorf("invalid rate_per_sec %q: must be greater than 0 and at most 100000", args[5])
		}
		cfg.RatePerSecond = rate
	}
	return cfg, nil
}

// writeAll guarantees that every byte read from the peer is written back.
// net.Conn.Write is allowed to complete fewer bytes than requested.
func writeAll(conn net.Conn, data []byte, timeout time.Duration) error {
	totalWritten := 0
	for totalWritten < len(data) {
		if err := conn.SetWriteDeadline(time.Now().Add(timeout)); err != nil {
			return err
		}
		n, err := conn.Write(data[totalWritten:])
		if n > 0 {
			totalWritten += n
		}
		if err != nil {
			return err
		}
		if n == 0 {
			return io.ErrShortWrite
		}
	}
	return nil
}

type tokenBucket struct {
	tokens     float64
	lastRefill time.Time
	lastSeen   time.Time
}

// ipRateLimiter implements one token bucket per source IP. A successful
// connection consumes one token; tokens are replenished continuously.
type ipRateLimiter struct {
	mu           sync.Mutex
	buckets      map[string]*tokenBucket
	capacity     float64
	refillPerSec float64
	lastCleanup  time.Time
}

func newIPRateLimiter(capacity int, refillPerSecond float64) *ipRateLimiter {
	return &ipRateLimiter{
		buckets:      make(map[string]*tokenBucket),
		capacity:     float64(capacity),
		refillPerSec: refillPerSecond,
	}
}

func (r *ipRateLimiter) allow(ip string) bool {
	return r.allowAt(ip, time.Now())
}

// allowAt is separated from allow so refill behavior can be unit-tested with
// a deterministic clock and no sleeps.
func (r *ipRateLimiter) allowAt(ip string, now time.Time) bool {
	r.mu.Lock()
	defer r.mu.Unlock()

	if now.Sub(r.lastCleanup) >= time.Minute {
		for key, bucket := range r.buckets {
			if now.Sub(bucket.lastSeen) > 10*time.Minute {
				delete(r.buckets, key)
			}
		}
		r.lastCleanup = now
	}

	bucket, exists := r.buckets[ip]
	if !exists {
		bucket = &tokenBucket{tokens: r.capacity, lastRefill: now, lastSeen: now}
		r.buckets[ip] = bucket
	} else {
		elapsed := now.Sub(bucket.lastRefill).Seconds()
		if elapsed > 0 {
			bucket.tokens = math.Min(r.capacity, bucket.tokens+elapsed*r.refillPerSec)
		}
		bucket.lastRefill = now
		bucket.lastSeen = now
	}

	if bucket.tokens < 1 {
		return false
	}
	bucket.tokens--
	return true
}

func clientIP(remoteAddr string) string {
	host, _, err := net.SplitHostPort(remoteAddr)
	if err != nil {
		return remoteAddr
	}
	return strings.Trim(host, "[]")
}

func handleClient(
	conn net.Conn,
	timeout time.Duration,
	activeClients *atomic.Int32,
	serverBytes *atomic.Uint64,
) {
	active := activeClients.Add(1)
	defer activeClients.Add(-1)

	remoteAddr := conn.RemoteAddr().String()
	fmt.Printf("\n[CONNECT] %s (active=%d)\n", remoteAddr, active)
	defer func() {
		_ = conn.Close()
		fmt.Printf("[CLOSED] %s\n", remoteAddr)
	}()

	buf := make([]byte, bufferSize)
	var clientBytes uint64
	for {
		if err := conn.SetReadDeadline(time.Now().Add(timeout)); err != nil {
			fmt.Printf("[ERROR] SetReadDeadline %s: %v\n", remoteAddr, err)
			return
		}

		n, readErr := conn.Read(buf)
		if n > 0 {
			if writeErr := writeAll(conn, buf[:n], timeout); writeErr != nil {
				var netErr net.Error
				if errors.As(writeErr, &netErr) && netErr.Timeout() {
					fmt.Printf("[TIMEOUT] write %s\n", remoteAddr)
				} else {
					fmt.Printf("[ERROR] write %s: %v\n", remoteAddr, writeErr)
				}
				return
			}
			clientBytes += uint64(n)
			serverBytes.Add(uint64(n))
		}

		if readErr != nil {
			var netErr net.Error
			switch {
			case errors.As(readErr, &netErr) && netErr.Timeout():
				fmt.Printf("[TIMEOUT] %s idle for %s\n", remoteAddr, timeout)
			case errors.Is(readErr, io.EOF):
				fmt.Printf("[INFO] %s disconnected; echoed=%d bytes\n", remoteAddr, clientBytes)
			case errors.Is(readErr, net.ErrClosed):
				fmt.Printf("[INFO] %s closed during shutdown\n", remoteAddr)
			default:
				fmt.Printf("[ERROR] read %s: %v\n", remoteAddr, readErr)
			}
			return
		}
	}
}

func main() {
	cfg, err := parseConfig(os.Args)
	if err != nil {
		fmt.Fprintf(os.Stderr, "Error: %v\nUsage: %s [port] [timeout_sec] [max_clients] [rate_burst] [rate_per_sec]\n", err, os.Args[0])
		os.Exit(1)
	}

	timeout := time.Duration(cfg.TimeoutSec) * time.Second
	listenAddr := fmt.Sprintf("0.0.0.0:%d", cfg.Port)
	listener, err := net.Listen("tcp", listenAddr)
	if err != nil {
		fmt.Fprintf(os.Stderr, "[ERROR] Failed to bind/listen on %s: %v\n", listenAddr, err)
		os.Exit(1)
	}
	defer listener.Close()

	fmt.Println("====================================================")
	fmt.Printf("  TCP Echo Server (Go) listening on %s\n", listenAddr)
	fmt.Printf("  Client Idle Timeout : %s\n", timeout)
	fmt.Printf("  Max Active Clients  : %d\n", cfg.MaxClients)
	fmt.Printf("  Per-IP Connect Limit: burst=%d, refill=%.2f/sec\n", cfg.RateBurst, cfg.RatePerSecond)
	fmt.Println("  Press Ctrl+C to trigger graceful shutdown")
	fmt.Println("====================================================")

	var wg sync.WaitGroup
	var activeClients atomic.Int32
	var totalBytes atomic.Uint64
	var accepted atomic.Uint64
	var rateRejected atomic.Uint64
	var capacityRejected atomic.Uint64
	var shuttingDown atomic.Bool

	// The semaphore bounds goroutine/socket usage even under heavy connection load.
	clientSlots := make(chan struct{}, cfg.MaxClients)
	limiter := newIPRateLimiter(cfg.RateBurst, cfg.RatePerSecond)

	var connMu sync.Mutex
	activeConns := make(map[net.Conn]struct{})

	sigChan := make(chan os.Signal, 1)
	signal.Notify(sigChan, os.Interrupt, syscall.SIGTERM)
	shutdownDone := make(chan struct{})
	go func() {
		defer close(shutdownDone)
		<-sigChan
		shuttingDown.Store(true)
		fmt.Println("\n[SHUTDOWN] Stopping listener and closing active sessions...")
		_ = listener.Close()
		connMu.Lock()
		for c := range activeConns {
			_ = c.Close()
		}
		connMu.Unlock()
	}()

	for {
		conn, acceptErr := listener.Accept()
		if acceptErr != nil {
			if shuttingDown.Load() || errors.Is(acceptErr, net.ErrClosed) {
				break
			}
			fmt.Fprintf(os.Stderr, "[WARN] Accept error: %v\n", acceptErr)
			continue
		}

		select {
		case clientSlots <- struct{}{}:
		default:
			capacityRejected.Add(1)
			fmt.Printf("[REJECT] capacity limit reached; %s\n", conn.RemoteAddr())
			_ = conn.Close()
			continue
		}

		ip := clientIP(conn.RemoteAddr().String())
		if !limiter.allow(ip) {
			<-clientSlots
			rateRejected.Add(1)
			fmt.Printf("[REJECT] connection rate limit for %s\n", ip)
			_ = conn.Close()
			continue
		}

		connMu.Lock()
		if shuttingDown.Load() {
			connMu.Unlock()
			<-clientSlots
			_ = conn.Close()
			break
		}
		activeConns[conn] = struct{}{}
		connMu.Unlock()
		accepted.Add(1)

		wg.Add(1)
		go func(c net.Conn) {
			defer wg.Done()
			defer func() {
				connMu.Lock()
				delete(activeConns, c)
				connMu.Unlock()
				<-clientSlots
			}()
			handleClient(c, timeout, &activeClients, &totalBytes)
		}(conn)
	}

	wg.Wait()
	_ = listener.Close()
	if shuttingDown.Load() {
		<-shutdownDone
	}
	signal.Stop(sigChan)
	fmt.Printf("[SUMMARY] accepted=%d echoed_bytes=%d rate_rejected=%d capacity_rejected=%d\n",
		accepted.Load(), totalBytes.Load(), rateRejected.Load(), capacityRejected.Load())
	fmt.Println("[SHUTDOWN] All active connections closed. Server exited cleanly.")
}

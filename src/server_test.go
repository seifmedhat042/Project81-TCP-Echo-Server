package main

import (
	"math"
	"testing"
	"time"
)

func TestTokenBucketBurstAndRefill(t *testing.T) {
	limiter := newIPRateLimiter(2, 1)
	start := time.Date(2026, 12, 20, 10, 0, 0, 0, time.UTC)

	if !limiter.allowAt("192.0.2.10", start) {
		t.Fatal("first token should be available")
	}
	if !limiter.allowAt("192.0.2.10", start) {
		t.Fatal("second burst token should be available")
	}
	if limiter.allowAt("192.0.2.10", start) {
		t.Fatal("third immediate connection should be rate-limited")
	}
	if !limiter.allowAt("192.0.2.10", start.Add(time.Second)) {
		t.Fatal("one token should be replenished after one second")
	}
}

func TestTokenBucketIsolationByIP(t *testing.T) {
	limiter := newIPRateLimiter(1, 1)
	start := time.Now()
	if !limiter.allowAt("192.0.2.10", start) {
		t.Fatal("first IP should be admitted")
	}
	if limiter.allowAt("192.0.2.10", start) {
		t.Fatal("same IP should be rate-limited")
	}
	if !limiter.allowAt("192.0.2.11", start) {
		t.Fatal("a different IP should have an independent bucket")
	}
}

func TestParseConfigDefaultsAndOverrides(t *testing.T) {
	cfg, err := parseConfig([]string{"server"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if cfg.Port != defaultPort || cfg.TimeoutSec != defaultTimeoutSec || cfg.MaxClients != defaultMaxClients || cfg.RateBurst != defaultRateBurst || cfg.RatePerSecond != defaultRatePerSecond {
		t.Fatalf("unexpected defaults: %+v", cfg)
	}

	cfg, err = parseConfig([]string{"server", "9000", "3", "40", "12", "2.5"})
	if err != nil {
		t.Fatalf("unexpected override error: %v", err)
	}
	if cfg.Port != 9000 || cfg.TimeoutSec != 3 || cfg.MaxClients != 40 || cfg.RateBurst != 12 || cfg.RatePerSecond != 2.5 {
		t.Fatalf("unexpected parsed config: %+v", cfg)
	}
}

func TestParseConfigRejectsInvalidValues(t *testing.T) {
	cases := [][]string{
		{"server", "0"},
		{"server", "65536"},
		{"server", "8080", "0"},
		{"server", "8080", "10", "0"},
		{"server", "8080", "10", "20", "0"},
		{"server", "8080", "10", "20", "5", "NaN"},
		{"server", "8080", "10", "20", "5", "100001"},
		{"server", "8080", "10", "20", "5", "5", "extra"},
	}
	for _, args := range cases {
		if _, err := parseConfig(args); err == nil {
			t.Errorf("expected invalid config for args %v", args)
		}
	}
}

func TestTokenBucketRefillNeverExceedsCapacity(t *testing.T) {
	limiter := newIPRateLimiter(3, 100)
	start := time.Now()
	for i := 0; i < 3; i++ {
		if !limiter.allowAt("198.51.100.1", start) {
			t.Fatal("initial capacity should admit three requests")
		}
	}
	if limiter.allowAt("198.51.100.1", start) {
		t.Fatal("bucket should be empty")
	}
	if !limiter.allowAt("198.51.100.1", start.Add(24*time.Hour)) {
		t.Fatal("bucket should refill after enough time")
	}
	limiter.mu.Lock()
	defer limiter.mu.Unlock()
	if got := limiter.buckets["198.51.100.1"].tokens; got < 0 || got > math.Max(0, limiter.capacity-1) {
		t.Fatalf("unexpected token count after admission: %f", got)
	}
}

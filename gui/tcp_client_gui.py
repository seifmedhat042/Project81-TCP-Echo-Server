"""Project 81: ECHO//PULSE browser dashboard and TCP client bridge.

The browser UI is served locally by Python's standard library and connects to
an actual Go TCP Echo Server. No third-party Python packages are required.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
import select
import shutil
import socket
import subprocess
import threading
import time
import webbrowser

HTML_FRONTEND = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>ECHO//PULSE — TCP Echo Studio (Project #81)</title>
<style>
  :root {
    --bg-base: #060913;
    --bg-surface: rgba(15, 23, 42, 0.72);
    --bg-surface-solid: #0f172a;
    --bg-input: rgba(30, 41, 59, 0.75);
    --bg-console: #04070f;
    --border: rgba(148, 163, 184, 0.14);
    --border-bright: rgba(56, 189, 248, 0.42);

    --text-primary: #f8fafc;
    --text-secondary: #94a3b8;
    --text-muted: #64748b;

    --cyan: #38bdf8;
    --cyan-glow: rgba(56, 189, 248, 0.25);
    --indigo: #818cf8;
    --emerald: #10b981;
    --emerald-bg: rgba(16, 185, 129, 0.14);
    --amber: #f59e0b;
    --amber-bg: rgba(245, 158, 11, 0.14);
    --rose: #f43f5e;
    --rose-bg: rgba(244, 63, 94, 0.14);

    --font-sans: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    --font-mono: 'JetBrains Mono', 'Cascadia Code', 'Fira Code', Consolas, monospace;
  }

  * {
    box-sizing: border-box;
    margin: 0;
    padding: 0;
  }

  body {
    font-family: var(--font-sans);
    background-color: var(--bg-base);
    color: var(--text-primary);
    min-height: 100vh;
    overflow-x: hidden;
    background-image:
      radial-gradient(circle at 12% 10%, rgba(79, 70, 229, 0.18), transparent 36%),
      radial-gradient(circle at 88% 14%, rgba(6, 182, 212, 0.16), transparent 38%),
      radial-gradient(circle at 50% 95%, rgba(16, 185, 129, 0.08), transparent 40%);
  }

  /* Subtle grid overlay */
  body::before {
    content: "";
    position: fixed;
    inset: 0;
    background-image:
      linear-gradient(rgba(148, 163, 184, 0.03) 1px, transparent 1px),
      linear-gradient(90deg, rgba(148, 163, 184, 0.03) 1px, transparent 1px);
    background-size: 36px 36px;
    pointer-events: none;
    z-index: 0;
  }

  .app-shell {
    position: relative;
    z-index: 1;
    max-width: 1340px;
    margin: 0 auto;
    padding: 20px 24px 28px;
    display: flex;
    flex-direction: column;
    gap: 18px;
  }

  /* Glass Card */
  .glass-card {
    background: var(--bg-surface);
    backdrop-filter: blur(18px);
    -webkit-backdrop-filter: blur(18px);
    border: 1px solid var(--border);
    border-radius: 16px;
    box-shadow: 0 18px 40px -15px rgba(0, 0, 0, 0.65);
    transition: border-color 0.25s ease, transform 0.2s ease;
  }

  /* Top Navbar */
  .topbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 14px 22px;
    flex-wrap: wrap;
    gap: 12px;
  }

  .brand {
    display: flex;
    align-items: center;
    gap: 14px;
  }

  .brand-logo {
    width: 40px;
    height: 40px;
    border-radius: 12px;
    background: linear-gradient(135deg, #0284c7, #4f46e5);
    display: grid;
    place-items: center;
    font-weight: 800;
    font-size: 18px;
    color: #fff;
    box-shadow: 0 0 24px rgba(56, 189, 248, 0.35);
  }

  .brand-title {
    font-size: 17px;
    font-weight: 800;
    letter-spacing: 0.5px;
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .brand-title span {
    background: linear-gradient(90deg, #38bdf8, #818cf8);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
  }

  .brand-sub {
    font-size: 12px;
    color: var(--text-secondary);
    margin-top: 2px;
  }

  .topbar-right {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .runtime-tag {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 8px 12px;
    border: 1px solid rgba(56, 189, 248, 0.24);
    border-radius: 10px;
    background: rgba(56, 189, 248, 0.08);
    color: var(--cyan);
    font: 700 10.5px var(--font-mono);
    letter-spacing: 0.55px;
  }

  .runtime-tag .runtime-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--emerald);
    box-shadow: 0 0 10px rgba(16, 185, 129, 0.65);
  }

  .status-pill {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 7px 14px;
    border-radius: 999px;
    font-family: var(--font-mono);
    font-size: 11.5px;
    font-weight: 700;
    letter-spacing: 0.4px;
    border: 1px solid transparent;
    transition: all 0.25s ease;
  }

  .status-pill.disconnected {
    background: var(--rose-bg);
    color: var(--rose);
    border-color: rgba(244, 63, 94, 0.32);
  }

  .status-pill.connected {
    background: var(--emerald-bg);
    color: var(--emerald);
    border-color: rgba(16, 185, 129, 0.35);
  }

  .status-pill.timeout {
    background: var(--amber-bg);
    color: var(--amber);
    border-color: rgba(245, 158, 11, 0.35);
  }

  .status-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: currentColor;
  }

  .status-pill.connected .status-dot {
    animation: pulse-ring 1.6s infinite;
  }

  @keyframes pulse-ring {
    0% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.7); }
    70% { box-shadow: 0 0 0 7px rgba(16, 185, 129, 0); }
    100% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0); }
  }

  /* KPI Grid */
  .kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 14px;
  }

  .kpi-card {
    padding: 16px 18px;
    position: relative;
    overflow: hidden;
  }

  .kpi-card::after {
    content: "";
    position: absolute;
    top: 0;
    left: 0;
    right: 0;
    height: 2px;
    background: var(--accent-bar, var(--cyan));
    opacity: 0.8;
  }

  .kpi-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.7px;
    color: var(--text-muted);
    text-transform: uppercase;
    margin-bottom: 8px;
  }

  .kpi-value {
    font-family: var(--font-mono);
    font-size: 24px;
    font-weight: 700;
    color: var(--text-primary);
    line-height: 1.15;
  }

  .kpi-foot {
    margin-top: 6px;
    font-size: 11.5px;
    color: var(--text-secondary);
    font-family: var(--font-mono);
  }

  .watchdog-bar-bg {
    width: 100%;
    height: 6px;
    background: rgba(148, 163, 184, 0.14);
    border-radius: 999px;
    overflow: hidden;
    margin-top: 9px;
  }

  .watchdog-bar-fill {
    height: 100%;
    width: 0%;
    border-radius: 999px;
    background: linear-gradient(90deg, var(--emerald), var(--cyan));
    transition: width 0.12s linear, background 0.3s ease;
  }

  /* Main 2-Column Workspace */
  .workspace {
    display: grid;
    grid-template-columns: 430px 1fr;
    gap: 18px;
    align-items: stretch;
  }

  .left-col, .right-col {
    display: flex;
    flex-direction: column;
    gap: 18px;
  }

  .card-section {
    padding: 18px 20px;
  }

  .section-title {
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.8px;
    text-transform: uppercase;
    color: var(--cyan);
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 14px;
  }

  .form-row {
    display: grid;
    grid-template-columns: 1fr 110px 95px;
    gap: 10px;
    margin-bottom: 14px;
  }

  .field label {
    display: block;
    font-size: 11px;
    font-weight: 600;
    color: var(--text-secondary);
    margin-bottom: 5px;
  }

  .input-box {
    width: 100%;
    background: var(--bg-input);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 9px 12px;
    color: var(--text-primary);
    font-family: var(--font-mono);
    font-size: 13px;
    outline: none;
    transition: border-color 0.2s ease, box-shadow 0.2s ease;
  }

  .input-box:focus {
    border-color: var(--cyan);
    box-shadow: 0 0 0 3px var(--cyan-glow);
  }

  .input-box:disabled {
    opacity: 0.55;
    cursor: not-allowed;
  }

  textarea.input-box {
    resize: vertical;
    min-height: 92px;
    line-height: 1.45;
  }

  .btn-group {
    display: flex;
    gap: 10px;
  }

  .btn {
    border: none;
    border-radius: 10px;
    padding: 10px 16px;
    font-family: var(--font-sans);
    font-size: 13px;
    font-weight: 700;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    transition: all 0.18s ease;
  }

  .btn:disabled {
    opacity: 0.42;
    cursor: not-allowed;
    transform: none !important;
  }

  .btn:not(:disabled):active {
    transform: scale(0.98);
  }

  .btn-primary {
    flex: 1;
    background: linear-gradient(135deg, #0284c7, #2563eb);
    color: #fff;
    box-shadow: 0 8px 20px -6px rgba(37, 99, 235, 0.55);
  }

  .btn-primary:not(:disabled):hover {
    filter: brightness(1.1);
  }

  .btn-danger {
    background: rgba(244, 63, 94, 0.16);
    color: var(--rose);
    border: 1px solid rgba(244, 63, 94, 0.35);
  }

  .btn-danger:not(:disabled):hover {
    background: var(--rose);
    color: #fff;
  }

  .btn-emerald {
    width: 100%;
    margin-top: 12px;
    background: linear-gradient(135deg, #059669, #10b981);
    color: #fff;
    box-shadow: 0 8px 20px -6px rgba(16, 185, 129, 0.5);
  }

  .btn-emerald:not(:disabled):hover {
    filter: brightness(1.08);
  }

  .presets-label {
    font-size: 11px;
    font-weight: 600;
    color: var(--text-muted);
    margin: 16px 0 8px;
    text-transform: uppercase;
    letter-spacing: 0.5px;
  }

  .presets-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
  }

  .preset-btn {
    background: rgba(30, 41, 59, 0.65);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 9px 11px;
    color: var(--text-primary);
    font-size: 12px;
    font-weight: 600;
    text-align: left;
    cursor: pointer;
    transition: all 0.18s ease;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }

  .preset-btn span {
    font-family: var(--font-mono);
    font-size: 10.5px;
    color: var(--text-secondary);
    font-weight: 400;
  }

  .preset-btn:not(:disabled):hover {
    border-color: var(--cyan);
    background: rgba(56, 189, 248, 0.1);
    transform: translateY(-1px);
  }

  .preset-btn:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }

  /* Latency Sparkline Card */
  .chart-wrap {
    position: relative;
    height: 135px;
    width: 100%;
    background: rgba(4, 7, 15, 0.65);
    border: 1px solid var(--border);
    border-radius: 12px;
    overflow: hidden;
  }

  canvas#rttChart {
    width: 100%;
    height: 100%;
    display: block;
  }

  /* Console & Hex Inspector Card */
  .inspector-card {
    flex: 1;
    display: flex;
    flex-direction: column;
    min-height: 360px;
  }

  .tabs-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 12px;
    flex-wrap: wrap;
  }

  .tab-buttons {
    display: flex;
    gap: 6px;
    background: rgba(4, 7, 15, 0.7);
    padding: 4px;
    border-radius: 10px;
    border: 1px solid var(--border);
  }

  .tab-btn {
    border: none;
    background: transparent;
    color: var(--text-secondary);
    font-size: 12px;
    font-weight: 700;
    padding: 6px 12px;
    border-radius: 7px;
    cursor: pointer;
    transition: all 0.2s ease;
  }

  .tab-btn.active {
    background: var(--bg-input);
    color: var(--cyan);
  }

  .mini-actions {
    display: flex;
    gap: 6px;
  }

  .mini-btn {
    background: rgba(30, 41, 59, 0.7);
    border: 1px solid var(--border);
    color: var(--text-secondary);
    font-size: 11px;
    font-weight: 600;
    padding: 5px 10px;
    border-radius: 8px;
    cursor: pointer;
    transition: all 0.15s ease;
  }

  .mini-btn:hover {
    color: var(--text-primary);
    border-color: var(--text-secondary);
  }

  .console-box {
    flex: 1;
    background: var(--bg-console);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 12px 14px;
    font-family: var(--font-mono);
    font-size: 12px;
    line-height: 1.55;
    overflow-y: auto;
    max-height: 340px;
  }

  .log-entry {
    display: flex;
    align-items: flex-start;
    gap: 8px;
    padding: 4px 0;
    border-bottom: 1px solid rgba(148, 163, 184, 0.06);
    animation: fadeSlide 0.18s ease-out;
  }

  @keyframes fadeSlide {
    from { opacity: 0; transform: translateY(4px); }
    to { opacity: 1; transform: translateY(0); }
  }

  .log-ts {
    color: var(--text-muted);
    flex-shrink: 0;
  }

  .log-badge {
    padding: 1px 6px;
    border-radius: 5px;
    font-size: 10.5px;
    font-weight: 700;
    flex-shrink: 0;
  }

  .badge-INFO { background: rgba(56, 189, 248, 0.15); color: var(--cyan); }
  .badge-SEND { background: rgba(129, 140, 248, 0.18); color: var(--indigo); }
  .badge-ECHO { background: var(--emerald-bg); color: var(--emerald); }
  .badge-TIMEOUT { background: var(--amber-bg); color: var(--amber); }
  .badge-ERROR { background: var(--rose-bg); color: var(--rose); }

  .log-msg {
    color: var(--text-primary);
    word-break: break-word;
  }

  .hex-view {
    display: none;
    white-space: pre;
    color: #cbd5e1;
    font-size: 11.5px;
    line-height: 1.5;
  }

  .hex-view.active {
    display: block;
  }

  .console-box.hidden {
    display: none;
  }

  .field-help {
    margin-top: 5px;
    color: var(--text-muted);
    font-size: 10.5px;
    line-height: 1.45;
  }

  .benchmark-section {
    display: flex;
    flex-direction: column;
    gap: 14px;
  }

  .benchmark-intro {
    color: var(--text-secondary);
    font-size: 12px;
    line-height: 1.55;
    max-width: 900px;
  }

  .benchmark-controls {
    display: grid;
    grid-template-columns: 1fr 1fr 1fr auto;
    gap: 12px;
    align-items: end;
  }

  .benchmark-results {
    display: grid;
    grid-template-columns: repeat(6, minmax(0, 1fr));
    gap: 10px;
  }

  .benchmark-tile {
    min-width: 0;
    padding: 13px 14px;
    border-radius: 12px;
    background: rgba(4, 7, 15, 0.52);
    border: 1px solid var(--border);
  }

  .benchmark-tile span {
    display: block;
    color: var(--text-muted);
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.55px;
    text-transform: uppercase;
    margin-bottom: 7px;
  }

  .benchmark-tile strong {
    display: block;
    color: var(--text-primary);
    font: 700 18px var(--font-mono);
    overflow-wrap: anywhere;
  }

  .benchmark-note {
    min-height: 18px;
    color: var(--text-secondary);
    font: 11px var(--font-mono);
  }

  .btn-benchmark {
    min-height: 39px;
    white-space: nowrap;
    background: linear-gradient(135deg, #4f46e5, #7c3aed);
    color: white;
    box-shadow: 0 8px 20px -6px rgba(99, 102, 241, 0.45);
  }

  .btn-benchmark:disabled { opacity: 0.45; cursor: wait; }

  /* Custom Scrollbar */
  ::-webkit-scrollbar { width: 7px; height: 7px; }
  ::-webkit-scrollbar-track { background: transparent; }
  ::-webkit-scrollbar-thumb { background: rgba(148, 163, 184, 0.22); border-radius: 999px; }
  ::-webkit-scrollbar-thumb:hover { background: rgba(148, 163, 184, 0.38); }

  @media (max-width: 980px) {
    .kpi-grid { grid-template-columns: repeat(2, 1fr); }
    .workspace { grid-template-columns: 1fr; }
    .benchmark-results { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  }
  @media (max-width: 620px) {
    .app-shell { padding: 12px; }
    .topbar { padding: 13px; }
    .topbar-right { width: 100%; justify-content: space-between; }
    .form-row { grid-template-columns: 1fr 1fr; }
    .form-row .field:first-child { grid-column: 1 / -1; }
    .benchmark-controls { grid-template-columns: 1fr 1fr; }
    .benchmark-controls .btn { grid-column: 1 / -1; }
    .benchmark-results { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
</style>
</head>
<body>
<div class="app-shell">
  <!-- TOP NAVIGATION BAR -->
  <header class="glass-card topbar">
    <div class="brand">
      <div class="brand-logo">⚡</div>
      <div>
        <div class="brand-title">ECHO<span>//PULSE</span></div>
        <div class="brand-sub">Project #81 · TCP Stream Lab & Concurrency Console</div>
      </div>
    </div>

    <div class="topbar-right">
      <div class="runtime-tag" title="This client targets the Go implementation included in this project">
        <span class="runtime-dot"></span><span>GO · GOROUTINES</span>
      </div>
      <div class="status-pill disconnected" id="statusPill">
        <span class="status-dot"></span>
        <span id="statusText">DISCONNECTED</span>
      </div>
    </div>
  </header>

  <!-- 4 TELEMETRY KPI CARDS -->
  <section class="kpi-grid">
    <div class="glass-card kpi-card" style="--accent-bar: #38bdf8;">
      <div class="kpi-header"><span>Bytes Transmitted</span><span>TX</span></div>
      <div class="kpi-value" id="kpiSent">0 B</div>
      <div class="kpi-foot" id="kpiPackets">0 verified packets</div>
    </div>

    <div class="glass-card kpi-card" style="--accent-bar: #10b981;">
      <div class="kpi-header"><span>Bytes Echoed Back</span><span>RX</span></div>
      <div class="kpi-value" id="kpiEchoed">0 B</div>
      <div class="kpi-foot" id="kpiIntegrity">Stream integrity: 100%</div>
    </div>

    <div class="glass-card kpi-card" style="--accent-bar: #818cf8;">
      <div class="kpi-header"><span>Round-Trip Latency</span><span>RTT</span></div>
      <div class="kpi-value" id="kpiRtt">— ms</div>
      <div class="kpi-foot" id="kpiAvgRtt">Avg: — ms</div>
    </div>

    <div class="glass-card kpi-card" style="--accent-bar: #f59e0b;">
      <div class="kpi-header"><span>Client Idle Estimate</span><span>TTL</span></div>
      <div class="kpi-value" id="kpiWatchdog">IDLE</div>
      <div class="watchdog-bar-bg">
        <div class="watchdog-bar-fill" id="watchdogBar"></div>
      </div>
    </div>
  </section>

  <!-- MAIN WORKSPACE -->
  <main class="workspace">
    <!-- LEFT COLUMN: CONNECTION & PAYLOAD STUDIO -->
    <div class="left-col">
      <div class="glass-card card-section">
        <div class="section-title">
          <span>01 · Socket Endpoint</span>
          <span style="font-family: var(--font-mono); font-size: 11px; color: var(--text-muted);">TCP / IPv4</span>
        </div>

        <div class="form-row">
          <div class="field">
            <label for="hostInput">Host IP Address</label>
            <input class="input-box" id="hostInput" type="text" value="127.0.0.1" />
          </div>
          <div class="field">
            <label for="portInput">Port</label>
            <input class="input-box" id="portInput" type="number" value="8080" min="1" max="65535" />
          </div>
          <div class="field">
            <label for="ttlInput">Expected Idle Timeout</label>
            <input class="input-box" id="ttlInput" type="number" value="10" min="1" max="3600" title="Client-side estimate only; configure the true timeout when launching the Go server." />
          </div>
        </div>

        <div class="field-help">The countdown is a client-side estimate. The real idle timeout is set when the Go server starts.</div>
        <div class="btn-group" style="margin-top: 12px;">
          <button class="btn btn-primary" id="connectBtn" onclick="connectServer()">Connect Server</button>
          <button class="btn btn-danger" id="disconnectBtn" onclick="disconnectServer()" disabled>Disconnect</button>
        </div>
      </div>

      <div class="glass-card card-section" style="flex: 1;">
        <div class="section-title">
          <span>02 · Payload & Stream Lab</span>
          <span id="byteCountBadge" style="font-family: var(--font-mono); font-size: 11px; color: var(--text-secondary);">47 bytes</span>
        </div>

        <div class="field">
          <label for="msgInput">Custom Stream Payload (Enter to send, Shift+Enter for newline)</label>
          <textarea class="input-box" id="msgInput" placeholder="Type any message to echo...">Hello TCP Echo Server! Testing stream integrity.</textarea>
        </div>

        <button class="btn btn-emerald" id="sendBtn" onclick="sendCustomMessage()" disabled>
          Send Echo Payload ➤
        </button>

        <div class="presets-label">Edge-Case & Partial I/O Stress Presets</div>
        <div class="presets-grid">
          <button class="preset-btn" id="presetUtf8" onclick="sendPreset('utf8')" disabled>
            🇪🇬 Arabic & UTF-8
            <span>Multi-byte encoding test</span>
          </button>
          <button class="preset-btn" id="presetJson" onclick="sendPreset('json')" disabled>
            🧬 Structured Frame
            <span>JSON telemetry packet</span>
          </button>
          <button class="preset-btn" id="preset32k" onclick="sendPreset('bulk32')" disabled>
            📦 32 KB Partial I/O
            <span>8× server 4KB buffer</span>
          </button>
          <button class="preset-btn" id="preset128k" onclick="sendPreset('bulk128')" disabled>
            🚀 128 KB Burst Stream
            <span>32× server 4KB buffer</span>
          </button>
        </div>
      </div>
    </div>

    <!-- RIGHT COLUMN: LATENCY GRAPH & INSPECTOR -->
    <div class="right-col">
      <div class="glass-card card-section">
        <div class="section-title">
          <span>03 · Real-Time Round-Trip Latency (RTT)</span>
          <span id="chartPeakLabel" style="font-family: var(--font-mono); font-size: 11px; color: var(--text-muted);">Peak: — ms</span>
        </div>
        <div class="chart-wrap">
          <canvas id="rttChart"></canvas>
        </div>
      </div>

      <div class="glass-card card-section inspector-card">
        <div class="tabs-bar">
          <div class="tab-buttons">
            <button class="tab-btn active" id="tabConsoleBtn" onclick="switchTab('console')">Live Traffic Console</button>
            <button class="tab-btn" id="tabHexBtn" onclick="switchTab('hex')">Hex + ASCII Frame Dump</button>
          </div>
          <div class="mini-actions">
            <button class="mini-btn" onclick="resetTelemetry()">Reset Stats</button>
            <button class="mini-btn" onclick="clearConsole()">Clear Log</button>
          </div>
        </div>

        <div class="console-box" id="consoleBox"></div>
        <div class="console-box hex-view" id="hexBox">No echoed frame captured yet. Connect and send a payload to inspect raw bytes.</div>
      </div>
    </div>
  </main>

  <section class="glass-card card-section benchmark-section">
    <div>
      <div class="section-title"><span>04 · Concurrent Load Benchmark</span><span style="font: 11px var(--font-mono); color: var(--text-muted);">INDEPENDENT TCP CLIENTS</span></div>
      <p class="benchmark-intro">Open independent TCP connections and send repeated payloads in parallel. The benchmark verifies every echoed byte and reports throughput plus latency percentiles. It exercises the real Go server, not a simulated frontend result.</p>
    </div>
    <div class="benchmark-controls">
      <div class="field">
        <label for="benchClients">Concurrent Clients (1–16)</label>
        <input class="input-box" id="benchClients" type="number" min="1" max="16" value="8" />
      </div>
      <div class="field">
        <label for="benchRequests">Requests per Client (1–50)</label>
        <input class="input-box" id="benchRequests" type="number" min="1" max="50" value="10" />
      </div>
      <div class="field">
        <label for="benchPayload">Payload Size (bytes)</label>
        <input class="input-box" id="benchPayload" type="number" min="1" max="65536" step="1024" value="16384" />
      </div>
      <button class="btn btn-benchmark" id="benchmarkBtn" onclick="runBenchmark()">Run Benchmark ↗</button>
    </div>
    <div class="benchmark-results">
      <div class="benchmark-tile"><span>Completed</span><strong id="benchCompleted">—</strong></div>
      <div class="benchmark-tile"><span>Failed</span><strong id="benchFailed">—</strong></div>
      <div class="benchmark-tile"><span>Throughput</span><strong id="benchThroughput">—</strong></div>
      <div class="benchmark-tile"><span>P50 RTT</span><strong id="benchP50">—</strong></div>
      <div class="benchmark-tile"><span>P95 RTT</span><strong id="benchP95">—</strong></div>
      <div class="benchmark-tile"><span>P99 RTT</span><strong id="benchP99">—</strong></div>
    </div>
    <div class="benchmark-note" id="benchmarkNote">Ready. Connect details above are reused for the load test.</div>
  </section>
</div>

<script>
  let isConnected = false;
  let totalSent = 0;
  let totalEchoed = 0;
  let packetCount = 0;
  let rttHistory = [];
  let lastActivityTime = 0;
  let serverTtlSec = 10;
  let statusTimer = null;
  let watchdogTimer = null;

  const msgInput = document.getElementById("msgInput");
  const byteCountBadge = document.getElementById("byteCountBadge");

  function updateByteCounter() {
    const bytes = new TextEncoder().encode(msgInput.value).length;
    byteCountBadge.textContent = `${bytes.toLocaleString()} bytes`;
  }
  msgInput.addEventListener("input", updateByteCounter);
  msgInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (!document.getElementById("sendBtn").disabled) {
        sendCustomMessage();
      }
    }
  });
  updateByteCounter();

  function switchTab(tab) {
    const isConsole = tab === "console";
    document.getElementById("tabConsoleBtn").classList.toggle("active", isConsole);
    document.getElementById("tabHexBtn").classList.toggle("active", !isConsole);
    document.getElementById("consoleBox").classList.toggle("hidden", !isConsole);
    document.getElementById("hexBox").classList.toggle("active", !isConsole);
  }

  function formatBytes(n) {
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  }

  function appendLog(type, text) {
    const box = document.getElementById("consoleBox");
    const now = new Date();
    const ts = now.toTimeString().split(" ")[0];

    const row = document.createElement("div");
    row.className = "log-entry";

    const badgeClass =
      type === "ECHO OK" ? "badge-ECHO" :
      type === "SEND" ? "badge-SEND" :
      (type === "TIMEOUT" || type === "CLOSED") ? "badge-TIMEOUT" :
      type === "ERROR" ? "badge-ERROR" : "badge-INFO";

    row.innerHTML = `
      <span class="log-ts">[${ts}]</span>
      <span class="log-badge ${badgeClass}">${type}</span>
      <span class="log-msg"></span>
    `;
    row.querySelector(".log-msg").textContent = text;
    box.appendChild(row);
    box.scrollTop = box.scrollHeight;
  }

  function clearConsole() {
    document.getElementById("consoleBox").innerHTML = "";
  }

  function setConnectionUI(connected, reason = "") {
    isConnected = connected;
    const pill = document.getElementById("statusPill");
    const statusText = document.getElementById("statusText");

    document.getElementById("hostInput").disabled = connected;
    document.getElementById("portInput").disabled = connected;
    document.getElementById("ttlInput").disabled = connected;
    document.getElementById("connectBtn").disabled = connected;
    document.getElementById("disconnectBtn").disabled = !connected;

    ["sendBtn", "presetUtf8", "presetJson", "preset32k", "preset128k"].forEach((id) => {
      document.getElementById(id).disabled = !connected;
    });

    if (connected) {
      pill.className = "status-pill connected";
      statusText.textContent = "CONNECTED · ACTIVE";
      lastActivityTime = performance.now();
      startWatchdog();
    } else {
      stopWatchdog();
      if (reason === "server_closed") {
        pill.className = "status-pill timeout";
        statusText.textContent = "SERVER CLOSED";
      } else {
        pill.className = "status-pill disconnected";
        statusText.textContent = "DISCONNECTED";
      }
      document.getElementById("kpiWatchdog").textContent = "OFFLINE";
      document.getElementById("watchdogBar").style.width = "0%";
    }
  }

  function startWatchdog() {
    stopWatchdog();
    watchdogTimer = setInterval(() => {
      if (!isConnected) return;
      const elapsed = (performance.now() - lastActivityTime) / 1000;
      const remaining = Math.max(0, serverTtlSec - elapsed);
      const pct = Math.max(0, Math.min(100, (remaining / serverTtlSec) * 100));

      const bar = document.getElementById("watchdogBar");
      document.getElementById("kpiWatchdog").textContent = `${remaining.toFixed(1)}s`;
      bar.style.width = `${pct}%`;

      if (pct < 30) {
        bar.style.background = "linear-gradient(90deg, #f43f5e, #f59e0b)";
      } else {
        bar.style.background = "linear-gradient(90deg, #10b981, #38bdf8)";
      }
    }, 100);
  }

  function stopWatchdog() {
    if (watchdogTimer) {
      clearInterval(watchdogTimer);
      watchdogTimer = null;
    }
  }

  async function connectServer() {
    const host = document.getElementById("hostInput").value.trim();
    const port = parseInt(document.getElementById("portInput").value, 10);
    serverTtlSec = Math.max(1, parseInt(document.getElementById("ttlInput").value, 10) || 10);

    try {
      const res = await fetch("/api/connect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ host, port }),
      });
      const data = await res.json();
      if (data.ok) {
        setConnectionUI(true);
        appendLog("INFO", `Connected to Go TCP Echo Server at ${host}:${port}. Client timer estimate: ${serverTtlSec}s.`);
      } else {
        appendLog("ERROR", data.error || "Failed to connect.");
      }
    } catch (err) {
      appendLog("ERROR", `Bridge error: ${err}`);
    }
  }

  async function disconnectServer() {
    try {
      await fetch("/api/disconnect", { method: "POST" });
    } catch (_) {}
    setConnectionUI(false);
    appendLog("INFO", "Socket closed cleanly by client.");
  }

  async function sendCustomMessage() {
    const text = msgInput.value;
    if (!text) return;
    await transmitPayload({ mode: "text", text });
  }

  async function sendPreset(preset) {
    if (preset === "utf8") {
      const sample = "أهلاً بك في مشروع برمجة النظم #81 — TCP Echo Server UTF-8 ✓";
      msgInput.value = sample;
      updateByteCounter();
      await transmitPayload({ mode: "text", text: sample });
    } else if (preset === "json") {
      const sample = JSON.stringify({ project: 81, course: "Systems Programming", status: "VERIFY_STREAM", ts: Date.now() });
      msgInput.value = sample;
      updateByteCounter();
      await transmitPayload({ mode: "text", text: sample });
    } else if (preset === "bulk32") {
      await transmitPayload({ mode: "bulk", size: 32768 });
    } else if (preset === "bulk128") {
      await transmitPayload({ mode: "bulk", size: 131072 });
    }
  }

  async function transmitPayload(bodyObj) {
    if (!isConnected) return;
    try {
      if (bodyObj.mode === "bulk") {
        appendLog("SEND", `Streaming ${formatBytes(bodyObj.size)} (${bodyObj.size.toLocaleString()} bytes) payload...`);
      } else {
        const len = new TextEncoder().encode(bodyObj.text).length;
        appendLog("SEND", `(${len} B) ${bodyObj.text}`);
      }

      const res = await fetch("/api/send", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(bodyObj),
      });
      const data = await res.json();

      if (data.ok) {
        lastActivityTime = performance.now();
        totalSent += data.bytes_sent;
        totalEchoed += data.bytes_echoed;
        packetCount += 1;
        rttHistory.push(data.rtt_ms);
        if (rttHistory.length > 28) rttHistory.shift();

        updateKPIs(data.rtt_ms);
        drawChart();

        if (data.hex_dump) {
          document.getElementById("hexBox").textContent = data.hex_dump;
        }

        if (bodyObj.mode === "bulk") {
          appendLog("ECHO OK", `Verified exact ${data.bytes_echoed.toLocaleString()}/${data.bytes_sent.toLocaleString()} bytes match in ${data.rtt_ms.toFixed(2)} ms.`);
        } else {
          appendLog("ECHO OK", `(${data.bytes_echoed} B · ${data.rtt_ms.toFixed(2)} ms) ${data.echo_preview}`);
        }
      } else {
        appendLog("ERROR", data.error || "Transmission failed.");
        if (data.disconnected) {
          setConnectionUI(false, data.disconnect_reason || "server_closed");
        }
      }
    } catch (err) {
      appendLog("ERROR", `Network error: ${err}`);
      setConnectionUI(false);
    }
  }

  async function runBenchmark() {
    const button = document.getElementById("benchmarkBtn");
    const note = document.getElementById("benchmarkNote");
    const host = document.getElementById("hostInput").value.trim();
    const port = Number(document.getElementById("portInput").value);
    const clients = Number(document.getElementById("benchClients").value);
    const requests = Number(document.getElementById("benchRequests").value);
    const payloadSize = Number(document.getElementById("benchPayload").value);

    if (!host || !Number.isInteger(port) || port < 1 || port > 65535) {
      note.textContent = "Enter a valid host and TCP port in Socket Endpoint first.";
      return;
    }
    if (!Number.isInteger(clients) || clients < 1 || clients > 16 ||
        !Number.isInteger(requests) || requests < 1 || requests > 50 ||
        !Number.isInteger(payloadSize) || payloadSize < 1 || payloadSize > 65536 ||
        clients * requests * payloadSize > 64 * 1024 * 1024) {
      note.textContent = "Invalid benchmark settings. Keep total test data at or below 64 MB.";
      return;
    }

    button.disabled = true;
    button.textContent = "Benchmark running…";
    note.textContent = `Running ${clients} clients × ${requests} requests × ${formatBytes(payloadSize)}…`;
    try {
      const res = await fetch("/api/benchmark", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ host, port, clients, requests_per_client: requests, payload_size: payloadSize }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || `HTTP ${res.status}`);
      document.getElementById("benchCompleted").textContent = `${data.completed}/${data.total_requests}`;
      document.getElementById("benchFailed").textContent = String(data.failed);
      document.getElementById("benchThroughput").textContent = `${data.throughput_mbps.toFixed(2)} MB/s`;
      document.getElementById("benchP50").textContent = `${data.p50_ms.toFixed(2)} ms`;
      document.getElementById("benchP95").textContent = `${data.p95_ms.toFixed(2)} ms`;
      document.getElementById("benchP99").textContent = `${data.p99_ms.toFixed(2)} ms`;
      note.textContent = `${data.integrity_ok ? "Integrity verified" : "Integrity check failed"} · ${data.completed} completed · ${data.elapsed_sec.toFixed(2)}s · ${data.requests_per_second.toFixed(1)} requests/s${data.errors.length ? " · " + data.errors.join("; ") : ""}`;
      appendLog(data.integrity_ok ? "ECHO OK" : "ERROR", `Concurrency benchmark: ${data.completed}/${data.total_requests} requests verified at ${data.throughput_mbps.toFixed(2)} MB/s.`);
    } catch (err) {
      note.textContent = `Benchmark failed: ${err.message}`;
      appendLog("ERROR", `Benchmark failed: ${err.message}`);
    } finally {
      button.disabled = false;
      button.textContent = "Run Benchmark ↗";
    }
  }

  function updateKPIs(latestRtt) {
    document.getElementById("kpiSent").textContent = formatBytes(totalSent);
    document.getElementById("kpiPackets").textContent = `${packetCount} verified packet${packetCount === 1 ? "" : "s"}`;
    document.getElementById("kpiEchoed").textContent = formatBytes(totalEchoed);
    document.getElementById("kpiRtt").textContent = `${latestRtt.toFixed(2)} ms`;

    const avg = rttHistory.reduce((a, b) => a + b, 0) / rttHistory.length;
    const peak = Math.max(...rttHistory);
    document.getElementById("kpiAvgRtt").textContent = `Avg: ${avg.toFixed(2)} ms`;
    document.getElementById("chartPeakLabel").textContent = `Peak: ${peak.toFixed(2)} ms`;
  }

  function resetTelemetry() {
    totalSent = 0;
    totalEchoed = 0;
    packetCount = 0;
    rttHistory = [];
    document.getElementById("kpiSent").textContent = "0 B";
    document.getElementById("kpiPackets").textContent = "0 verified packets";
    document.getElementById("kpiEchoed").textContent = "0 B";
    document.getElementById("kpiRtt").textContent = "— ms";
    document.getElementById("kpiAvgRtt").textContent = "Avg: — ms";
    document.getElementById("chartPeakLabel").textContent = "Peak: — ms";
    drawChart();
    appendLog("INFO", "Telemetry metrics cleared.");
  }

  function drawChart() {
    const canvas = document.getElementById("rttChart");
    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    canvas.width = rect.width * dpr;
    canvas.height = rect.height * dpr;
    const ctx = canvas.getContext("2d");
    ctx.scale(dpr, dpr);

    const w = rect.width;
    const h = rect.height;
    ctx.clearRect(0, 0, w, h);

    // Subtle horizontal grid lines
    ctx.strokeStyle = "rgba(148, 163, 184, 0.08)";
    ctx.lineWidth = 1;
    for (let i = 1; i <= 3; i++) {
      const y = (h / 4) * i;
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }

    if (rttHistory.length === 0) {
      ctx.fillStyle = "#64748b";
      ctx.font = "12px 'JetBrains Mono', monospace";
      ctx.textAlign = "center";
      ctx.fillText("Send echo packets to plot live RTT latency...", w / 2, h / 2 + 4);
      return;
    }

    const maxVal = Math.max(...rttHistory, 1.0) * 1.25;
    const padX = 18;
    const padY = 18;
    const usableW = w - padX * 2;
    const usableH = h - padY * 2;

    const points = rttHistory.map((val, idx) => {
      const x = rttHistory.length === 1 ? w / 2 : padX + (idx / (rttHistory.length - 1)) * usableW;
      const y = padY + usableH - (val / maxVal) * usableH;
      return { x, y, val };
    });

    // Area gradient fill
    const grad = ctx.createLinearGradient(0, padY, 0, h);
    grad.addColorStop(0, "rgba(56, 189, 248, 0.35)");
    grad.addColorStop(1, "rgba(56, 189, 248, 0.0)");

    ctx.beginPath();
    ctx.moveTo(points[0].x, h - padY);
    points.forEach((p) => ctx.lineTo(p.x, p.y));
    ctx.lineTo(points[points.length - 1].x, h - padY);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();

    // Smooth line
    ctx.beginPath();
    points.forEach((p, i) => (i === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y)));
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2.4;
    ctx.stroke();

    // Data nodes
    points.forEach((p, idx) => {
      ctx.beginPath();
      ctx.arc(p.x, p.y, idx === points.length - 1 ? 4.5 : 3, 0, Math.PI * 2);
      ctx.fillStyle = idx === points.length - 1 ? "#10b981" : "#38bdf8";
      ctx.fill();
    });
  }

  // Poll the bridge to detect remote socket closure or timeout promptly.
  statusTimer = setInterval(async () => {
    try {
      const res = await fetch("/api/status");
      const data = await res.json();
      if (isConnected && !data.connected) {
        setConnectionUI(false, data.disconnect_reason || "server_closed");
        appendLog("CLOSED", data.message || "The remote TCP socket was closed (timeout or server shutdown).");
      }
    } catch (_) {}
  }, 500);

  window.addEventListener("resize", drawChart);
  drawChart();
  appendLog("INFO", "ECHO//PULSE ready. Connect to the Go server or run an independent concurrency benchmark.");
</script>
</body>
</html>
"""


class TCPBridgeState:
    def __init__(self):
        self.lock = threading.Lock()
        self.sock: socket.socket | None = None
        self.connected = False
        self.disconnect_reason = ""
        self.disconnect_msg = ""

    def connect(self, host: str, port: int):
        with self.lock:
            self._close_unlocked()
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                s.settimeout(5.0)
                s.connect((host, port))
                s.settimeout(None)
            except Exception:
                s.close()
                raise
            self.sock = s
            self.connected = True
            self.disconnect_reason = ""
            self.disconnect_msg = ""

    def disconnect(self, reason="manual", msg="Disconnected cleanly."):
        with self.lock:
            self._close_unlocked()
            self.disconnect_reason = reason
            self.disconnect_msg = msg

    def _close_unlocked(self):
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
        self.connected = False

    def check_alive(self):
        with self.lock:
            if not self.connected or not self.sock:
                return False, self.disconnect_reason, self.disconnect_msg
            try:
                readable, _, _ = select.select([self.sock], [], [], 0.0)
                if readable:
                    peek = self.sock.recv(1, socket.MSG_PEEK)
                    if peek == b"":
                        self._close_unlocked()
                        self.disconnect_reason = "server_closed"
                        self.disconnect_msg = "The remote server closed this TCP connection (idle timeout or shutdown)."
                        return False, self.disconnect_reason, self.disconnect_msg
            except OSError:
                self._close_unlocked()
                self.disconnect_reason = "server_closed"
                self.disconnect_msg = "The remote server closed the TCP socket."
                return False, self.disconnect_reason, self.disconnect_msg
            return True, "", ""

    def send_and_verify(self, payload: bytes):
        with self.lock:
            if not self.connected or not self.sock:
                raise ConnectionError("Not connected to server.")
            try:
                self.sock.settimeout(5.0)
                t0 = time.perf_counter()
                self.sock.sendall(payload)

                chunks = []
                received = 0
                total = len(payload)
                while received < total:
                    chunk = self.sock.recv(min(8192, total - received))
                    if not chunk:
                        raise ConnectionError("Server closed connection before returning full echo.")
                    chunks.append(chunk)
                    received += len(chunk)

                rtt_ms = (time.perf_counter() - t0) * 1000.0
                echoed = b"".join(chunks)
                self.sock.settimeout(None)

                if echoed != payload:
                    raise ValueError("Echo mismatch: returned bytes differed from transmitted payload.")
                return echoed, rtt_ms
            except Exception as exc:
                self._close_unlocked()
                self.disconnect_reason = "server_closed"
                self.disconnect_msg = f"Socket closed: {exc}"
                raise


def recv_exact_socket(sock: socket.socket, length: int) -> bytes:
    received = bytearray()
    while len(received) < length:
        chunk = sock.recv(min(16384, length - len(received)))
        if not chunk:
            raise ConnectionError("server closed before the full echo was received")
        received.extend(chunk)
    return bytes(received)


def benchmark_worker(host: str, port: int, requests: int, payload_size: int, worker_id: int) -> dict:
    latencies = []
    bytes_echoed = 0
    completed = 0
    with socket.create_connection((host, port), timeout=5.0) as sock:
        sock.settimeout(5.0)
        for request_id in range(requests):
            prefix = f"P81:{worker_id}:{request_id}:".encode("ascii")
            payload = (prefix + os.urandom(payload_size))[:payload_size]
            started = time.perf_counter()
            sock.sendall(payload)
            echoed = recv_exact_socket(sock, len(payload))
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            if echoed != payload:
                raise ValueError(f"worker {worker_id} request {request_id}: echo integrity mismatch")
            latencies.append(elapsed_ms)
            bytes_echoed += len(echoed)
            completed += 1
    return {"latencies": latencies, "bytes_echoed": bytes_echoed, "completed": completed}


def percentile(values: list[float], percentile_value: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(percentile_value * len(ordered)) - 1))
    return ordered[index]


def run_concurrency_benchmark(host: str, port: int, clients: int, requests: int, payload_size: int) -> dict:
    total_requests = clients * requests
    total_payload = total_requests * payload_size
    if not host or len(host) > 255:
        raise ValueError("Host must contain 1 to 255 characters.")
    if not (1 <= port <= 65535):
        raise ValueError("Port must be between 1 and 65535.")
    if not (1 <= clients <= 16):
        raise ValueError("Concurrent clients must be between 1 and 16.")
    if not (1 <= requests <= 50):
        raise ValueError("Requests per client must be between 1 and 50.")
    if not (1 <= payload_size <= 65536):
        raise ValueError("Payload size must be between 1 and 65536 bytes.")
    if total_payload > 64 * 1024 * 1024:
        raise ValueError("Total benchmark payload is limited to 64 MB.")

    started = time.perf_counter()
    latencies = []
    bytes_echoed = 0
    completed = 0
    errors = []

    with ThreadPoolExecutor(max_workers=clients) as pool:
        futures = [
            pool.submit(benchmark_worker, host, port, requests, payload_size, worker_id)
            for worker_id in range(clients)
        ]
        for future in as_completed(futures):
            try:
                result = future.result()
                latencies.extend(result["latencies"])
                bytes_echoed += result["bytes_echoed"]
                completed += result["completed"]
            except Exception as exc:
                if len(errors) < 5:
                    errors.append(str(exc)[:180])

    elapsed = max(time.perf_counter() - started, 1e-9)
    failed = total_requests - completed
    return {
        "ok": True,
        "completed": completed,
        "failed": failed,
        "total_requests": total_requests,
        "bytes_echoed": bytes_echoed,
        "elapsed_sec": elapsed,
        "throughput_mbps": (bytes_echoed / (1024 * 1024)) / elapsed,
        "requests_per_second": completed / elapsed,
        "p50_ms": percentile(latencies, 0.50),
        "p95_ms": percentile(latencies, 0.95),
        "p99_ms": percentile(latencies, 0.99),
        "integrity_ok": failed == 0 and completed == total_requests,
        "errors": errors,
    }


BRIDGE = TCPBridgeState()


def format_hex_dump(data: bytes, max_bytes: int = 512) -> str:
    view = data[:max_bytes]
    lines = []
    for offset in range(0, len(view), 16):
        row = view[offset : offset + 16]
        hex_part = " ".join(f"{b:02X}" for b in row)
        ascii_part = "".join(chr(b) if 32 <= b <= 126 else "." for b in row)
        lines.append(f"{offset:04X}  {hex_part:<47}  |{ascii_part}|")
    if len(data) > max_bytes:
        lines.append(f"... ({len(data) - max_bytes:,} more bytes truncated in inspector view) ...")
    return "\n".join(lines)


class FrontendHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # Keep terminal clean

    def _send_json(self, status: int, obj: dict):
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self):
        try:
            content_len = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"ok": False, "error": "Invalid Content-Length header."})
            return None
        if content_len < 0 or content_len > 1_100_000:
            self._send_json(413, {"ok": False, "error": "Request body is too large."})
            return None
        body = self.rfile.read(content_len) if content_len else b"{}"
        try:
            return json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"ok": False, "error": "Invalid JSON or UTF-8 request body."})
            return None

    def do_GET(self):
        if self.path == "/" or self.path.startswith("/index.html"):
            html_bytes = HTML_FRONTEND.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html_bytes)))
            self.end_headers()
            self.wfile.write(html_bytes)
        elif self.path == "/api/status":
            alive, reason, msg = BRIDGE.check_alive()
            self._send_json(200, {"connected": alive, "disconnect_reason": reason, "message": msg})
        else:
            self.send_error(404)

    def do_POST(self):
        data = self._read_json()
        if data is None:
            return
        if not isinstance(data, dict):
            self._send_json(400, {"ok": False, "error": "JSON body must be an object."})
            return

        if self.path == "/api/connect":
            host = str(data.get("host", "127.0.0.1")).strip()
            if not host or len(host) > 255:
                self._send_json(400, {"ok": False, "error": "Host must contain 1 to 255 characters."})
                return
            try:
                port = int(data.get("port", 8080))
                if not (1 <= port <= 65535):
                    raise ValueError
            except (TypeError, ValueError):
                self._send_json(400, {"ok": False, "error": "Port must be between 1 and 65535."})
                return

            try:
                BRIDGE.connect(host, port)
                self._send_json(200, {"ok": True})
            except Exception as exc:
                self._send_json(502, {"ok": False, "error": f"Could not connect to {host}:{port} ({exc})"})

        elif self.path == "/api/disconnect":
            BRIDGE.disconnect()
            self._send_json(200, {"ok": True})

        elif self.path == "/api/send":
            mode = data.get("mode", "text")
            try:
                if mode == "bulk":
                    size = int(data.get("size", 32768))
                    if not (1 <= size <= 1048576):
                        raise ValueError("Bulk payload size must be between 1 byte and 1 MB.")
                    pattern = b"ECHO_STREAM_BLOCK_0123456789ABCDEF_"
                    payload = (pattern * ((size // len(pattern)) + 1))[:size]
                elif mode == "text":
                    payload = str(data.get("text", "")).encode("utf-8")
                    if len(payload) > 1048576:
                        raise ValueError("Text payload is limited to 1 MB.")
                else:
                    raise ValueError("Unsupported payload mode.")
                echoed, rtt_ms = BRIDGE.send_and_verify(payload)
                preview = echoed[:160].decode("utf-8", errors="replace")
                if len(echoed) > 160:
                    preview += "..."
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "bytes_sent": len(payload),
                        "bytes_echoed": len(echoed),
                        "rtt_ms": rtt_ms,
                        "echo_preview": preview,
                        "hex_dump": format_hex_dump(echoed),
                    },
                )
            except ValueError as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
            except Exception as exc:
                self._send_json(
                    502,
                    {
                        "ok": False,
                        "disconnected": True,
                        "disconnect_reason": BRIDGE.disconnect_reason or "server_closed",
                        "error": str(exc),
                    },
                )

        elif self.path == "/api/benchmark":
            try:
                host = str(data.get("host", "127.0.0.1")).strip()
                port = int(data.get("port", 8080))
                clients = int(data.get("clients", 8))
                requests = int(data.get("requests_per_client", 10))
                payload_size = int(data.get("payload_size", 16384))
                result = run_concurrency_benchmark(host, port, clients, requests, payload_size)
                self._send_json(200, result)
            except (TypeError, ValueError) as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
        else:
            self.send_error(404)


def launch_app_window(url: str):
    """Opens the frontend in native app-window mode (Edge/Chrome --app) or default browser."""
    if os.name == "nt":
        candidates = [
            shutil.which("msedge"),
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            shutil.which("chrome"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        ]
        for exe in candidates:
            if exe and os.path.exists(exe):
                try:
                    subprocess.Popen([exe, f"--app={url}", "--window-size=1280,820"])
                    return
                except Exception:
                    pass
    webbrowser.open(url)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FrontendHandler)
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/"

    print("====================================================")
    print("  ECHO//PULSE — Go TCP Echo Dashboard")
    print(f"  Running at: {url}")
    print("  Press Ctrl+C in this terminal to stop the GUI.")
    print("====================================================")

    threading.Timer(0.3, launch_app_window, args=(url,)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down GUI bridge...")
    finally:
        BRIDGE.disconnect()
        server.server_close()


if __name__ == "__main__":
    main()

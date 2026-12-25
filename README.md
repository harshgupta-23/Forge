# Forge — Local-First AI Agent with Stateful Conversation Branching

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-macOS%20%7C%20Linux%20%7C%20Windows-lightgrey)](#)
[![Docker Support](https://img.shields.io/badge/Docker-Ready-2496ED?logo=docker)](#)
[![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph-blue?logo=python)](https://github.com/langchain-ai/langgraph)
[![Tauri v2](https://img.shields.io/badge/Desktop-Tauri_v2-FFC131?logo=tauri)](https://tauri.app)

> **Forge** is a local-first desktop AI agent designed for non-linear reasoning. Instead of linear chat threads, Forge renders your conversation as an interactive decision tree so you can branch from any previous turn, undo dead-end paths, search attached files locally, and execute code inside sandboxed guardrails.

![Forge UI](docs/screenshot.png)

---

## 🌟 Key Features

### 🌿 Visual Decision Tree & Conversation Branching
- **Non-Linear Reasoning:** Explore parallel approaches on a pan/zoom SVG canvas without losing earlier context.
- **Time-Travel Rollback:** Jump back to any prior turn—or the session root (`node_root`)—to fork a clean branch or undo an entire side branch.
- **Session Persistence:** All sessions, branches, and custom node labels are persisted locally in SQLite and survive app restarts.

### ⚡ Context-Optimized Agent Loop
- **Self-Cleaning Context:** Automatically tombstones resolved tool errors and truncates bulky historical outputs before LLM calls while keeping your root goal and recent turns verbatim.
- **On-Demand Summarisation:** Compress long branches into a concise summary with one click.
- **Two-Strike Loop Breaker:** Detects repeated identical failing tool calls, injects recovery guidance on Strike 1, and halts on Strike 2.

### 🔍 Local Hybrid Knowledge Retrieval (RAG)
- **Zero-Server Hybrid Search:** Attached files are automatically chunked and indexed into local SQLite, combining vector cosine similarity with keyword matching via Reciprocal Rank Fusion (RRF).

### 🛡️ Sandboxed Execution & Security Guardrails
- **Workspace Path Jail:** File tools are confined to your configured workspace directory; `.ssh`, `.aws`, `.env`, and `config.json` are unconditionally blocked, while user-attached files receive file-scoped read authorization.
- **Subprocess & Sandbox Isolation:** Python scripts undergo AST static inspection (`eval`/`exec`/`ctypes`/`pty`/`winreg` blocked), run with scrubbed environment variables (no leaked API keys), and use Linux Bubblewrap (`bwrap`) when available.
- **Outbound DLP Redaction:** API keys, private keys, and database credentials are masked before reaching the model or UI, and tool outputs are wrapped in `<tool_output>` delimiters.

---

## 🛠️ Built-in Tools

| Tool | What It Does |
|---|---|
| `run_local_python_script` | Runs Python code inside an AST-checked, env-scrubbed, Bubblewrap-sandboxed subprocess |
| `semantic_search` | Local hybrid vector + keyword RRF search over attached documents |
| `web_search` | Live internet search via DuckDuckGo |
| `read_file` / `write_file` / `list_directory` | Workspace-jailed file operations |
| **Custom `@tool` Extensions** | Drop any Python file with a LangChain `@tool` function into `~/.forge/tools/` |

---

## 🚀 Quickstart

### Prebuilt Desktop Apps (Zero Setup)
Download the standalone installer from [Releases](https://github.com/harshgupta-23/Forge/releases) — no Python or Node.js required:
- **Windows**: `.msi` installer
- **Linux**: `.AppImage` or `.deb` package

---

### Running from Source / Docker

#### Prerequisites
- Python 3.11+
- Node.js 18+
- Rust & Cargo (for native desktop builds)

#### 1. Local Desktop Setup
```bash
git clone https://github.com/harshgupta-23/Forge.git
cd Forge

# Linux / macOS
bash linux/setup.sh
bash linux/start.sh

# Windows
windows\setup.bat
windows\start.bat
```

#### 2. Run Backend with Docker
```bash
docker compose up -d
```

#### 3. Run Tests
```bash
# Runs all 4 test suites (graph, storage, RAG, security)
npm test
```

---

## 🏛️ Architecture

- **Desktop Client (`src/`, `src-tauri/`):** Tauri v2 shell + Vanilla JS unified console and pan/zoom SVG tree canvas.
- **Backend Gateway (`python_backend/server/`):** FastAPI WebSocket streaming server with Pydantic inbound event validation.
- **Agent & Storage (`python_backend/engine/`, `storage/`, `rag/`, `tools/`):** 3-node LangGraph `StateGraph` (`agent ⇄ tools / recovery`), local SQLite checkpointer (`AsyncSqliteSaver` with WAL mode), local RRF vector store, and built-in security guardrails.

> 📖 For full architecture diagrams, state flow, and security details, see [**`docs/ARCHITECTURE.md`**](docs/ARCHITECTURE.md).

---

## 📄 License

Distributed under the Apache 2.0 License. See [LICENSE](LICENSE) for details.

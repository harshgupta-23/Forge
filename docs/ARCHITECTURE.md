# Forge — System Architecture

---

## 1. High-Level Architecture

```
┌────────────────────────────────────────────────────────────────┐
│                     Tauri v2 Desktop Shell                     │
│  ┌──────────────────────────┐  ┌────────────────────────────┐  │
│  │ Rust Core (src-tauri/)   │  │ Frontend UI (src/)         │  │
│  │ - Embedded Python sidecar│  │ - Unified prompt console   │  │
│  │ - Native file drag-drop  │  │ - Pan/zoom SVG tree canvas │  │
│  └──────────────────────────┘  └─────────────▲──────────────┘  │
└──────────────────────────────────────────────┼─────────────────┘
                                               │ ws://localhost:8765/ws
                                               │ + POST /api/upload, GET /health
┌──────────────────────────────────────────────▼─────────────────┐
│                 FastAPI Server (python_backend/server)         │
│  - Pydantic discriminated union validation on inbound events   │
│  - Token-by-token streaming & 5s graceful shutdown guard       │
└──────────────────────────────▲─────────────────────────────────┘
                               │
┌──────────────────────────────▼─────────────────────────────────┐
│             LangGraph Engine (python_backend/engine)           │
│  - StateGraph: agent -> should_continue -> (tools|recovery|END)│
│  - Gemma-safe strict role alternation (build_model_contents)   │
│  - JIT DynamicContextPruner (tombstoning + truncation)         │
└───────────▲──────────────────────▲───────────────────▲─────────┘
            │                      │                   │
┌───────────▼──────────┐ ┌─────────▼────────┐ ┌────────▼─────────┐
│ SQLite Persistence   │ │ Local Hybrid RAG │ │ Sandboxed Tools  │
│ - AsyncSqliteSaver   │ │ - Chunking       │ │ - Path jail      │
│ - Metadata & labels  │ │ - Embeddings     │ │ - AST check      │
│ - Subtree undo       │ │ - SQLite + RRF   │ │ - Env scrub+bwrap│
└──────────────────────┘ └──────────────────┘ └──────────────────┘
```

---

## 2. LangGraph State Machine (`engine/graph.py`)

```
        [ User Message ]
               │
               ▼
       ┌───► agent ◄───────────┐
       │       │               │
       │       ▼               │
       │  should_continue      │
       │    ├──► END           │
       │    ├──► tools ────────┤
       │    └──► recovery ─────┘
       │       (Strike 1 hint;
       │        Strike 2 -> END)
```

1. **`agent` (`engine/nodes/agent.py`)**: Runs `DynamicContextPruner` on history, formats messages with strict Gemma role alternation (`build_model_contents`), streams response tokens through `StreamingThoughtFilter` (suppressing `<thought>` tags), and collects OpenAI-format tool calls.
2. **`should_continue` (`engine/nodes/evaluator.py`)**:
   - Stops if cancelled, no tool calls remain, or `iteration >= 15`.
   - Tracks failing tool signatures `(tool_name, normalized_args)`.
   - **Strike 1**: Routes to `recovery`, which injects a schema-compliant `ToolMessage` telling the model not to repeat the failed call.
   - **Strike 2**: Halts immediately to `END`.
3. **`tools` (`engine/nodes/tools.py`)**: Syncs attached files into the security context, executes tools in a thread pool, masks secrets (`mask_secrets`), and wraps output in `<tool_output name="..." safe_data_only="true">`.

---

## 3. SQLite Checkpointing & Tree Branching (`storage/`)

- **`checkpointer.py`**: Manages `AsyncSqliteSaver` at `~/.forge/forge_checkpoints.db` (with `:memory:` fallback and daemon worker threads so shutdown never hangs).
- **`tree_adapter.py`**: Filters LangGraph snapshots to completed turn boundaries (`snapshot.next == ()`), walks `parent_checkpoint_id` to reconstruct parent-child edges, and honors `allow_root_active=True` so users can branch directly from `node_root`.
- **`metadata.py` & `session_manager.py`**: Stores mutable node labels (`forge_checkpoint_metadata`) and indexed session summaries (`forge_session_summaries`) via a shared SQLite helper (`storage/db.py`), plus cascading subtree `undo()` and session CRUD.

---

## 4. Context Compaction (`engine/pruner.py`)

Runs non-destructively before every LLM call (full checkpoints remain untouched in SQLite):
- **Invariants**: Turn 1 (root prompt) and the most recent 2 turns are always kept verbatim.
- **Error Tombstoning**: Historical failed `ToolMessage` tracebacks are replaced with a single-line summary (`[Earlier tool error pruned: ...]`).
- **Bulky Output Truncation**: Historical tool outputs exceeding 350 estimated tokens are trimmed to head + tail lines.
- **Low-Relevance Condensation**: Long historical assistant turns with low keyword overlap against the active query are condensed to their first two sentences.

---

## 5. Local Hybrid RAG (`rag/`)

1. **Ingestion (`rag/ingestion.py`)**: Attached files (up to 50 MB) are recursively split on paragraph/line/sentence boundaries (800 chars, 100 overlap) and embedded via the configured OpenAI-compatible embeddings endpoint (with deterministic SHA-256 hash vector fallback offline).
2. **Retrieval (`rag/vector_store.py`)**: Pulls bounded SQLite candidates (`session_id` isolated), ranks separately by cosine similarity and keyword term overlap, and fuses the two rank lists via Reciprocal Rank Fusion:
   $$RRF(d) = \sum_{m \in \{\text{vec},\text{kw}\}} \frac{1}{60 + \text{rank}_m(d)}$$

---

## 6. Security Guardrails (`tools/security.py`, `tools/run_local_python_script.py`)

1. **Workspace Path Jail (`is_path_safe`)**: Confines file tools to `AGENT_WORK_DIR`, resolves symlinks and `..` traversal, and unconditionally blocks `.ssh`, `.aws`, `.env`, `config.json`, and OS directories. User-attached files outside the workspace get single-file read authorization.
2. **AST Static Inspection (`_inspect_code_ast`)**: Rejects `ctypes`, `pty`, `winreg`, and `eval`/`exec`/`compile` before running Python scripts.
3. **Subprocess Env Scrubbing + Linux `bwrap`**: Strips `KEY`/`SECRET`/`TOKEN`/`PASSWORD`/`DATABASE_URL` env vars; on Linux wraps execution with Bubblewrap (`--ro-bind / /`, writable workspace only, `--tmpfs` over `~/.ssh` and `~/.aws`).
4. **Prompt Injection Delimiters & Outbound DLP**: Wraps tool results in `<tool_output safe_data_only="true">` and redacts API keys, private keys, and DB passwords via `mask_secrets`.

---

## 7. Test Suites (`npm test`)

| File | Coverage |
|---|---|
| `tests/test_graph.py` | Inbound Pydantic validation, Gemma alternation, `<thought>` stream filter, 3-node graph, 2-strike loop recovery, context pruner, `/health` & `/api/upload` |
| `tests/test_storage.py` | SQLite checkpointer, branching from turn & `node_root`, node labels, subtree undo, session CRUD |
| `tests/test_rag.py` | Recursive chunking, cosine similarity, RRF fusion, SQLite ingestion & session isolation |
| `tests/test_security.py` | Path jail, blocklist, attached-file scope, env scrubbing, DLP masking, AST inspection |

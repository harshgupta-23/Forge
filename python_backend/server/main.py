"""main.py — FastAPI app factory, SQLite checkpointer lifespan, health/upload endpoints, and Uvicorn runner."""

import asyncio
import base64
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn

from server.dependencies import UPLOAD_DIR
from server.routes.ws import ws_router, set_server_instance, active_sockets


class FileUploadModel(BaseModel):
    name: str
    content_base64: str


@asynccontextmanager
async def lifespan(app: FastAPI):
    from storage import checkpoint_manager, metadata_store, session_manager
    from engine.graph import build_graph, set_compiled_graph
    from rag.vector_store import get_vector_store

    checkpointer = await checkpoint_manager.initialize()
    await metadata_store.setup()
    await get_vector_store().initialize()

    graph = build_graph(checkpointer=checkpointer)
    set_compiled_graph(graph)
    await session_manager.sync_missing_summaries(graph)

    print("[server] Forge FastAPI backend ready (SQLite checkpointer + local RAG)")
    yield
    await checkpoint_manager.close()
    await metadata_store.close()


def create_app() -> FastAPI:
    app = FastAPI(title="Forge Agent API", version="2.0.0", lifespan=lifespan)

    origins_env = os.environ.get("ALLOWED_ORIGINS", "*").strip()
    origins = ["*"] if origins_env == "*" else [o.strip() for o in origins_env.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    async def health():
        return {"status": "ok", "service": "Forge Agent Backend", "active_connections": len(active_sockets)}

    @app.post("/api/upload")
    async def upload_file(payload: FileUploadModel):
        try:
            UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
            safe_name = Path(payload.name).name or "attached_file"
            file_path = UPLOAD_DIR / safe_name
            data = base64.b64decode(payload.content_base64)
            await asyncio.to_thread(file_path.write_bytes, data)
            return {"status": "ok", "name": safe_name, "path": str(file_path.resolve())}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Upload failed: {exc}")

    app.include_router(ws_router)
    return app


app = create_app()


def run_server(host: str = "localhost", port: int = 8765):
    server = uvicorn.Server(uvicorn.Config(app=app, host=host, port=port, log_level="info", loop="asyncio"))
    set_server_instance(server)
    print(f"[server] Listening on http://{host}:{port} and ws://{host}:{port}/ws")
    server.run()


if __name__ == "__main__":
    run_server()

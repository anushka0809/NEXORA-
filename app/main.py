from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .registry import describe_tools, run_tool
from .storage import Store


def create_app(store: Store | None = None) -> FastAPI:
    store = store or Store()
    app = FastAPI(title="NEXORA", description="Secure AI Agent Tool Infrastructure")
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"], allow_headers=["*"])
    app.state.store = store

    @app.get("/tools")
    def list_tools():
        return describe_tools()

    @app.post("/tools/{tool_name}")
    async def call_tool(tool_name: str, request: Request):
        try:
            body = await request.json()
        except Exception:
            body = None
        result = await run_in_threadpool(run_tool, store, tool_name, body)
        status = 404 if (not result["ok"] and result["error"]["message"].startswith("Unknown tool")) else 200
        return JSONResponse(result, status_code=status)

    @app.post("/reset")
    def reset():
        store.reset()
        return {"ok": True, "data": {"reset": True}}

    @app.get("/health")
    def health():
        return {"ok": True}

    return app


app = create_app()

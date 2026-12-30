"""Local dashboard for the demo runs.

Serves web/index.html and a small JSON API over the traces written by the demo.
Binds to 127.0.0.1 by default.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from agenttaint_coinstats.agent import SCENARIOS, run_scenario
from agenttaint_coinstats.coinstats_client import resolve_mode

WEB = Path(__file__).resolve().parents[2] / "web"


def create_app(state_dir: Path) -> FastAPI:
    app = FastAPI(title="AgentTaint for CoinStats portfolio agent", docs_url=None, redoc_url=None)
    state_dir = Path(state_dir)

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(WEB / "index.html")

    @app.get("/api/runs")
    def runs() -> JSONResponse:
        out = []
        for name in SCENARIOS:
            p = state_dir / f"trace-{name}.json"
            if p.exists():
                out.append(json.loads(p.read_text(encoding="utf-8")))
        mode = out[0].get("data_mode") if out else resolve_mode(None)
        return JSONResponse({"runs": out, "data_mode": mode, "key_configured": bool(os.environ.get("COINSTATS_API_KEY"))})

    @app.post("/api/run/{scenario}")
    async def rerun(scenario: str, mode: str | None = None) -> JSONResponse:
        if scenario not in SCENARIOS:
            raise HTTPException(404, "unknown scenario")
        trace = await run_scenario(scenario, state_dir, mode=mode)
        return JSONResponse(trace)

    return app


def main(argv: list[str] | None = None) -> int:
    import uvicorn

    p = argparse.ArgumentParser()
    p.add_argument("--state-dir", default=os.environ.get("DEMO_STATE_DIR", ".run"))
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8766")))
    args = p.parse_args(argv)
    uvicorn.run(create_app(Path(args.state_dir)), host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

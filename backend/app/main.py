"""
场序控制面：只回 title/summary/lines/table/report/ok，禁止把原始结构包甩给页面。
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from harness import collision, dual_slot, suite

app = FastAPI(title="场序", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def ui_only(payload: dict) -> dict:
    out: dict[str, Any] = {
        "title": payload.get("title") or "",
        "summary": payload.get("summary") or "",
        "lines": list(payload.get("lines") or []),
    }
    if payload.get("table") is not None:
        out["table"] = payload["table"]
    if payload.get("report"):
        out["report"] = payload["report"]
    if "ok" in payload:
        out["ok"] = bool(payload["ok"])
    return out


@app.get("/api/health")
def health():
    return ui_only(
        {
            "title": "健康",
            "summary": "场序控制面可用",
            "lines": ["扫描线时序观测就绪"],
            "ok": True,
        }
    )


@app.get("/api/catalog")
def api_catalog():
    return ui_only(suite.catalog_view())


@app.post("/api/hline")
def api_hline():
    return ui_only(suite.run_simulation())


@app.get("/api/vline")
def api_vline():
    return ui_only(suite.vline_view())


@app.get("/api/sync")
def api_sync():
    return ui_only(suite.sync_view())


@app.post("/api/porch")
def api_porch():
    return ui_only(suite.run_porch())


@app.get("/api/window")
def api_window():
    return ui_only(suite.window_view())


@app.get("/api/coords")
def api_coords():
    return ui_only(suite.coords_view())


@app.post("/api/mid")
def api_mid():
    return ui_only(suite.run_mid())


@app.post("/api/synth")
def api_synth():
    return ui_only(suite.run_synth())


@app.get("/api/dual")
def api_dual():
    return ui_only(dual_slot.dual_view())


@app.post("/api/neighbor")
def api_neighbor():
    return ui_only(suite.run_neighbor())


@app.post("/api/suite")
def api_suite():
    return ui_only(suite.run_suite())


@app.get("/api/collision-policy")
def api_collision_policy():
    """当前当拍重合口径与两套样本基数（只读，不跑仿真）。"""
    return ui_only(collision.collision_view())


@app.post("/api/collision-policy")
async def api_set_collision_policy(request: Request):
    """翻转/设置当拍口径并冷启动持久化；body: {"policy": "kill"|"keep"}。"""
    try:
        body = await request.json()
    except Exception:
        body = {}
    policy = (body or {}).get("policy") or (body or {}).get("mode")
    try:
        collision.set_policy(policy, source="api")
    except ValueError as exc:
        return ui_only({"title": "当拍重合口径", "summary": str(exc), "ok": False})
    return ui_only(collision.collision_view())


@app.post("/api/collision/run")
def api_run_collision():
    """按当前口径跑 RTL 当拍对拍并刷新 meta/总页账本。"""
    collision.run_collision()
    return ui_only(collision.collision_view())


@app.get("/api/guide")
def api_guide():
    return ui_only(suite.guide_view())

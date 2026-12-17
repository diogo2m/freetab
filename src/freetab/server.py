"""Servidor local HTTP + WebSocket que faz a ponte entre a CLI/motor e a extensão."""

from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from aiohttp import WSMsgType, web

from freetab.archiver import archive_plan, backup_archive_targets, restore_archive_backups
from freetab.config import load_config
from freetab.engine import build_action_plan
from freetab.models import ActionPlan, BrowserSnapshot, DefaultsConfig


@dataclass
class HistoryEntry:
    """Registro de uma execução de apply para suportar Undo e Redo."""

    plan: ActionPlan
    defaults: DefaultsConfig
    applied_at: datetime
    file_backups: dict[str, str | None] = field(default_factory=dict)
    reopened_tab_ids: list[int] = field(default_factory=list)


class BridgeState:
    """Mantém a conexão ativa com a extensão, configuração e pilhas de Undo/Redo."""

    def __init__(self, config_path: Path) -> None:
        self.config_path = config_path
        self.ws: web.WebSocketResponse | None = None
        self.pending: dict[str, asyncio.Future[Any]] = {}
        self.undo_stack: list[HistoryEntry] = []
        self.redo_stack: list[HistoryEntry] = []

    @property
    def connected(self) -> bool:
        return self.ws is not None and not self.ws.closed

    async def rpc(self, msg_type: str, payload: dict[str, Any] | None = None, timeout: float = 15.0) -> Any:
        if not self.connected or self.ws is None:
            raise web.HTTPServiceUnavailable(
                text=json.dumps({"error": "Extensão do navegador não está conectada ao servidor."}),
                content_type="application/json",
            )

        req_id = uuid.uuid4().hex
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[Any] = loop.create_future()
        self.pending[req_id] = fut

        message = {"id": req_id, "type": msg_type}
        if payload:
            message.update(payload)

        await self.ws.send_json(message)

        try:
            return await asyncio.wait_for(fut, timeout=timeout)
        finally:
            self.pending.pop(req_id, None)


@web.middleware
async def cors_middleware(request: web.Request, handler: Any) -> web.StreamResponse:
    if request.method == "OPTIONS":
        resp: web.StreamResponse = web.Response(status=204)
    else:
        resp = await handler(request)
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp


def create_app(config_path: Path) -> web.Application:
    app = web.Application(middlewares=[cors_middleware])
    state = BridgeState(config_path=config_path)
    app["state"] = state

    async def handle_ws(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=20.0)
        await ws.prepare(request)

        if state.ws is not None and not state.ws.closed:
            await state.ws.close()
        state.ws = ws

        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    data = json.loads(msg.data)
                    req_id = data.get("id")
                    if req_id and req_id in state.pending:
                        fut = state.pending[req_id]
                        if not fut.done():
                            if data.get("ok", True):
                                fut.set_result(data.get("data"))
                            else:
                                fut.set_exception(RuntimeError(data.get("error", "Erro na extensão")))
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            if state.ws is ws:
                state.ws = None
        return ws

    async def handle_status(request: web.Request) -> web.Response:
        return web.json_response(
            {
                "connected": state.connected,
                "config_path": str(state.config_path),
                "can_undo": len(state.undo_stack) > 0,
                "can_redo": len(state.redo_stack) > 0,
                "undo_count": len(state.undo_stack),
                "redo_count": len(state.redo_stack),
            }
        )

    async def _get_snapshot(request: web.Request) -> BrowserSnapshot:
        if request.can_read_body:
            try:
                body = await request.json()
                if isinstance(body, dict) and "tabs" in body:
                    return BrowserSnapshot.model_validate(body)
            except Exception:
                pass
        tabs_data = await state.rpc("get_tabs")
        return BrowserSnapshot.model_validate({"tabs": tabs_data})

    async def handle_preview(request: web.Request) -> web.Response:
        config = load_config(state.config_path)
        snapshot = await _get_snapshot(request)
        plan = build_action_plan(snapshot, config)
        return web.json_response(json.loads(plan.model_dump_json()))

    async def handle_apply(request: web.Request) -> web.Response:
        config = load_config(state.config_path)
        snapshot = await _get_snapshot(request)
        plan = build_action_plan(snapshot, config)
        now = datetime.now()

        # 1. Salva backup e arquiva em disco primeiro para garantir que nada se perca
        file_backups = backup_archive_targets(plan, config.defaults, now=now)
        written_files = archive_plan(plan, config.defaults, now=now)

        # 2. Envia comandos para a extensão agrupar e fechar guias
        commands = plan.to_extension_commands()
        ext_result = await state.rpc("apply_commands", {"commands": commands})

        # 3. Registra no histórico de Undo e limpa a pilha de Redo
        state.undo_stack.append(
            HistoryEntry(
                plan=plan,
                defaults=config.defaults,
                applied_at=now,
                file_backups=file_backups,
            )
        )
        state.redo_stack.clear()

        return web.json_response(
            {
                "archived_files": [str(p) for p in written_files],
                "extension_result": ext_result,
                "plan": json.loads(plan.model_dump_json()),
                "can_undo": True,
                "can_redo": False,
            }
        )

    async def handle_undo(request: web.Request) -> web.Response:
        if not state.undo_stack:
            return web.json_response({"error": "Nada para desfazer (undo)."}, status=400)

        entry = state.undo_stack[-1]
        ungroup_tab_ids = [t.id for g in entry.plan.groups for t in g.tabs]
        reopen_tabs = [
            {"windowId": a.tab.window_id, "url": a.tab.url}
            for a in entry.plan.archives
            if a.close_tab
        ]

        ext_result = await state.rpc(
            "undo_commands",
            {"commands": {"ungroupTabIds": ungroup_tab_ids, "reopenTabs": reopen_tabs}},
        )
        restored_files = restore_archive_backups(entry.file_backups)

        entry.reopened_tab_ids = ext_result.get("reopenedTabIds", [])
        state.undo_stack.pop()
        state.redo_stack.append(entry)

        return web.json_response(
            {
                "restored_files": restored_files,
                "extension_result": ext_result,
                "can_undo": len(state.undo_stack) > 0,
                "can_redo": len(state.redo_stack) > 0,
            }
        )

    async def handle_redo(request: web.Request) -> web.Response:
        if not state.redo_stack:
            return web.json_response({"error": "Nada para refazer (redo)."}, status=400)

        entry = state.redo_stack[-1]
        entry.file_backups = backup_archive_targets(entry.plan, entry.defaults, now=entry.applied_at)
        written_files = archive_plan(entry.plan, entry.defaults, now=entry.applied_at)

        commands = entry.plan.to_extension_commands()
        if entry.reopened_tab_ids:
            commands["closeTabIds"] = entry.reopened_tab_ids

        ext_result = await state.rpc("apply_commands", {"commands": commands})

        state.redo_stack.pop()
        state.undo_stack.append(entry)

        return web.json_response(
            {
                "archived_files": [str(p) for p in written_files],
                "extension_result": ext_result,
                "can_undo": len(state.undo_stack) > 0,
                "can_redo": len(state.redo_stack) > 0,
            }
        )

    app.router.add_get("/ws", handle_ws)
    app.router.add_get("/status", handle_status)
    app.router.add_post("/preview", handle_preview)
    app.router.add_post("/apply", handle_apply)
    app.router.add_post("/undo", handle_undo)
    app.router.add_post("/redo", handle_redo)
    return app


def run_server(config_path: Path, host: str = "127.0.0.1", port: int = 8765) -> None:
    app = create_app(config_path)
    web.run_app(app, host=host, port=port)

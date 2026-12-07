"""aiohttp async HTTP REST API, WebSocket real-time event stream, and static ui/dist server."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from aiohttp import WSMsgType, web

from engine.constants import UI_DIST_DIR
from engine.core_app import HydraEngineApp
from engine.ipc.auth import TokenAuthenticator


def _ok(engine: HydraEngineApp, data: Any, status: int = 200) -> web.Response:
    return web.json_response(
        {"ok": True, "data": data, "meta": engine.meta()},
        status=status,
    )


def _err(code: str, message: str, status: int = 400, details: Any = None) -> web.Response:
    return web.json_response(
        {
            "ok": False,
            "error": {"code": code, "message": message, "details": details or {}},
        },
        status=status,
    )


async def _json_body(request: web.Request) -> dict[str, Any]:
    if not request.can_read_body:
        return {}
    try:
        raw = await request.json()
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def create_http_app(
    engine: HydraEngineApp,
    auth: TokenAuthenticator,
    ui_dist_dir: Path | None = None,
) -> web.Application:
    dist_dir = ui_dist_dir or UI_DIST_DIR

    @web.middleware
    async def auth_and_error_middleware(request: web.Request, handler: Any) -> web.StreamResponse:
        # CORS headers for local Vite dev server during development
        if request.method == "OPTIONS":
            resp = web.Response(status=204)
            resp.headers["Access-Control-Allow-Origin"] = "*"
            resp.headers["Access-Control-Allow-Methods"] = "GET,POST,PUT,PATCH,DELETE,OPTIONS"
            resp.headers["Access-Control-Allow-Headers"] = "Authorization,Content-Type"
            return resp

        path = request.path
        is_api = path.startswith("/api/v1/")
        is_ws = path in ("/ws/v1/events", "/ws")

        if is_api and path != "/api/v1/health":
            token = auth.extract_from_headers_or_query(
                request.headers.get("Authorization"),
                request.query.get("token"),
            )
            if not auth.verify(token):
                return _err("UNAUTHORIZED", "Valid Bearer token required.", status=401)
        elif is_ws:
            token = auth.extract_from_headers_or_query(
                request.headers.get("Authorization"),
                request.query.get("token"),
            )
            if not auth.verify(token):
                return _err("UNAUTHORIZED", "Valid token required for WebSocket.", status=401)

        try:
            resp = await handler(request)
        except PermissionError as exc:
            resp = _err("FORBIDDEN", str(exc), status=403)
        except FileNotFoundError as exc:
            resp = _err("NOT_FOUND", str(exc), status=404)
        except (ValueError, KeyError) as exc:
            resp = _err("VALIDATION_ERROR", str(exc), status=400)
        except web.HTTPException as exc:
            raise exc
        except Exception as exc:
            engine.audit.log("ERROR", "http", f"Unhandled error on {request.method} {path}: {exc}")
            resp = _err("INTERNAL_ERROR", str(exc), status=500)

        if not isinstance(resp, web.WebSocketResponse):
            resp.headers["Access-Control-Allow-Origin"] = "*"
        return resp

    app = web.Application(middlewares=[auth_and_error_middleware], client_max_size=16 * 1024 * 1024)
    app["engine"] = engine
    app["auth"] = auth

    # ---- Health & Status ----
    async def handle_health(_req: web.Request) -> web.Response:
        return _ok(engine, engine.get_health())

    async def handle_status(_req: web.Request) -> web.Response:
        data = await asyncio.to_thread(engine.get_status)
        return _ok(engine, data)

    # ---- Hardware ----
    async def handle_hardware_get(_req: web.Request) -> web.Response:
        data = await asyncio.to_thread(engine.get_hardware, False)
        return _ok(engine, data)

    async def handle_hardware_refresh(_req: web.Request) -> web.Response:
        data = await asyncio.to_thread(engine.get_hardware, True)
        return _ok(engine, data)

    # ---- Config (Transactional Draft / Apply / Cancel / Diff / Reset) ----
    async def handle_config_get(_req: web.Request) -> web.Response:
        return _ok(engine, engine.get_config_state())

    async def handle_config_diff(req: web.Request) -> web.Response:
        prof = req.query.get("profile") or None
        return _ok(engine, engine.get_config_diff(profile=prof))

    async def handle_config_draft_patch(req: web.Request) -> web.Response:
        body = await _json_body(req)
        return _ok(engine, engine.patch_config_draft(body))

    async def handle_config_apply(_req: web.Request) -> web.Response:
        data = await asyncio.to_thread(engine.apply_config)
        return _ok(engine, data)

    async def handle_config_cancel(_req: web.Request) -> web.Response:
        return _ok(engine, engine.cancel_config())

    async def handle_config_reset(_req: web.Request) -> web.Response:
        data = await asyncio.to_thread(engine.reset_config)
        return _ok(engine, data)

    # ---- Devices & Displays ----
    async def handle_devices_assign(req: web.Request) -> web.Response:
        body = await _json_body(req)
        if "device_id" not in body and not body.get("device_ids"):
            return _err("VALIDATION_ERROR", "Missing required field 'device_id'.")
        data = await asyncio.to_thread(engine.dispatch_rpc, "devices.assign", body)
        return _ok(engine, data)

    async def handle_devices_video_outputs(req: web.Request) -> web.Response:
        body = await _json_body(req)
        if "surface_id" not in body or "output_id" not in body:
            return _err("VALIDATION_ERROR", "Fields 'surface_id' and 'output_id' are required.")
        data = engine.update_video_outputs(
            surface_id=str(body["surface_id"]),
            output_id=str(body["output_id"]),
            allow_clone=bool(body.get("allow_clone", False)),
            cloned_outputs=body.get("cloned_outputs"),
            hardware_cursor=body.get("hardware_cursor"),
        )
        return _ok(engine, data)

    async def handle_devices_indicate(req: web.Request) -> web.Response:
        body = await _json_body(req)
        if "device_id" not in body:
            return _err("VALIDATION_ERROR", "Field 'device_id' is required.")
        data = await asyncio.to_thread(engine.dispatch_rpc, "devices.indicate", body)
        return _ok(engine, data)

    async def handle_devices_custom_icon(req: web.Request) -> web.Response:
        body = await _json_body(req)
        target = str(body.get("device_id") or body.get("target") or body.get("device_class") or "")
        filename = str(body.get("filename") or body.get("icon_name") or "")
        data_b64 = str(body.get("data_base64") or body.get("data_url") or "")
        if not target:
            return _err("VALIDATION_ERROR", "Field 'device_id' (or 'target') is required.")
        data = engine.config.save_custom_icon(target, filename, data_b64)
        return _ok(engine, data)

    async def handle_devices_custom_icons_list(_req: web.Request) -> web.Response:
        return _ok(engine, engine.config.list_custom_icons())

    async def handle_devices_custom_icon_file(req: web.Request) -> web.StreamResponse:
        fname = Path(req.match_info["filename"]).name
        fpath = engine.config.userimages_dir / fname
        if not fpath.exists():
            return _err("NOT_FOUND", f"Custom icon not found: {fname}", status=404)
        return web.FileResponse(fpath)

    async def handle_displays_split(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = await asyncio.to_thread(engine.dispatch_rpc, "displays.split", body)
        return _ok(engine, data)

    async def handle_displays_identify(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = await asyncio.to_thread(engine.dispatch_rpc, "displays.identify", body)
        return _ok(engine, data)

    async def handle_displays_reset_video(_req: web.Request) -> web.Response:
        data = await asyncio.to_thread(engine.dispatch_rpc, "displays.reset_video", {})
        return _ok(engine, data)

    # ---- Input ----
    async def handle_input_simulate(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = engine.dispatch_rpc("input.simulate_activity", body)
        return _ok(engine, data)

    async def handle_input_switch(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = await asyncio.to_thread(engine.dispatch_rpc, "input.switch", body)
        return _ok(engine, data)

    # ---- Service & Workplaces ----
    async def handle_service_enable(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = await asyncio.to_thread(engine.set_service_enabled, bool(body.get("enabled", True)))
        return _ok(engine, data)

    async def handle_workplaces_start(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = await asyncio.to_thread(
            engine.start_workplaces,
            body.get("seat_id"),
            bool(body.get("show_overlays", True)),
        )
        return _ok(engine, data)

    async def handle_workplaces_stop(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = await asyncio.to_thread(engine.stop_workplaces, body.get("seat_id"))
        return _ok(engine, data)

    async def handle_workplace_id_start(req: web.Request) -> web.Response:
        wid = int(req.match_info["id"])
        body = await _json_body(req)
        data = await asyncio.to_thread(
            engine.start_workplaces, wid, bool(body.get("show_overlays", True))
        )
        return _ok(engine, data)

    async def handle_workplace_id_stop(req: web.Request) -> web.Response:
        wid = int(req.match_info["id"])
        data = await asyncio.to_thread(engine.stop_workplaces, wid)
        return _ok(engine, data)

    async def handle_workplace_relogin(req: web.Request) -> web.Response:
        wid = int(req.match_info["id"])
        data = await asyncio.to_thread(engine.dispatch_rpc, "workplaces.relogin", {"id": wid})
        return _ok(engine, data)

    async def handle_workplace_lock(req: web.Request) -> web.Response:
        wid = int(req.match_info["id"])
        body = await _json_body(req)
        data = await asyncio.to_thread(
            engine.dispatch_rpc,
            "workplaces.lock",
            {"id": wid, "locked": bool(body.get("locked", True))},
        )
        return _ok(engine, data)

    async def handle_workplace_autologon(req: web.Request) -> web.Response:
        wid = int(req.match_info["id"])
        body = await _json_body(req)
        body["id"] = wid
        data = await asyncio.to_thread(engine.dispatch_rpc, "workplaces.autologon", body)
        return _ok(engine, data)

    # ---- Audio, Network, Proxy ----
    async def handle_audio_set_default(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = await asyncio.to_thread(engine.dispatch_rpc, "audio.set_default", body)
        return _ok(engine, data)

    async def handle_network_ip_alias(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = await asyncio.to_thread(engine.dispatch_rpc, "network.ip_alias", body)
        return _ok(engine, data)

    async def handle_proxy_test(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = await asyncio.to_thread(engine.dispatch_rpc, "proxy.test", body)
        return _ok(engine, data)

    # ---- Profiles & Backups ----
    async def handle_profiles_list(_req: web.Request) -> web.Response:
        return _ok(engine, {"profiles": engine.config.list_profiles()})

    async def handle_profiles_save(req: web.Request) -> web.Response:
        body = await _json_body(req)
        if not body.get("name"):
            return _err("VALIDATION_ERROR", "Field 'name' is required.")
        meta = engine.config.save_profile(str(body["name"]), str(body.get("description", "")))
        return _ok(engine, {"profile": meta, "profiles": engine.config.list_profiles()})

    async def handle_profiles_load(req: web.Request) -> web.Response:
        name = req.match_info["name"]
        engine.config.load_profile_to_draft(name)
        st = engine.get_config_state()
        engine.emit_event(
            "config.staged",
            {"dirty": st["dirty"], "requires_reboot": st["requires_reboot"], "pending_count": st["pending_count"]},
        )
        return _ok(engine, st)

    async def handle_profiles_delete(req: web.Request) -> web.Response:
        name = req.match_info["name"]
        deleted = engine.config.delete_profile(name)
        return _ok(engine, {"deleted": deleted, "profiles": engine.config.list_profiles()})

    async def handle_backup_export(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = await asyncio.to_thread(engine.dispatch_rpc, "backup.export", body)
        return _ok(engine, data)

    async def handle_backup_import(req: web.Request) -> web.Response:
        body = await _json_body(req)
        if not body.get("path"):
            return _err("VALIDATION_ERROR", "Field 'path' is required.")
        data = await asyncio.to_thread(engine.dispatch_rpc, "backup.import", body)
        return _ok(engine, data)

    # ---- System Tools, Restore Point, Reboot, Filesystem ----
    async def handle_restore_point(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = await asyncio.to_thread(engine.dispatch_rpc, "system.restore_point", body)
        return _ok(engine, data)

    async def handle_open_tool(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = await asyncio.to_thread(engine.dispatch_rpc, "system.open_tool", body)
        return _ok(engine, data)

    async def handle_system_reboot(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = await asyncio.to_thread(engine.dispatch_rpc, "system.reboot", body)
        return _ok(engine, data)

    async def handle_filesystem_browse(req: web.Request) -> web.Response:
        path = req.query.get("path", "")
        data = await asyncio.to_thread(engine.browse_filesystem, path)
        return _ok(engine, data)

    # ---- Drivers, Licensing, Diagnostics, Logs, Events ----
    async def handle_drivers_status(_req: web.Request) -> web.Response:
        data = await asyncio.to_thread(engine.dispatch_rpc, "drivers.status", {})
        return _ok(engine, data)

    async def handle_license_get(_req: web.Request) -> web.Response:
        return _ok(engine, engine.licensing.get_status())

    async def handle_license_activate(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = engine.dispatch_rpc("license.activate", body)
        if not data.get("ok"):
            return _err("LICENSE_ERROR", str(data.get("error", "Activation failed")), status=400)
        return _ok(engine, data)

    async def handle_license_deactivate(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = engine.dispatch_rpc("license.deactivate", body)
        return _ok(engine, data)

    async def handle_license_clear(_req: web.Request) -> web.Response:
        return _ok(engine, engine.licensing.clear_licenses())

    async def handle_license_make_master(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = engine.dispatch_rpc("license.make_master", body)
        return _ok(engine, data)

    async def handle_license_check_updates(_req: web.Request) -> web.Response:
        return _ok(engine, engine.licensing.check_updates())

    async def handle_license_history_txt(_req: web.Request) -> web.Response:
        txt = engine.licensing.export_history_text()
        return web.Response(
            text=txt,
            content_type="text/plain",
            headers={"Content-Disposition": 'attachment; filename="HydraDesk-activation-history.txt"'},
        )

    async def handle_diagnostics_report(req: web.Request) -> web.Response:
        body = await _json_body(req)
        data = await asyncio.to_thread(engine.generate_diagnostics_report, body)
        return _ok(engine, data)

    async def handle_diagnostics_download(req: web.Request) -> web.StreamResponse:
        fname = Path(req.match_info["filename"]).name
        fpath = engine.data_dir / "reports" / fname
        if not fpath.exists():
            return _err("NOT_FOUND", f"Report file not found: {fname}", status=404)
        return web.FileResponse(fpath)

    async def handle_logs_get(req: web.Request) -> web.Response:
        limit = int(req.query.get("limit", "100"))
        level = req.query.get("level") or None
        category = req.query.get("category") or None
        return _ok(engine, {"logs": engine.audit.query(limit=limit, min_level=level, category=category)})

    async def handle_events_recent(req: web.Request) -> web.Response:
        limit = int(req.query.get("limit", "50"))
        return _ok(engine, {"events": engine.get_recent_events(limit=limit)})

    # ---- WebSocket Real-Time Event Stream ----
    async def handle_ws_events(req: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=25.0)
        await ws.prepare(req)
        loop = asyncio.get_running_loop()
        q = engine.subscribe_events(loop)

        # Send immediate hello snapshot event
        await ws.send_json(
            {
                "event": "driver.status",
                "ts": engine.meta()["timestamp"],
                "payload": {
                    "mode": engine.orchestrator.runtime_mode,
                    "connected": True,
                },
            }
        )

        async def _sender() -> None:
            try:
                while not ws.closed:
                    item = await q.get()
                    await ws.send_json(item)
            except asyncio.CancelledError:
                pass
            except Exception:
                pass

        sender_task = asyncio.create_task(_sender())
        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    if msg.data == "ping":
                        await ws.send_str("pong")
                elif msg.type in (WSMsgType.ERROR, WSMsgType.CLOSE):
                    break
        finally:
            sender_task.cancel()
            engine.unsubscribe_events(loop, q)
            await ws.close()
        return ws

    # ---- Route Registration ----
    app.router.add_get("/api/v1/health", handle_health)
    app.router.add_get("/api/v1/status", handle_status)
    app.router.add_get("/api/v1/hardware", handle_hardware_get)
    app.router.add_post("/api/v1/hardware/refresh", handle_hardware_refresh)

    app.router.add_get("/api/v1/config", handle_config_get)
    app.router.add_get("/api/v1/config/diff", handle_config_diff)
    app.router.add_patch("/api/v1/config/draft", handle_config_draft_patch)
    app.router.add_post("/api/v1/config/apply", handle_config_apply)
    app.router.add_post("/api/v1/config/cancel", handle_config_cancel)
    app.router.add_post("/api/v1/config/reset", handle_config_reset)

    app.router.add_post("/api/v1/devices/assign", handle_devices_assign)
    app.router.add_post("/api/v1/devices/video-outputs", handle_devices_video_outputs)
    app.router.add_post("/api/v1/devices/indicate", handle_devices_indicate)
    app.router.add_post("/api/v1/devices/custom-icon", handle_devices_custom_icon)
    app.router.add_get("/api/v1/devices/custom-icons", handle_devices_custom_icons_list)
    app.router.add_get("/api/v1/devices/custom-icons/{filename}", handle_devices_custom_icon_file)

    app.router.add_post("/api/v1/displays/split", handle_displays_split)
    app.router.add_post("/api/v1/displays/identify", handle_displays_identify)
    app.router.add_post("/api/v1/displays/reset-video", handle_displays_reset_video)

    app.router.add_post("/api/v1/input/simulate-activity", handle_input_simulate)
    app.router.add_post("/api/v1/input/switch", handle_input_switch)

    app.router.add_post("/api/v1/service/enable", handle_service_enable)
    app.router.add_post("/api/v1/workplaces/start", handle_workplaces_start)
    app.router.add_post("/api/v1/workplaces/stop", handle_workplaces_stop)
    app.router.add_post("/api/v1/workplaces/{id}/start", handle_workplace_id_start)
    app.router.add_post("/api/v1/workplaces/{id}/stop", handle_workplace_id_stop)
    app.router.add_post("/api/v1/workplaces/{id}/relogin", handle_workplace_relogin)
    app.router.add_post("/api/v1/workplaces/{id}/lock", handle_workplace_lock)
    app.router.add_put("/api/v1/workplaces/{id}/autologon", handle_workplace_autologon)

    app.router.add_post("/api/v1/audio/set-default", handle_audio_set_default)
    app.router.add_post("/api/v1/network/ip-alias", handle_network_ip_alias)
    app.router.add_post("/api/v1/proxy/test", handle_proxy_test)

    app.router.add_get("/api/v1/profiles", handle_profiles_list)
    app.router.add_post("/api/v1/profiles", handle_profiles_save)
    app.router.add_post("/api/v1/profiles/{name}/load", handle_profiles_load)
    app.router.add_delete("/api/v1/profiles/{name}", handle_profiles_delete)

    app.router.add_post("/api/v1/backup/export", handle_backup_export)
    app.router.add_post("/api/v1/backup/import", handle_backup_import)

    app.router.add_post("/api/v1/system/restore-point", handle_restore_point)
    app.router.add_post("/api/v1/system/open-tool", handle_open_tool)
    app.router.add_post("/api/v1/system/reboot", handle_system_reboot)
    app.router.add_get("/api/v1/filesystem/browse", handle_filesystem_browse)

    app.router.add_get("/api/v1/drivers/status", handle_drivers_status)
    app.router.add_get("/api/v1/license", handle_license_get)
    app.router.add_post("/api/v1/license/activate", handle_license_activate)
    app.router.add_post("/api/v1/license/deactivate", handle_license_deactivate)
    app.router.add_post("/api/v1/license/clear", handle_license_clear)
    app.router.add_post("/api/v1/license/make-master", handle_license_make_master)
    app.router.add_get("/api/v1/license/check-updates", handle_license_check_updates)
    app.router.add_get("/api/v1/license/history.txt", handle_license_history_txt)

    app.router.add_post("/api/v1/diagnostics/report", handle_diagnostics_report)
    app.router.add_get("/api/v1/diagnostics/download/{filename}", handle_diagnostics_download)
    app.router.add_get("/api/v1/logs", handle_logs_get)
    app.router.add_get("/api/v1/events/recent", handle_events_recent)

    app.router.add_get("/ws/v1/events", handle_ws_events)
    app.router.add_get("/ws", handle_ws_events)

    # ---- Static SPA serving of ui/dist/ ----
    async def handle_spa(req: web.Request) -> web.StreamResponse:
        tail = req.match_info.get("tail", "").lstrip("/")
        if tail.startswith("api/") or tail.startswith("ws"):
            return _err("NOT_FOUND", f"Route not found: /{tail}", status=404)
        if dist_dir.exists():
            candidate = (dist_dir / tail).resolve() if tail else (dist_dir / "index.html").resolve()
            try:
                candidate.relative_to(dist_dir.resolve())
            except ValueError:
                return _err("FORBIDDEN", "Invalid asset path", status=403)
            if candidate.is_file():
                return web.FileResponse(candidate)
            index_file = dist_dir / "index.html"
            if index_file.is_file():
                return web.FileResponse(index_file)
        return web.Response(
            text=(
                "<html><head><meta charset='utf-8'><title>HydraDesk Control Engine</title></head>"
                "<body style='font-family:Segoe UI,sans-serif;padding:32px;background:#12161f;color:#f1f5f9'>"
                "<h2>HydraDesk Control Daemon is Running</h2>"
                "<p>Frontend bundle <code>ui/dist/index.html</code> not yet built. API is live at <code>/api/v1/health</code>.</p>"
                "</body></html>"
            ),
            content_type="text/html",
        )

    app.router.add_get("/", handle_spa)
    app.router.add_get("/{tail:.*}", handle_spa)

    return app

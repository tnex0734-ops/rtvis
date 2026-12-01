"""Authenticated WebSockets: live events, per-camera frame streams and browser-camera ingest.

Clients first obtain a single-use ticket from ``POST /api/auth/ws-ticket`` (Bearer auth),
then connect with ``?ticket=...``. Bearer tokens never appear in WebSocket URLs.
"""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool

from ..bootstrap import ensure_prototype_user
from ..config import get_settings
from ..database import SessionLocal
from ..deps import ROLE_RANK, TICKETS
from ..models import AdminUser, Camera
from ..services.camera_manager import CAMERAS
from ..services.evidence import BUS

router = APIRouter(tags=["websocket"])
log = logging.getLogger("rtvis.ws")


async def _authenticate(websocket: WebSocket, minimum: str = "viewer") -> AdminUser | None:
    raw_ticket = websocket.query_params.get("ticket")
    if not raw_ticket and not get_settings().require_auth:
        with SessionLocal() as db:
            return ensure_prototype_user(db)
    ticket = TICKETS.redeem(raw_ticket)
    if ticket is None or ROLE_RANK.get(ticket.role, 0) < ROLE_RANK[minimum]:
        await websocket.close(code=4401, reason="Unauthorized")
        return None
    with SessionLocal() as db:
        user = db.get(AdminUser, ticket.user_id)
        if user is None or not user.is_active:
            await websocket.close(code=4401, reason="Unauthorized")
            return None
        return user


@router.websocket("/ws/events")
async def events_ws(websocket: WebSocket) -> None:
    await websocket.accept()
    user = await _authenticate(websocket)
    if user is None:
        return
    queue = BUS.subscribe()
    await websocket.send_json({"type": "hello", "user": user.username})
    try:
        while True:
            try:
                message = await asyncio.wait_for(queue.get(), timeout=20)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "ping"})
                continue
            await websocket.send_text(json.dumps(message, default=str))
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        BUS.unsubscribe(queue)


@router.websocket("/ws/cameras/{camera_id}/stream")
async def camera_stream(websocket: WebSocket, camera_id: str) -> None:
    """Sends alternating JSON metadata (boxes, labels, IDs) and binary JPEG frames."""
    await websocket.accept()
    user = await _authenticate(websocket)
    if user is None:
        return
    last_seq = 0
    previous_worker = None
    idle = 0
    try:
        while True:
            worker = CAMERAS.get(camera_id)
            if worker is not previous_worker:
                # Each worker starts at frame 1. The viewer socket survives Stop → Start.
                previous_worker, last_seq = worker, 0
            if worker is None or not worker.is_alive():
                await websocket.send_json({"type": "status", "state": "stopped"})
                await asyncio.sleep(1.0)
                idle += 1
                if idle > 600:
                    break
                continue
            idle = 0
            frame = await run_in_threadpool(worker.wait_frame, last_seq, 1.5)
            if frame is None:
                await websocket.send_json({"type": "status", **worker.snapshot()})
                continue
            last_seq = frame.seq
            await websocket.send_text(json.dumps({"type": "frame", "seq": frame.seq, **frame.meta}))
            await websocket.send_bytes(frame.jpeg)
    except (WebSocketDisconnect, RuntimeError):
        pass


@router.websocket("/ws/cameras/{camera_id}/ingest")
async def browser_ingest(websocket: WebSocket, camera_id: str) -> None:
    """Receives JPEG frames captured by an operator's browser (getUserMedia)."""
    await websocket.accept()
    user = await _authenticate(websocket, minimum="operator")
    if user is None:
        return
    with SessionLocal() as db:
        camera = db.get(Camera, camera_id)
        if camera is None or camera.source_type != "browser":
            await websocket.close(code=4404, reason="Not a browser camera")
            return
    accepted = 0
    try:
        while True:
            data = await websocket.receive_bytes()
            worker = CAMERAS.get(camera_id)
            if worker is None or not worker.is_alive():
                await websocket.send_json({"type": "status", "state": "stopped"})
                continue
            if len(data) > 3 * 1024 * 1024:
                continue
            if worker.push_browser_frame(data):
                accepted += 1
                # "frames": frames accepted into the worker's latest-frame buffer. "analysed": frames the
                # pipeline actually ran detection/tracking/face analysis on; it skips stale frames when busy.
                if accepted % 10 == 0:
                    await websocket.send_json({"type": "ack", "frames": accepted, "analysed": worker.stats.frames_processed})
    except (WebSocketDisconnect, RuntimeError):
        pass
    log.info("Browser ingest for %s closed by %s after %d frames", camera_id, user.username, accepted)

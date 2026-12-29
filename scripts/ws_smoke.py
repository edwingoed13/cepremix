"""Live WebSocket smoke test for a locally running Cepremix backend.

Usage: python scripts/ws_smoke.py [http://127.0.0.1:8000]
The test creates only temporary rooms and uses fake track metadata, so it never
contacts YouTube or plays audio.
"""

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed


BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
WS_BASE = BASE.replace("http://", "ws://", 1).replace("https://", "wss://", 1)
DATA_DIR = os.getenv("WS_DATA_DIR")


async def receive_type(socket, kind, predicate=lambda _message: True, seconds=5):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        remaining = deadline - time.monotonic()
        message = json.loads(await asyncio.wait_for(socket.recv(), remaining))
        if message.get("type") == kind and predicate(message):
            return message
    raise AssertionError(f"No se recibio {kind} en {seconds}s")


async def create_room(client, *, private=False):
    payload = {"name": "WS quality test", "is_public": not private}
    if private:
        payload["password"] = "quality-test-only"
    response = await client.post("/api/rooms", json=payload)
    response.raise_for_status()
    return response.json()


async def delete_room(client, room):
    response = await client.request(
        "DELETE", f"/api/rooms/{room['room_id']}",
        json={"owner_token": room["owner_token"]},
    )
    assert response.status_code == 200, response.text


def ws_url(room_id, **params):
    query = urlencode(params)
    return f"{WS_BASE}/ws/{room_id}" + (f"?{query}" if query else "")


async def test_health_and_missing(client):
    # /api está disponible tanto directamente como a través del proxy de Vite.
    response = await client.get("/api/rooms")
    assert response.status_code == 200, response.text
    async with connect(ws_url("quality-no-such-room")) as socket:
        await receive_type(socket, "room_not_found")
        try:
            await socket.recv()
        except ConnectionClosed as exc:
            assert exc.code == 4404, exc.code
        else:
            raise AssertionError("La sala inexistente no cerro el WebSocket")


async def test_legacy_default(_client):
    async with connect(f"{WS_BASE}/ws") as socket:
        state = await receive_type(socket, "state")
        assert state["data"]["room_id"] == "default", state


async def test_heartbeat(_client):
    async with connect(f"{WS_BASE}/ws") as socket:
        await receive_type(socket, "state")
        await socket.send(json.dumps({"type": "heartbeat:ping"}))
        await receive_type(socket, "heartbeat:pong")
        await socket.send(json.dumps({"type": "state:get"}))
        await receive_type(socket, "state")


async def test_reconnect_snapshot(client):
    room = await create_room(client)
    try:
        rid = room["room_id"]
        async with connect(ws_url(rid)) as first:
            await receive_type(first, "state")
            await first.send(json.dumps({
                "type": "queue:add", "urlOrId": "qa000000003", "hybrid": True,
                "title": "Reconnect test", "duration": 125,
            }))
            await receive_type(first, "state", lambda m: (m["data"].get("current") or {}).get("id") == "qa000000003")
            await first.send(json.dumps({"type": "player:pause"}))
            await receive_type(first, "state", lambda m: m["data"].get("playing") is False)
        async with connect(ws_url(rid)) as second:
            state = await receive_type(second, "state")
            assert state["data"]["current"]["id"] == "qa000000003", state
            assert state["data"]["playing"] is False, state
    finally:
        await delete_room(client, room)


async def test_public_flow(client):
    room = await create_room(client)
    rid = room["room_id"]
    try:
        async with connect(ws_url(rid, user_id="listener-a")) as a:
            await receive_type(a, "state")
            async with connect(ws_url(rid, user_id="listener-b")) as b:
                await receive_type(b, "state")
                await receive_type(a, "presence", lambda m: m["data"]["count"] == 2)
                track_id = "qa000000001"
                await a.send(json.dumps({
                    "type": "queue:add", "urlOrId": track_id, "hybrid": True,
                    "title": "Quality test track", "artist": "Test", "duration": 180,
                }))
                await receive_type(a, "ok", lambda m: m["data"]["action"] == "queue:add")
                for socket in (a, b):
                    await receive_type(socket, "state", lambda m: (m["data"].get("current") or {}).get("id") == track_id)
                await a.send(json.dumps({"type": "player:pause"}))
                await receive_type(b, "state", lambda m: m["data"]["playing"] is False)
                await a.send(json.dumps({"type": "player:play"}))
                await receive_type(b, "state", lambda m: m["data"]["playing"] is True)
                await a.send(json.dumps({"type": "player:next"}))
                await receive_type(b, "state", lambda m: m["data"]["current"] is None)
            await receive_type(a, "presence", lambda m: m["data"]["count"] == 1)
    finally:
        await delete_room(client, room)


async def test_duration_sync(client):
    room = await create_room(client)
    try:
        async with connect(ws_url(room["room_id"])) as socket:
            await receive_type(socket, "state")
            await socket.send(json.dumps({
                "type": "queue:add", "urlOrId": "qa000000002", "hybrid": True,
                "title": "Duration test", "duration": 180,
            }))
            await receive_type(socket, "state", lambda m: m["data"].get("current") is not None)
            await socket.send(json.dumps({"type": "player:update_duration", "duration": 120}))
            updated = await receive_type(socket, "state")
            assert updated["data"]["duration"] == 120, updated["data"]["duration"]
            assert updated["data"]["current"]["seconds"] == 120
            # Un segundo oyente con metadata provisional no debe deshacer la corrección.
            await socket.send(json.dumps({"type": "player:update_duration", "duration": 180}))
            await socket.send(json.dumps({"type": "state:get"}))
            state = await receive_type(socket, "state")
            assert state["data"]["duration"] == 120, state["data"]["duration"]
    finally:
        await delete_room(client, room)


async def test_bad_messages_keep_connection(client):
    room = await create_room(client)
    try:
        async with connect(ws_url(room["room_id"])) as socket:
            await receive_type(socket, "state")
            for bad in (
                'not valid json', '"a string"', b'\x00\x01',
                '{"type":"player:seek","at":"bad"}',
                '{"type":"player:play","at":"bad"}',
                '{"type":"player:update_duration","duration":"bad"}',
                '{"type":"player:seek","at":NaN}',
                '{"type":"not-a-command"}',
            ):
                await socket.send(bad)
                await receive_type(socket, "error")
                await socket.send(json.dumps({"type": "state:get"}))
                await receive_type(socket, "state")
    finally:
        await delete_room(client, room)


async def test_concurrent_adds(client):
    room = await create_room(client)
    try:
        async with connect(ws_url(room["room_id"], user_id="one")) as a:
            await receive_type(a, "state")
            async with connect(ws_url(room["room_id"], user_id="two")) as b:
                await receive_type(b, "state")
                for i in range(20):
                    await (a if i % 2 == 0 else b).send(json.dumps({
                        "type": "queue:add", "urlOrId": f"qa{i:09d}",
                        "hybrid": True, "title": f"Track {i}", "duration": 180,
                    }))
                for socket in (a, b):
                    for _ in range(10):
                        await receive_type(socket, "ok", lambda m: m["data"]["action"] == "queue:add", seconds=10)
                await a.send(json.dumps({"type": "state:get"}))
                state = await receive_type(a, "state", lambda m: len(m["data"]["queue"]) == 19, seconds=10)
                assert state["data"]["current"] is not None
                assert len({track["id"] for track in state["data"]["queue"]}) == 19
    finally:
        await delete_room(client, room)


async def test_large_message(client):
    room = await create_room(client)
    try:
        async with connect(ws_url(room["room_id"])) as socket:
            await receive_type(socket, "state")
            await socket.send(json.dumps({"type": "state:get", "extra": "x" * 70000}))
            try:
                await socket.recv()
            except ConnectionClosed as exc:
                assert exc.code == 1009, exc.code
            else:
                raise AssertionError("El mensaje grande no cerro el socket")
        async with connect(ws_url(room["room_id"])) as socket:
            await receive_type(socket, "state")
    finally:
        await delete_room(client, room)


async def test_connect_delete_race(client):
    for _ in range(8):
        room = await create_room(client)
        rid = room["room_id"]

        async def connect_during_delete():
            async with connect(ws_url(rid)) as socket:
                try:
                    await asyncio.wait_for(socket.recv(), 3)
                except ConnectionClosed:
                    pass

        await asyncio.gather(connect_during_delete(), delete_room(client, room))
        response = await client.get(f"/api/rooms/{rid}")
        assert response.status_code == 404, f"La sala {rid} reaparecio tras eliminarse"


async def test_private_access_and_delete(client):
    room = await create_room(client, private=True)
    rid = room["room_id"]
    try:
        for params in ({}, {"session_token": "wrong"}):
            async with connect(ws_url(rid, **params)) as socket:
                await receive_type(socket, "access_denied")
                try:
                    await socket.recv()
                except ConnectionClosed as exc:
                    assert exc.code == 4403, exc.code
                else:
                    raise AssertionError("Sala privada no cerro el socket rechazado")
        response = await client.post(f"/api/rooms/{rid}/join", json={"password": "quality-test-only"})
        response.raise_for_status()
        token = response.json()["session_token"]
        async with connect(ws_url(rid, session_token=token)) as socket:
            await receive_type(socket, "state")
            if DATA_DIR:
                # Solo en un servidor de prueba aislado: simular una sesión vencida.
                path = Path(DATA_DIR) / "sessions.json"
                sessions = json.loads(path.read_text(encoding="utf-8"))
                sessions[token]["created_at"] = time.time() - 90000
                replacement = path.with_suffix(".wsqa.tmp")
                replacement.write_text(json.dumps(sessions), encoding="utf-8")
                os.replace(replacement, path)
                async with connect(ws_url(rid, session_token=token)) as expired:
                    await receive_type(expired, "access_denied")
                    try:
                        await expired.recv()
                    except ConnectionClosed as exc:
                        assert exc.code == 4403, exc.code
                    else:
                        raise AssertionError("La sesion vencida mantuvo el socket abierto")
            await delete_room(client, room)
            await receive_type(socket, "room_deleted")
            try:
                await socket.recv()
            except ConnectionClosed as exc:
                assert exc.code == 4404, exc.code
            else:
                raise AssertionError("La sala eliminada mantuvo el socket abierto")
    finally:
        if (await client.get(f"/api/rooms/{rid}")).status_code != 404:
            await delete_room(client, room)


async def main():
    cases = [
        ("HTTP + sala inexistente", test_health_and_missing),
        ("WebSocket legacy /ws", test_legacy_default),
        ("heartbeat y consulta posterior", test_heartbeat),
        ("reconexion recupera estado", test_reconnect_snapshot),
        ("difusion, controles y presencia", test_public_flow),
        ("sincronizacion de duracion", test_duration_sync),
        ("mensajes invalidos", test_bad_messages_keep_connection),
        ("20 altas simultaneas", test_concurrent_adds),
        ("limite de tamano por mensaje", test_large_message),
        ("conexion durante eliminacion", test_connect_delete_race),
        ("acceso privado y cierre", test_private_access_and_delete),
    ]
    failures = 0
    async with httpx.AsyncClient(base_url=BASE, timeout=10) as client:
        for name, check in cases:
            try:
                await check(client)
                print(f"PASS {name}")
            except Exception as exc:
                failures += 1
                print(f"FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"Resultado: {len(cases) - failures}/{len(cases)} pruebas superadas")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

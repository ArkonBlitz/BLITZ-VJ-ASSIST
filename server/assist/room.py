"""A temporary WebSocket inlet. Never mount it on the admin app."""
from __future__ import annotations

import asyncio
import base64
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import time
from contextlib import asynccontextmanager

import websockets
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PATH = "/assist/v1"
SLUG = r"[a-z0-9][a-z0-9-]{0,61}[a-z0-9]"
LIMIT = 24576
OPTIONS = dict(max_size=LIMIT, max_queue=8, compression=None,
               ping_interval=5, ping_timeout=6, close_timeout=1)


def invite(slug, secret):
    token = base64.urlsafe_b64encode(secret).decode().rstrip("=")
    return f"BP1.{slug}.{token}"


def parse(code):
    match = re.fullmatch(rf"BP1\.({SLUG})\.([A-Za-z0-9_-]{{22}})", code.strip())
    if not match:
        raise ValueError("招待コード全体を貼り付けてください。")
    slug, token = match.groups()
    secret = base64.urlsafe_b64decode(token + "==")
    if invite(slug, secret) != code.strip():
        raise ValueError("招待コードが不正です。")
    return f"wss://{slug}.trycloudflare.com{PATH}", secret


def mac(secret, purpose, nonces):
    return hmac.digest(secret, b"BLITZ-PULSE-1/" + purpose + nonces, "sha256")


async def receive_bytes(ws, size):
    data = await asyncio.wait_for(ws.recv(), 6)
    if not isinstance(data, bytes) or len(data) != size:
        raise ValueError("handshake")
    return data


async def authenticate(ws, secret):
    server = await receive_bytes(ws, 32)
    client = secrets.token_bytes(32)
    both = server + client
    await ws.send(client + mac(secret, b"dj", both))
    if not hmac.compare_digest(await receive_bytes(ws, 32), mac(secret, b"vj", both)):
        raise ValueError("招待コードを確認してください。")
    cipher = AESGCM(mac(secret, b"events", both))
    sequence = 0
    lock = asyncio.Lock()

    async def send(event):
        nonlocal sequence
        raw = json.dumps(event, ensure_ascii=False, allow_nan=False).encode()
        async with lock:
            sequence += 1
            await ws.send(cipher.encrypt(sequence.to_bytes(12, "big"), raw, b"BP1"))
    return send


def clean_event(event):
    """Only pass the public cue fields to the console, even for a paired DJ."""
    from server.assist.dj import EVENTS, label

    if not isinstance(event, dict):
        raise ValueError
    kind = event.get("type")
    if kind == "faders":
        if event.get("status") not in ("connected", "offline", "busy"):
            raise ValueError
        values = {k: event.get(k) for k in ("left", "right", "cross")}
        if any(v is not None and (type(v) is not int or not 0 <= v <= 127) for v in values.values()):
            raise ValueError
        if "assign" in event:
            pair = event["assign"]
            if (not isinstance(pair, list) or len(pair) != 2
                    or any(v not in (None, "A", "B", "THRU") for v in pair)):
                raise ValueError
            values["assign"] = pair.copy()
        return dict(type=kind, status=event["status"], **values)
    if kind not in EVENTS and kind != "prepare":
        raise ValueError

    def deck(value):
        if value is not None and (type(value) is not int or not 1 <= value <= 4):
            raise ValueError
        return value

    result = dict(type=kind)
    if "prepared_track" in event:
        result["prepared_track"] = label(event["prepared_track"])
    if kind == "bridge_snapshot":
        result["connected"] = event.get("connected") is not False
        result["tempo_master_deck"] = deck(event.get("tempo_master_deck"))
        if not isinstance(event.get("decks"), dict):
            raise ValueError
        result["decks"] = {k: label(v) for k,v in event["decks"].items() if k in ("1","2","3","4")}
        playing = event.get("playing", {})
        if not isinstance(playing, dict) or any(
                k not in result["decks"] or type(v) not in (float,int) or not 0 <= v < 86400
                for k,v in playing.items()):
            raise ValueError
        result["playing"] = playing
    elif kind == "decks_swapped":
        a,b = event["decks"]
        if a is None or b is None or a == b:
            raise ValueError
        result["decks"] = [deck(a), deck(b)]
        if "tempo_master_deck" in event:
            result["tempo_master_deck"] = deck(event["tempo_master_deck"])
    else:
        pos = event.get("position")
        if pos is not None and (type(pos) not in (float,int) or not math.isfinite(pos)):
            raise ValueError
        result.update(deck=deck(event.get("deck")), track=label(event.get("track")), position=pos)
    return result


class Room:
    def __init__(self, receive, disconnected):
        self.secret = secrets.token_bytes(16)
        self.receive = receive
        self.disconnected = disconnected
        self.active = None
        self.code = ""
        self.idle_since = time.monotonic()
        self.closed = False
        self.seats = [self]

    async def handle(self, ws):
        if self.closed or ws.path != PATH or all(s.active for s in self.seats):
            await ws.close(1008)
            return
        seat = None
        try:
            nonce = secrets.token_bytes(32)
            await ws.send(nonce)
            reply = await receive_bytes(ws, 64)
            both = nonce + reply[:32]
            matches = [s for s in self.seats if hmac.compare_digest(reply[32:], mac(s.secret, b"dj", both))]
            if self.closed or len(matches) != 1 or matches[0].active or matches[0].closed:
                await ws.close(1008)
                return
            seat = matches[0]
            seat.active = ws
            await ws.send(mac(seat.secret, b"vj", both))
            cipher = AESGCM(mac(seat.secret, b"events", both))
            sequence = 0
            started = time.monotonic()
            budget = 0
            while not self.closed:
                data = await asyncio.wait_for(ws.recv(), 12)
                if self.closed:
                    break
                now = time.monotonic()
                if now - started > 1:
                    started, budget = now, 0
                budget += 1
                if budget > 160 or not isinstance(data, bytes):
                    raise ValueError
                sequence += 1
                raw = cipher.decrypt(sequence.to_bytes(12, "big"), data, b"BP1")
                packet = json.loads(raw)
                if packet != {"type": "keepalive"}:
                    seat.receive(clean_event(packet))
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError,
                InvalidTag, asyncio.TimeoutError, websockets.ConnectionClosed):
            await ws.close(1008)
        finally:
            if seat is not None and seat.active is ws:
                seat.active = None
                self.idle_since = time.monotonic()
                if not self.closed:
                    seat.disconnected()

    def revoke(self):
        self.closed = True
        self.code = ""
        for seat in self.seats:
            seat.closed = True
            seat.code = ""

    def issue(self, slug):
        for seat in self.seats:
            seat.code = invite(slug, seat.secret)
        self.code = self.seats[0].code

    @asynccontextmanager
    async def listen(self):
        async with websockets.serve(self.handle, "127.0.0.1", 0, origins=[None], **OPTIONS) as server:
            try:
                yield server.sockets[0].getsockname()[1]
            finally:
                self.revoke()

    async def run(self, ready):
        async with self.listen() as port:
            async with tunnel(port) as (slug, proc):
                self.issue(slug)
                self.idle_since = time.monotonic()
                ready()
                while proc.returncode is None:
                    if not any(s.active for s in self.seats) and time.monotonic()-self.idle_since >= 900:
                        return
                    await asyncio.sleep(1)
                raise RuntimeError("トンネルが終了しました。招待を作り直してください。")


def executable():
    path = Path(os.environ.get("LOCALAPPDATA", "")) / "BLITZ PULSE/bin/cloudflared.exe"
    if os.name == "nt" and path.is_absolute() and path.is_file():
        return str(path)
    if sys.platform == "darwin":
        for prefix in ("/opt/homebrew/bin", "/usr/local/bin"):
            found = shutil.which("cloudflared", path=prefix)
            if found:
                return found
    return shutil.which("cloudflared")


@asynccontextmanager
async def tunnel(port):
    binary = executable()
    if not binary:
        raise RuntimeError("VJ側に cloudflared が必要です。")
    # Only this freshly allocated loopback socket is ever routed to Cloudflare.
    process = await asyncio.create_subprocess_exec(
        binary, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    connected = asyncio.get_running_loop().create_future()

    async def read_log():
        slug = None
        registered = False
        async for line in process.stdout:
            text = line.decode(errors="replace")
            match = re.search(rf"https://({SLUG})\.trycloudflare\.com\b", text)
            if match:
                slug = match[1]
            if "Registered tunnel connection" in text:
                registered = True
            if slug and registered and not connected.done():
                connected.set_result(slug)
        if not connected.done():
            connected.set_result(None)

    reader = asyncio.create_task(read_log())
    try:
        slug = await asyncio.wait_for(connected, 45)
        if not slug:
            raise RuntimeError("Cloudflareに接続できませんでした。")
        yield slug, process
    finally:
        if process.returncode is None:
            process.kill()
        await process.wait()
        await reader

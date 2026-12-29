"""Send selected Bridge and MIDI fields to a paired VJ."""
import asyncio
import getpass
import hashlib
import hmac
import ipaddress
import json
import secrets
import sys

import websockets

from server.assist.midi import MidiInput
from server.matching.normalize import opaque_metadata

PORT = 8771
LOCAL = "ws://127.0.0.1:8766/events"
NETWORKS = [ipaddress.ip_network(net) for net in
            ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "127.0.0.0/8")]
EVENTS = {"bridge_snapshot", "deck_track_loaded", "deck_track_cleared", "deck_play_started",
          "deck_play_stopped", "tempo_master_changed", "rekordbox_disconnected", "decks_swapped"}


def address(value):
    ip = ipaddress.IPv4Address(value)
    if not any(ip in net for net in NETWORKS):
        raise ValueError("private VPN address required")
    return str(ip)


def label(track):
    if isinstance(track, dict) and isinstance(track.get("title"), str):
        if opaque_metadata(track.get("artist"),track["title"]):
            return None
        return {"artist": str(track.get("artist") or "")[:300].strip(),
                "title": track["title"][:300].strip()}
    return None


def compact(event):
    """No source paths, library IDs, history, diagnostic data or audio."""
    kind = event.get("type")
    if kind == "apple_track_detected":
        hint = label(event.get("track"))
        if hint and hint["title"]:
            return {"type":"prepare", "prepared_track":hint}
    if kind not in EVENTS and "prepared_track" not in event:
        return None
    result = {"type": kind if kind in EVENTS else "prepare"}
    if "prepared_track" in event:
        result["prepared_track"] = label(event["prepared_track"])
    if kind == "bridge_snapshot":
        result["connected"] = bool(event.get("rekordbox_connected", True))
        result["tempo_master_deck"] = event.get("tempo_master_deck")
        result["decks"] = {str(i): label(d.get("track")) for i, d in event.get("decks", {}).items()
                           if str(i) in ("1","2","3","4") and isinstance(d, dict)}
        result["playing"] = {str(i): d["position"] for i,d in event.get("decks", {}).items()
                             if str(i) in result["decks"] and isinstance(d, dict)
                             and d.get("playing") is True and type(d.get("position")) in (int,float)
                             and 0 <= d["position"] < 86400}
    elif kind == "decks_swapped":
        result["decks"] = event.get("decks", [1, 2])
        if "tempo_master_deck" in event:
            result["tempo_master_deck"] = event["tempo_master_deck"]
    elif kind in EVENTS:
        result.update(deck=event.get("deck"), track=label(event.get("track")),
                      position=event.get("position"))
    return result


class CuePackets:
    """Keep an unplaced stream hint across transport ticks, never infer a deck."""
    def __init__(self):
        self.hint = None
        self.previous = None

    def convert(self, event):
        packet = compact(event)
        if not packet:
            return None
        kind = event.get("type")
        if kind == "apple_track_detected":
            self.hint = packet.get("prepared_track")
        elif kind in ("bridge_snapshot","rekordbox_disconnected","deck_track_loaded","deck_track_cleared") or event.get("prepared_track"):
            self.hint = None
        elif self.hint and "prepared_track" in packet:
            packet["prepared_track"] = self.hint
        if packet["type"] == "prepare" and packet == self.previous:
            return None
        self.previous = packet
        return packet


def proof(key, challenge):
    return hmac.new(key.encode(), challenge, hashlib.sha256).digest()


async def faders(send, transport=None):
    if sys.platform == "darwin":
        from server.assist.mac_midi import MacMidiInput
        reader = MacMidiInput()
    else:
        reader = MidiInput()
    previous = None
    try:
        while True:
            data = reader.packet()
            if transport is not None and data.get("status") == "connected":
                transport.wait_for_play = reader.play_supported
                while reader.play_presses:
                    at, side, _ = reader.play_presses.popleft()
                    transport.press(side, at)
            if data != previous:
                await send(data)
                previous = data
            await asyncio.sleep(1/30)
    finally:
        reader.close()


async def stop_faders(task):
    if task:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def forward(peer, send, *, bridge_events=None, transport=None):
    """Reconnect to Bridge on each pairing to obtain a fresh snapshot."""
    async def session():
        async with websockets.connect(LOCAL, open_timeout=3, close_timeout=1,
                                      ping_interval=5, ping_timeout=5) as source:
            print("Bridge接続中。曲情報とフェーダー値を送信しています。終了は Ctrl+C", flush=True)
            packets = CuePackets()
            async for raw in source:
                packet = packets.convert(json.loads(raw))
                if packet:
                    await send(packet)

    async def events():
        waiting = False
        while True:
            try:
                await session()
                waiting = False
            except (OSError, asyncio.TimeoutError, websockets.WebSocketException):
                pass
            if not waiting:
                print("MIDI送信中。曲情報を送るにはBLITZ PULSEのBridgeを起動してください。", flush=True)
                await send({"type":"rekordbox_disconnected"})
                waiting = True
            await asyncio.sleep(3)

    async def keepalive():
        while True:
            await asyncio.sleep(4)
            await send({"type":"keepalive"})

    stream = bridge_events(send) if bridge_events else events()
    controls = faders(send, transport) if transport is not None else faders(send)
    jobs = [asyncio.create_task(job) for job in
            (stream, controls, keepalive(), peer.wait_closed())]
    try:
        done, _ = await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
        for job in done:
            job.result()
    finally:
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)


async def join(code, *, sender=forward, notify=print):
    from server.assist.room import OPTIONS, authenticate, parse

    url, secret = parse(code)
    tls = {}
    if sys.platform == "darwin" and getattr(sys, "frozen", False):
        import certifi
        import ssl
        tls["ssl"] = ssl.create_default_context(cafile=certifi.where())
    failures = 0
    while failures < 10:
        try:
            async with websockets.connect(url, open_timeout=8, **OPTIONS, **tls) as peer:
                send = await authenticate(peer, secret)
                failures = 0
                try:
                    await sender(peer, send)
                except (OSError, asyncio.TimeoutError, websockets.WebSocketException):
                    notify("通信が切れました。接続を確認してください。")
        except websockets.ConnectionClosed as exc:
            if exc.code == 1008:
                raise ValueError("コードが無効か、他のDJが接続中です。") from None
        except (OSError, asyncio.TimeoutError, websockets.WebSocketException):
            pass
        failures += 1
        notify("接続を再試行しています…")
        await asyncio.sleep(3)
    raise ValueError("接続できません。VJに最新の招待コードを確認してください。")


async def stream(host, key, callback):
    async def local(data):
        callback(data)

    url = f"ws://{address(host)}:{PORT}/" if host else LOCAL
    async with websockets.connect(url, open_timeout=3, ping_interval=3,
                                  ping_timeout=4, close_timeout=1) as socket:
        if host:
            challenge = await asyncio.wait_for(socket.recv(), 3)
            if not isinstance(challenge, bytes) or len(challenge) != 32:
                raise ValueError("challenge")
            await socket.send(proof(key, challenge))
        monitor = None if host else asyncio.create_task(faders(local))
        try:
            async for raw in socket:
                event = json.loads(raw)
                packet = event if host else compact(event)
                if packet:
                    callback(packet)
        finally:
            await stop_faders(monitor)


async def serve(host, key):
    async def relay(peer):
        async def send(data):
            await peer.send(json.dumps(data, ensure_ascii=False))

        monitor = None
        challenge = secrets.token_bytes(32)
        await peer.send(challenge)
        try:
            reply = await asyncio.wait_for(peer.recv(), 4)
            if not isinstance(reply, bytes) or not hmac.compare_digest(reply, proof(key, challenge)):
                await peer.close(1008)
                return
            async with websockets.connect(LOCAL, open_timeout=3, close_timeout=1) as source:
                monitor = asyncio.create_task(faders(send))
                previous = None
                async for raw in source:
                    packet = compact(json.loads(raw))
                    if packet and (packet["type"] != "prepare" or packet != previous):
                        await send(packet)
                        previous = packet
                    if peer.closed:
                        break
        except (OSError, asyncio.TimeoutError, websockets.WebSocketException):
            return
        finally:
            await stop_faders(monitor)

    async with websockets.serve(relay, address(host), PORT, origins=[None], max_size=128):
        print(f"DJ sender  {host}:{PORT}   接続コード {key}", flush=True)
        await asyncio.Future()


def main():
    if "--self-test" in sys.argv:
        from server.assist.room import AESGCM, invite, parse
        secret = secrets.token_bytes(16)
        assert parse(invite("self-test",secret))[1] == secret
        assert AESGCM(secret) and websockets.connect and MidiInput
        print("DJ sender OK")
        return
    print("BLITZ PULSE  /  DJ送信")
    print("rekordboxとBridgeを起動してください。VJに試聴を含む曲名・アーティスト、再生情報、フェーダー値を共有します。")
    try:
        code = getpass.getpass("VJからの招待コードを貼り付けてEnter（非表示、従来方式は vpn） > ").strip()
        if code.lower() == "vpn":
            asyncio.run(serve(input("このDJ用PCのVPN IPv4アドレス > ").strip(), secrets.token_hex(16)))
        else:
            asyncio.run(join(code))
    except (KeyboardInterrupt, EOFError):
        pass
    except (OSError, ValueError) as exc:
        print(str(exc))
        raise SystemExit(1)


if __name__ == "__main__":
    main()

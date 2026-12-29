"""Local VJ console with manual takes and opt-in, per-track automation."""
from __future__ import annotations

import asyncio
import http.client
import json
import sqlite3
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from server.assist.language import Language, MESSAGES
from pydantic import BaseModel
from rapidfuzz import fuzz
from starlette.middleware.trustedhost import TrustedHostMiddleware

from server.assist.audio import FPS, Listener, inputs
from server.assist.collection import collection_rows, local_tracks
from server.assist.cues import Cues
from server.assist.dj import LOCAL, address
from server.assist.fx import AssistFX
from server.assist.midi import cross_gain
from server.assist.syncroom import Routing, Syncroom, prepare as prepare_syncroom
from server.assist.library import FORMATS, Library, mapping_key
from server.assist.pulse_mappings import PulseMappings
from server.paths import read_pointer
from server.config import RESOURCE_ROOT, load_config
from server.matching import niconico
from server.matching.blacklist import Blacklist
from server.matching.mapping_store import MappingStore
from server.matching.normalize import normalize
from server.matching.youtube_api import YoutubeApiClient
from server.matching.youtube_search import SearchUnavailable, manual_search, search_candidates
from server.open_pages import _wait_for, open_url
from server.realtime.fx_clock import run_fx_clock
from server.web.live_fx import router as fx_router

STATIC = RESOURCE_ROOT / "server/web/static"
PORT = 8770
VISUALS = {"tunnel", "laser", "spectrum", "kaleido", "particles", "shader"}


class Take(BaseModel):
    video: str = ""
    remote_id: str = ""
    remote_title: str = ""
    visual: str = "tunnel"
    remember: bool = False
    revision: int
    generation: int
    program: int


class Slot(Take):
    dj: int | None = None
    deck: Literal[1, 2]
    artist: str
    title: str


class SavedRequest(Take):
    dj: int | None = None
    action: Literal["list","save","remove"] = "list"
    from_deck: bool = False
    deck: int | None = None
    artist: str
    title: str
    remove_id: int | None = None


class Placement(BaseModel):
    deck: Literal[1, 2]
    artist: str
    title: str


def place_local(item):
    connection = http.client.HTTPConnection("127.0.0.1", 8766, timeout=3)
    try:
        body = json.dumps(dict(artist=item.artist, title=item.title))
        connection.request("POST", f"/api/decks/place_named/{item.deck}", body,
                           {"Content-Type":"application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise HTTPException(409, "Bridgeで確定できませんでした。曲とデッキを確認してください。")
        response.read()
    except (OSError, http.client.HTTPException):
        raise HTTPException(503, "このPCのBridgeに接続できません。")
    finally:
        connection.close()


class Transition(BaseModel):
    style: Literal["mix", "fade", "cut"] = "mix"
    ms: Literal[250, 500, 1000, 1500, 2000, 3000] = 1000
    fader: Literal["off", "play", "vertical", "cross", "both"] = "off"


def levels(mode, faders):
    if faders.get("status") != "connected":
        return None
    left, right, cross = (faders.get(k) for k in ("left", "right", "cross"))
    if mode == "cross":
        left = right = 127
    if left is None or right is None:
        return None
    if mode != "vertical":
        if cross is None and faders.get("assign") != ["THRU", "THRU"]:
            return None
        left *= cross_gain(faders, 1)
        right *= cross_gain(faders, 2)
    return [left/127, right/127]


class Lookup(BaseModel):
    provider: str
    query: str
    revision: int


class Link(BaseModel):
    enabled: bool
    invite: bool = False
    loopback: bool = False
    use_collection: bool = False
    host: str = ""
    key: str = ""


class Console:
    def __init__(self, config):
        self.config = config
        self.library = Library(config.resolve_path("data/assist-v1.sqlite3"))
        self.audio = Listener(self.library)
        self.audio.video_library = Library(config.resolve_path("data/assist-video-v1.sqlite3"))
        self.mapping = MappingStore(config)
        self.youtube = YoutubeApiClient(config)
        self.blacklist = Blacklist(config)
        self.searching = False
        self.job = None
        self.cancel = threading.Event()
        self.progress = {"running": False}
        self.count = self.library.count()
        self.settings = self.library.settings()
        self.pulse = PulseMappings(self.settings.get("pulse_root"))
        self.mapping_revision = 0
        self.program = dict(video="", visual="tunnel", number=0)
        self.transition = Transition()
        self.fader_mode = "off"
        self.frozen_mix = None
        self.standby = None
        self.generation = 0
        self.held = False
        self.auto = False
        self.silence_enabled = True
        self.idle = False
        self.audio.on_sound = self.sound
        self.allow_clips = False
        self.syncroom = Syncroom()
        self.cues = Cues(self)
        self.windows_decks = None
        self.fx = AssistFX(self)
        self.audio.on_match = self.follow
        self.external_busy = False
        self.load_videos(Path(self.settings.get("videos", config.resolve_path(config.local_video.directory))).resolve())

    def load_videos(self, folder):
        extensions = set(self.config.local_video.extensions)
        paths = {p.relative_to(folder).as_posix(): p for p in folder.rglob("*")
                 if p.is_file() and p.suffix.lower() in extensions and p.resolve().is_relative_to(folder)}
        self.folder = folder
        self.cues.assigned.clear()
        for guest in self.cues.guests.values():
            guest.assigned.clear()
        if self.standby and self.standby["video"]:
            self.standby = None
        self.videos = {k: normalize(p.stem) for k, p in sorted(paths.items())}
        self.refresh_clips()

    def refresh_clips(self):
        self.allow_clips = False
        self.clips = {}
        for tid, (path, stamp) in self.audio.video_library.indexed_files().items():
            if path.is_relative_to(self.folder):
                name = path.relative_to(self.folder).as_posix()
                if self.valid_file(name, stamp):
                    self.clips[tid] = (name, stamp)
        self.audio.video_ids = frozenset(self.clips)
        self.cues.invalidate()
        self.audio.reset()
        self.generation += 1

    def valid_file(self, name, stamp):
        try:
            path = self.video(name)
            return path == self.folder / name and self.library.stamp(path) == stamp
        except (HTTPException, ValueError, RuntimeError, OSError):
            return False

    def matched_clip(self):
        entry = self.clips.get(self.audio.clip["id"]) if self.audio.clip else None
        return entry[0] if entry and self.valid_file(*entry) else ""

    def video(self, name):
        path = (self.folder / name).resolve()
        if name not in self.videos or not path.is_relative_to(self.folder) or not path.is_file():
            raise HTTPException(404, "映像が見つかりません。フォルダを更新してください。")
        return path

    def candidates(self, query):
        hit = self.audio.track
        if not query and not hit:
            return []
        saved, mapped = None, None
        clip = "" if query else self.matched_clip()
        if not query:
            query = hit["title"]
            saved = self.library.choice(hit["id"])
            if self.folder == self.config.resolve_path(self.config.local_video.directory).resolve():
                entry = self.mapping.get(hit["artist"], hit["title"]) or {}
                if entry.get("type") == "local":
                    mapped = Path(entry.get("path", "")).as_posix()
        needle = normalize(query)
        results = []
        for name, stem in self.videos.items():
            tag = ""
            if name == clip:
                score, tag = 103, "動画の音声が一致"
            elif str(self.folder / name) == saved:
                score, tag = 102, "前回の選択"
            elif name == mapped:
                score, tag = 101, "登録済み"
            elif needle:
                score = fuzz.WRatio(needle, stem)
                if needle in stem:
                    score = max(score, 96)
                if score < 60:
                    continue
            else:
                continue
            results.append((score, name, tag))
        results.sort(key=lambda x: -x[0])
        return [dict(video=name, tag=tag) for _, name, tag in results[:9]]

    async def lookup(self, request):
        """A user-initiated catalog lookup never writes mappings or changes program."""
        from server.web.routes_admin import _extract_video_id

        query = request.query.strip()
        if not query or len(query) > 300:
            raise HTTPException(400, "検索語または動画URLを300文字以内で入力してください。")
        if self.searching or request.revision != self.audio.revision:
            raise HTTPException(409, "検索中または曲が変わりました。")
        if request.provider == "url":
            vid = _extract_video_id(query)
            if not vid or self.blacklist.is_blocked(vid) or self.youtube.output_rejected(vid):
                raise HTTPException(400, "利用できるYouTube・ニコニコのURLまたは動画IDを指定してください。")
            return [dict(id=vid, title=vid, channel="")]
        if "://" in query:
            raise HTTPException(400, "URLは「URLを確認」で開いてください。")
        self.searching = True
        try:
            if request.provider == "youtube":
                if not self.config.youtube.enabled:
                    raise HTTPException(400, "YouTube連携が無効です。")
                items = await asyncio.to_thread(manual_search, self.config, query, self.blacklist, limit=15)
            elif request.provider == "youtube_api":
                if not self.config.youtube.enabled or not self.youtube.available:
                    raise HTTPException(400, "YouTube検索にはAPIキーが必要です。URL指定も使えます。")
                items = await asyncio.to_thread(search_candidates, self.config, "", query,
                                                self.blacklist, self.youtube, query=query)
            elif request.provider == "niconico":
                items = await asyncio.to_thread(niconico.search, "", query, self.blacklist,
                                                self.youtube, query)
            else:
                raise HTTPException(400, "不明な検索先です。")
        except SearchUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        finally:
            self.searching = False
        if request.revision != self.audio.revision:
            raise HTTPException(409, "曲が変わったため、検索結果を破棄しました。")
        return [dict(id=c.video_id, title=c.title, channel=c.channel, checked=c.embeddable is True)
                for c in items if c.embeddable is not False and not c.live
                and _extract_video_id(c.video_id) == c.video_id
                and not self.youtube.output_rejected(c.video_id)][:10]

    def approved_video(self, tid=None):
        if tid is None:
            if not self.audio.track:
                return ""
            tid = self.audio.track["id"]
        try:
            saved = self.library.approved(tid)
            if saved:
                path, stamp = saved
                name = Path(path).relative_to(self.folder).as_posix()
                if self.valid_file(name, stamp):
                    return name
        except (HTTPException, ValueError, RuntimeError, OSError, sqlite3.Error):
            pass
        return ""

    def sound(self, audible):
        if audible:
            self.idle = False
            self.cues.trigger()
        elif self.silence_enabled and not self.held:
            self.idle = True
            self.cues.play_mix = None
            self.cues.live = None
            if self.program["video"] or self.program.get("remote"):
                self.publish("",self.program["visual"])

    def follow(self):
        if self.idle:
            return
        if self.auto and not self.held:
            if self.cues.leading():
                return
            video = self.approved_video()
            if not video and self.allow_clips:
                video = self.matched_clip()
            sync = bool(video and video == self.matched_clip())
            if self.program.get("remote") or video != self.program["video"] or (sync and "start" not in self.program):
                self.publish(video, self.program["visual"])

    def publish(self, video, visual):
        self.program = dict(video=video, visual=visual, number=self.program["number"]+1)
        if video and video == self.matched_clip():
            clip = self.audio.clip
            self.program["start"] = clip["captured"] - clip["position"]

    def output(self):
        if "start" not in self.program:
            return self.program
        return dict(self.program, seek=max(0, time.monotonic()-self.program["start"]))

    def mix(self):
        if self.held:
            return self.frozen_mix
        gate = (self.windows_decks and self.windows_decks.wait_for_play
                and self.cues.mode == "test" and self.fader_mode == "vertical")
        if self.fader_mode == "off" or (self.idle and not gate):
            return None
        if self.fader_mode == "play":
            return self.cues.play_mix
        sources = self.cues.mix_sources()
        if self.windows_decks and self.cues.mode == "test":
            sources = {k:v for k,v in sources.items() if self.windows_decks.valid(int(k))}
        if gate:
            # Players on an older OBS page only see released sources.
            cued = {k:v for k,v in sources.items() if int(k) not in self.windows_decks.started}
            live = {k:v for k,v in sources.items() if k not in cued}
            return dict(sources=live, cued=cued,
                        levels=None if self.idle else levels(self.fader_mode, self.cues.faders))
        return dict(sources=sources, levels=levels(self.fader_mode, self.cues.faders))

    def set_transition(self, options):
        if self.held or (options.fader != "off" and not self.cues.task):
            raise HTTPException(409, "HOLD またはDJの接続状態を確認してください。")
        if options.fader != self.fader_mode:
            self.idle = False
            self.cues.manual_play = None
            self.cues.play_mix = None
            self.cues.note = ""
        self.transition = options
        self.fader_mode = options.fader
        if options.fader == "play":
            self.auto = False
            self.cues.live = None
            self.cues.trigger()

    def check(self, command):
        if self.held:
            raise HTTPException(409, "HOLD を解除してください。")
        if (command.revision, command.generation, command.program) != (
                self.audio.revision, self.generation, self.program["number"]):
            raise HTTPException(409, "曲または出力が変わりました。候補を再確認してください。")
        if command.visual not in VISUALS:
            raise HTTPException(400, "生成映像を選んでください。")

    def approve(self, command):
        self.check(command)
        if command.remote_id:
            raise HTTPException(400, "外部プレーヤーは手動出力です。")
        if not self.audio.track:
            raise HTTPException(409, "曲が確定していません。")
        track = self.audio.track["id"]
        if command.video:
            self.library.remember(track, str(self.video(command.video)), approve=True)
        else:
            self.library.revoke(track)
            self.allow_clips = False
        self.cues.update()
        self.follow()

    def source(self, command):
        self.check(command)
        source = dict(video=command.video)
        if command.remote_id:
            from server.web.routes_admin import _extract_video_id
            vid = command.remote_id
            if (command.video or command.remember or _extract_video_id(vid) != vid
                    or self.blacklist.is_blocked(vid)
                    or self.youtube.output_rejected(vid)
                    or (not vid.startswith("nico:") and not self.config.youtube.enabled)):
                raise HTTPException(400, "この外部動画は出力できません。")
            source["remote"] = dict(id=vid, title=command.remote_title.strip()[:300] or vid)
        if command.video:
            self.video(command.video)
        return source

    def target_dj(self, number):
        if number is None and not self.cues.guests:
            return self.cues
        if number not in self.cues.guests or not self.cues.room.seats[number-1].active:
            raise HTTPException(409, "DJ接続が変わりました。曲を選び直してください。")
        return self.cues.guest(number)

    def saved(self, command):
        if command.from_deck:
            target = self.target_dj(command.dj)
            current = target.loaded.get(command.deck) if command.deck else target.waiting
        else:
            track = self.audio.track or {}
            current = (track.get("artist") or "",track.get("title") or "")
        pair = (command.artist,command.title)
        if current != pair or not command.title.strip():
            raise HTTPException(409,"曲が変わりました。保存先を選び直してください。")
        source = remove = None
        if command.action == "save":
            source = self.source(command)
            if command.video:
                source["path"] = str(self.video(command.video))
            elif not command.remote_id:
                raise HTTPException(400,"動画を選択してください。")
        elif command.action == "remove":
            remove = command.remove_id
        results = self.saved_items(pair,source,remove)
        if command.action != "list":
            self.cues.db_choices.clear()
            self.mapping_revision += 1
            if source and command.from_deck and target is self.cues and command.deck in self.cues.playing:
                self.cues.trigger()
        return results

    def saved_items(self, pair, source=None, remove=None, *, prefer_exact=False):
        results = []
        rows = self.library.saved_videos(pair,source,remove)
        for key, vid, caption, path, artist, title in self.pulse.merge(pair, rows, prefer_exact=prefer_exact):
            if vid:
                enabled = vid.startswith("nico:") or self.config.youtube.enabled
                results.append(dict(key=key,remote=dict(id=vid,title=caption),
                                    disabled=not enabled or self.blacklist.is_blocked(vid)
                                    or (key is None and vid in self.pulse.blocked)
                                    or self.youtube.output_rejected(vid)))
            else:
                name = Path(path).relative_to(self.folder).as_posix() if Path(path).is_relative_to(self.folder) else ""
                results.append(dict(key=key,video=name or Path(path).name,disabled=name not in self.videos))
            if key is None:
                results[-1]["pulse"] = True
                results[-1]["key"] = "pulse:" + (vid or results[-1]["video"])
            if mapping_key((artist,title)) != mapping_key(pair):
                results[-1]["prefix"] = artist+" ／ "+title
            elif (artist,title) != pair:
                results[-1]["alias"] = True
        return results

    def assign(self, command):
        source = self.source(command)
        target = self.target_dj(command.dj)
        if target.loaded.get(command.deck) != (command.artist, command.title):
            raise HTTPException(409, "デッキの曲が変わりました。選び直してください。")
        if self.windows_decks and self.cues.mode == "test":
            self.windows_decks.manual.add(command.deck)
        if command.video or command.remote_id:
            target.assigned[command.deck] = dict(source, token=time.monotonic_ns() // 1000)
        else:
            target.assigned.pop(command.deck, None)
        if target is self.cues:
            target.trigger()

    def queue(self, command):
        source = self.source(command)
        if not (command.video or command.remote_id):
            raise HTTPException(400, "待機させる動画を選択してください。")
        self.standby = dict(source, token=time.monotonic_ns() // 1000)

    def release(self, token, play):
        if not self.standby or self.standby["token"] != token:
            raise HTTPException(409, "待機中の動画が変わりました。")
        if play:
            item = self.standby
            remote = item.get("remote", {})
            self.take(Take(video=item["video"], remote_id=remote.get("id", ""),
                           remote_title=remote.get("title", ""), visual=self.program["visual"],
                           revision=self.audio.revision, generation=self.generation,
                           program=self.program["number"]))
            self.program["token"] = token
        self.standby = None

    def take(self, command):
        source = self.source(command)
        if command.video and command.remember and self.audio.track:
            self.library.remember(self.audio.track["id"], str(self.video(command.video)))
        self.idle = False
        if self.fader_mode == "play":
            self.cues.manual_take()
        else:
            self.fader_mode = "off"
        self.auto = False
        self.cues.live = None
        self.cues.update()
        self.publish(command.video, command.visual)
        self.program.update(source)

    def scan(self, root=None, *, clips=False):
        if self.progress["running"]:
            raise HTTPException(409, "登録中です。")
        if root is not None:
            self.library.save("music", str(root))
            self.settings["music"] = str(root)
        if clips:
            files = {self.folder / name: ("", "") for name in self.videos
                     if not (self.folder / name).is_symlink()}
        self.progress = dict(running=True, done=0, total=0, errors=0, skipped=0, failure="",
                             collection=root is None and not clips, clips=clips)
        self.cancel.clear()

        def report(done, total, errors, skipped, failure):
            self.progress.update(done=done, total=total, errors=errors,
                                 skipped=skipped, failure=failure or self.progress["failure"])

        def register():
            if clips:
                return self.audio.video_library.index_tracks(files, self.cancel, report)
            if root is not None:
                return self.library.index(root, self.cancel, report)
            rows = collection_rows(self.config.rekordbox.db_path)
            tracks, counts = local_tracks(rows, FORMATS | {".mp4"}, self.cancel)
            self.progress.update(counts)
            self.library.index_tracks(tracks, self.cancel, report)

        async def work():
            try:
                await asyncio.to_thread(register)
            except Exception as exc:
                self.progress.update(failure=f"登録中断 ({type(exc).__name__})", aborted=True)
            finally:
                self.progress.update(running=False, cancelled=self.cancel.is_set())
                self.count = self.library.count()
                if clips:
                    self.refresh_clips()
                else:
                    self.cues.invalidate()
                    self.follow()
        self.job = asyncio.create_task(work())


def directory(value):
    path = Path(value.strip().strip('"')).expanduser()
    if not path.is_absolute() or not path.is_dir():
        raise HTTPException(400, "存在するフォルダを絶対パスで指定してください。")
    return path.resolve()


def build(config, *, desktop=None, auto_decks=False):
    desk = Console(config)
    language = getattr(desktop, "language", None) or Language(config.resolve_path("data/ui-language.txt"))
    if auto_decks and not desktop:
        from server.assist.windows_decks import WindowsDecks
        desk.windows_decks = WindowsDecks(desk)
        desk.cues.local_sender = desk.windows_decks.sender
    if desktop:
        desk.audio.capture_fn = desktop.capture
        desk.syncroom = Syncroom(factory=desktop.midi.prepare)
        desk.cues.local_sender = desktop.local_sender

    @asynccontextmanager
    async def lifespan(app):
        clock_task = asyncio.create_task(run_fx_clock(desk.fx,LOCAL))
        try:
            if desk.windows_decks:
                desk.cues.connect("", "", loopback=True)
                desk.set_transition(Transition(fader="vertical"))
            yield
        finally:
            clock_task.cancel()
            await asyncio.gather(clock_task,return_exceptions=True)
            session = desk.cues.task
            desk.cues.stop()
            if desktop:
                desktop.midi.close()
            desk.audio.stop()
            desk.cancel.set()
            if session:
                await asyncio.gather(session, return_exceptions=True)
            if desk.job:
                await desk.job

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.console = desk
    app.state.ctx = SimpleNamespace(config=config,state=desk.fx)
    app.include_router(fx_router)
    outputs = {}
    legacy_obs = set()
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.middleware("http")
    async def local(request: Request, call_next):
        if request.method == "POST" and (
                request.headers.get("origin") != "http://" + request.headers["host"] or
                request.headers.get("x-assist") != "1"):
            return JSONResponse({"detail": "local console only"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        return response

    @app.get("/")
    async def home():
        return FileResponse(STATIC / "assist.html")

    @app.get("/ui-language.js")
    async def ui_language():
        data = json.dumps({"code": language.code, "messages": MESSAGES}, ensure_ascii=False)
        return Response("window.blitzLocale=" + data + ";", media_type="application/javascript")

    @app.post("/language")
    async def set_language(code: Literal["ja", "en", "ko"]):
        try:
            language.set(code)
        except OSError:
            raise HTTPException(503, "設定を保存できません。") from None
        return {"language": language.code}

    @app.get("/output")
    async def output():
        return FileResponse(STATIC / "assist_output.html")

    @app.get("/static/{name}")
    async def static(name: str):
        if name not in {"visuals.js", "assist.js", "assist_lang.js", "assist.css", "assist_output.js", "niconico.js",
                         "youtube_preview.js", "live_fx.js", "fx_admin.js"}:
            raise HTTPException(404)
        return FileResponse(STATIC / name)

    @app.get("/video")
    async def video(name: str):
        return FileResponse(desk.video(name))

    @app.get("/devices")
    async def devices():
        try:
            return await asyncio.to_thread(desktop.inputs if desktop else inputs)
        except Exception:
            raise HTTPException(503, "録音デバイスを取得できません。")

    @app.post("/listen")
    async def listen(device: str = ""):
        if not device:
            desk.audio.stop()
        else:
            if not any(d["id"] == device for d in await devices()):
                raise HTTPException(400, "入力が見つかりません。再選択してください。")
            desk.audio.start(device)
        return {}

    @app.get("/status")
    async def status():
        if desk.pulse.reload():
            desk.mapping_revision += 1
            desk.cues.db_choices.clear()
        checks = (desk.windows_decks.display() if desk.windows_decks and desk.cues.task
                  and desk.cues.mode == "test" else {})
        loads = desk.cues.loads()
        for row in loads:
            if str(row["deck"]) in checks and desk.fader_mode == "vertical":
                row["status"] = checks[str(row["deck"])]
        return dict(language=language.code, progress=desk.progress, count=desk.count, music=desk.settings.get("music", ""),
                    pulse_db=desk.pulse.status(), mapping_revision=desk.mapping_revision,
                    live_fx=desk.fx.visual_settings(),
                    linked=desk.cues.task is not None, link=desk.cues.status,
                    link_mode=desk.cues.mode, invite_ready=bool(desk.cues.room and desk.cues.room.code),
                    dj_loads=loads, deck_checks=checks, dj_roster=desk.cues.roster(), dj_live=desk.cues.on_air,
                    syncroom=desk.syncroom.status(),
                    transition=dict(style=desk.transition.style, ms=desk.transition.ms, fader=desk.fader_mode),
                    assigned=desk.cues.assigned, mix=desk.mix(), standby=desk.standby,
                    outputs=len(outputs), legacy_obs=bool(legacy_obs),
                    silence_enabled=desk.silence_enabled, idle=desk.idle,
                    output_reports=list(outputs.values()),
                    use_collection=desk.cues.use_collection,
                    faders=desk.cues.faders,
                    cue_note=desk.cues.note, prepared=desk.cues.preload,
                    folder=str(desk.folder), videos=len(desk.videos), generation=desk.generation,
                    input=desk.audio.device, error=desk.audio.error, track=desk.audio.track,
                    revision=desk.audio.revision, held=desk.held, program=desk.program,
                    auto=desk.auto, approved=desk.approved_video(),
                    clips=len(desk.clips), matched=desk.matched_clip(), allow_clips=desk.allow_clips,
                    seconds=len(desk.audio.blocks)//FPS)

    @app.post("/dj")
    async def dj(link: Link):
        if link.enabled:
            if desk.cues.task:
                raise HTTPException(409, "先に現在のDJ接続を解除してください。")
            if (link.invite or link.loopback) and (link.host or link.key or (link.invite and link.loopback)):
                raise HTTPException(400, "招待にはIPやVPNの設定は不要です。")
            if link.host:
                try:
                    address(link.host)
                    if len(link.key) != 32 or not link.key.isascii():
                        raise ValueError
                except ValueError:
                    raise HTTPException(400, "VPN内のIPv4アドレスと32文字の接続コードが必要です。")
            desk.cues.connect(link.host, link.key, link.use_collection, invite=link.invite, loopback=link.loopback)
        else:
            session = desk.cues.task
            desk.cues.stop()
            desk.follow()
            if session:
                await asyncio.gather(session, return_exceptions=True)
        return {}

    @app.post("/dj/invitation")
    async def invitation(dj: int = 1):
        room = desk.cues.room
        if room is None or not room.code or not 1 <= dj <= len(room.seats):
            raise HTTPException(409, "有効な招待はありません。")
        return {"code":room.seats[dj-1].code}

    @app.post("/dj/syncroom/prepare")
    async def prepare_midi():
        try:
            if desktop:
                desktop.midi.prepare()
            else:
                await asyncio.to_thread(prepare_syncroom)
        except (OSError, ValueError, AttributeError) as exc:
            detail = "CoreMIDIの仮想ポートを作成できません。" if desktop else "専用ポートを準備できません。Windows MIDI サービスを確認してください。"
            raise HTTPException(409, detail) from exc
        return {}

    @app.post("/dj/syncroom")
    async def syncroom(config: Routing):
        if not desk.cues.guests or desk.held:
            raise HTTPException(409, "外部DJ招待とHOLDを確認してください。")
        try:
            desk.syncroom.apply(config, desk.cues.on_air)
        except (ValueError, OSError) as exc:
            raise HTTPException(409, str(exc)) from None
        return {}

    @app.post("/dj/syncroom/stop")
    async def stop_syncroom():
        desk.syncroom.stop()
        return {}

    @app.post("/dj/live")
    async def select_dj(dj: int):
        try:
            desk.cues.select_guest(dj)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        return {}

    @app.post("/dj/place")
    async def place(item: Placement):
        cues = desk.cues
        if (not cues.task or cues.mode not in ("local", "test") or desk.held
                or cues.waiting != (item.artist, item.title)):
            raise HTTPException(409, "未確定の曲、接続先、HOLDを確認してください。")
        if desktop and cues.mode == "test":
            try:
                await desktop.place(item)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from None
        else:
            await asyncio.to_thread(place_local, item)
        return {}

    @app.post("/browse")
    async def browse(music: bool):
        from server.web.routes_admin import _browse_for_directory
        initial = desk.settings.get("music") if music else str(desk.folder)
        try:
            return await asyncio.to_thread(desktop.browse if desktop else _browse_for_directory, initial or str(Path.home()),
                                           language("音源フォルダを選択" if music else "映像フォルダを選択"))
        except Exception:
            raise HTTPException(503, "フォルダのパスを入力してください。")

    @app.post("/videos")
    async def videos(path: str):
        if desk.progress["running"] and desk.progress.get("clips"):
            raise HTTPException(409, "動画の音声を登録中です。")
        folder = directory(path)
        if desk.program["video"] and desk.folder != folder:
            raise HTTPException(409, "フォルダを変える前に生成映像に切り替えてください。")
        desk.load_videos(folder)
        desk.follow()
        desk.library.save("videos", str(folder))
        return {}

    @app.post("/index")
    async def index(path: str):
        desk.scan(directory(path))
        return {}

    @app.post("/collection")
    async def collection():
        desk.scan()
        return {}

    @app.post("/clips")
    async def clips():
        desk.scan(clips=True)
        return {}

    @app.post("/allow-clips")
    async def allow_clips(enabled: bool, command: Take):
        if enabled:
            desk.check(command)
            if not desk.clips:
                raise HTTPException(409, "動画の音声を先に登録してください。")
        desk.allow_clips = enabled
        desk.cues.update()
        desk.follow()
        return {}

    @app.post("/cancel")
    async def cancel():
        desk.cancel.set()
        return {}

    @app.get("/candidates")
    async def candidates(q: str = ""):
        return dict(revision=desk.audio.revision, generation=desk.generation,
                    items=desk.candidates(q.strip()))

    @app.post("/external")
    async def external(revision: int):
        audio = desk.audio
        if (revision != audio.revision or desk.external_busy or audio.track
                or len(audio.blocks) < audio.blocks.maxlen):
            raise HTTPException(409, "未特定の音声が6秒たまってから実行してください。")
        desk.external_busy = True
        try:
            result = await audio.external()
        except Exception:
            raise HTTPException(502, "外部照合に失敗しました。")
        finally:
            desk.external_busy = False
        if revision != audio.revision:
            raise HTTPException(409, "入力状態が変わったため結果を破棄しました。")
        return result

    @app.post("/catalog")
    async def catalog(request: Lookup):
        return await desk.lookup(request)

    @app.post("/unplayable")
    async def unplayable(video: str, code: int):
        from server.web.routes_admin import _extract_video_id
        if video and _extract_video_id(video) == video:
            desk.youtube.report_output_error(video, code)
        return {"excluded":desk.youtube.output_rejected(video)}

    @app.post("/hold")
    async def hold(enabled: bool):
        desk.frozen_mix = desk.mix() if enabled else None
        desk.held = enabled
        desk.cues.trigger()
        desk.follow()
        return {}

    @app.post("/approve")
    async def approve(command: Take):
        desk.approve(command)
        return {}

    @app.post("/auto")
    async def auto(enabled: bool, command: Take):
        if enabled:
            desk.check(command)
            if desk.fader_mode == "play":
                desk.fader_mode = "off"
        desk.auto = enabled
        if not enabled:
            desk.cues.live = None
        desk.follow()
        return {}

    @app.post("/pulse-db")
    async def pulse_db(enabled: bool):
        root = read_pointer() if enabled else None
        if enabled and not root:
            raise HTTPException(409, "BLITZ PULSEのデータフォルダが見つかりません。")
        pulse = PulseMappings(root)
        if pulse.error:
            raise HTTPException(409, pulse.error)
        desk.library.save("pulse_root", str(root) if root else "")
        desk.pulse = pulse
        desk.mapping_revision += 1
        desk.cues.db_choices.clear()
        return pulse.status()

    @app.post("/saved")
    async def saved(command: SavedRequest):
        return desk.saved(command)

    @app.post("/silence")
    async def silence(enabled: bool):
        desk.silence_enabled = enabled
        if not enabled:
            desk.idle = False
        return {}

    @app.post("/transition")
    async def transition(options: Transition):
        desk.set_transition(options)
        return {}

    @app.post("/assign")
    async def assign(command: Slot):
        desk.assign(command)
        return {}

    @app.post("/standby")
    async def standby(command: Take):
        desk.queue(command)
        return {}

    @app.post("/release")
    async def release(token: int, play: bool):
        desk.release(token, play)
        return {}

    @app.post("/take")
    async def take(command: Take):
        desk.take(command)
        return desk.program

    async def monitor_output(ws):
        while True:
            message = await ws.receive_json()
            if not isinstance(message, dict):
                continue
            for name in ("outputError", "next"):
                if isinstance(message.get(name), str):
                    outputs[ws][name] = message[name][:160]
            if type(message.get("token")) is int:
                outputs[ws]["token"] = message["token"]

    @app.websocket("/live")
    async def live(ws: WebSocket):
        if ws.headers.get("origin") != "http://" + ws.headers["host"]:
            await ws.close(code=1008)
            return
        await ws.accept()
        monitor = None
        if ws.query_params.get("view") == "output":
            outputs[ws] = {"deck_mix":ws.query_params.get("mix")=="2",
                           "fx":ws.query_params.get("fx")=="1",
                           "player_version":{"2":2, "3":3}.get(ws.query_params.get("player"),1),
                           "obs":"obs/" in ws.headers.get("user-agent","").lower()}
            monitor = asyncio.create_task(monitor_output(ws))
        elif "view" not in ws.query_params and "obs/" in ws.headers.get("user-agent","").lower():
            legacy_obs.add(ws)
        try:
            last = None
            last_decks = None
            last_fx = last_clock = None
            while not monitor or not monitor.done():
                data = dict(**desk.audio.meter, program=desk.output(), faders=desk.cues.faders,
                            mix=desk.mix(), standby=desk.standby, now=time.monotonic(),
                            transition=dict(style=desk.transition.style, ms=desk.transition.ms))
                if last != desk.cues.preload:
                    last = data["preload"] = desk.cues.preload
                if ws in outputs:
                    decks = desk.cues.prepare_decks() if desk.fader_mode == "play" else {}
                    if decks != last_decks:
                        last_decks = data["deck_preload"] = decks
                settings = desk.fx.visual_settings()
                if settings != last_fx:
                    last_fx = data["live_fx"] = settings
                sample = desk.fx.sample()
                if sample != last_clock:
                    last_clock = data["fx_clock"] = sample
                await ws.send_json(data)
                await asyncio.sleep(.02 if desk.cues.task else .05 if desk.audio.device else .25)
        except (WebSocketDisconnect, OSError):
            pass
        finally:
            legacy_obs.discard(ws)
            outputs.pop(ws, None)
            if monitor:
                monitor.cancel()
                await asyncio.gather(monitor, return_exceptions=True)
    return app


def main(*, auto_decks=False):
    config = load_config()
    app = build(config, auto_decks=auto_decks)
    host = "127.0.0.1"

    def show():
        if _wait_for(host, PORT):
            open_url(f"http://{host}:{PORT}/")

    if config.server.open_browser:
        threading.Thread(target=show, daemon=True).start()
    print(f"VJ ASSIST   http://{host}:{PORT}/   OBS   http://{host}:{PORT}/output")
    uvicorn.run(app, host=host, port=PORT, access_log=False)


if __name__ == "__main__":
    main()

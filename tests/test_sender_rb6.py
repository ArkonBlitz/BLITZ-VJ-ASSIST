import asyncio
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

if sys.platform != "win32":
    raise unittest.SkipTest("Windows DJ Sender")

from bridge.apple_titles import LocalDeckReader, LocalTitles
from bridge.core.event_bus import EventBus
from bridge.core.event_engine import EventEngine
from bridge.providers.file_access import FileAccessProvider, path_key
from server.assist.portable_dj import bridge, place_stream, stream_bridge
from server.assist.room import clean_event


class Sender6Tests(unittest.IsolatedAsyncioTestCase):
    def test_six_uses_own_database_readonly_even_with_seven_installed(self):
        from sqlalchemy import create_engine, text
        from sqlalchemy.orm import Session
        db = create_engine("sqlite://")
        with Session(db) as session:
            session.execute(text("CREATE TABLE djmdContent(FolderPath,Title,ArtistID)"))
            session.execute(text("CREATE TABLE djmdArtist(ID,Name)"))
            session.execute(text("INSERT INTO djmdArtist VALUES(1,'Band')"))
            session.execute(text("""INSERT INTO djmdContent VALUES
              ('file://localhost/D:/Songs/Track%201.mp3','First',1),
              ('spotify:track:private','Stream',1),('apple-music:jp:1','Other',1),
              ('D:/hidden.wav','$A7:v1:fake',1)"""))
            factory = Mock()
            factory.return_value.session = session
            with patch("pyrekordbox.config.get_config", return_value={"db_path":"six/master.db"}) as config, \
                 patch("bridge.providers.file_access._import_pyrekordbox", return_value=(factory, None)):
                provider = FileAccessProvider(Mock(), Mock(), rb6=True)
                provider._load_index()
            config.assert_called_once_with("rekordbox6")
            factory.assert_called_once_with(path="six/master.db")
            factory.return_value.close.assert_called_once()
            self.assertEqual(session.scalar(text("PRAGMA query_only")), 1)
            self.assertEqual(provider._by_path, {path_key(r"D:\Songs\Track 1.mp3"): ("Band","First")})
        db.dispose()

    def test_explicit_xml_rejects_remote_and_non_collection_entries(self):
        with TemporaryDirectory() as root:
            path = Path(root)/"list.xml"
            provider = FileAccessProvider(Mock(), Mock(), rb6=True, collection_xml=path)
            path.write_text("""<DJ_PLAYLISTS><COLLECTION>
              <TRACK Name="曲" Artist="DJ" Location="file:///C:/Music/test%20song.mp3"/>
              <TRACK Name="Secret" Location="file://host/share/song.mp3"/>
              <TRACK Name="Remote" Location="https://example.org/song.mp3"/>
              </COLLECTION><PLAYLISTS><TRACK Name="Other" Location="D:/ignored.mp3"/>
              </PLAYLISTS></DJ_PLAYLISTS>""", encoding="utf-8")
            provider._load_index()
            self.assertEqual(provider._by_path, {path_key(r"C:\Music\test song.mp3"): ("DJ","曲")})
            path.write_text("<!DOCTYPE doc><doc/>")
            with self.assertRaises(ValueError):
                provider._load_index()

    async def test_six_has_only_local_provider_and_never_requests_streaming(self):
        with patch("bridge.app.running_version", return_value="6.8.5"), \
             patch("bridge.app.DirectMemoryProvider") as memory, \
             patch("server.detection.apple_collection.AppleAccess") as streaming, \
             patch.object(FileAccessProvider, "start"):
            app = bridge(screen_left=1)
            ctx = app.state.ctx
            self.assertTrue(ctx.local_only)
            self.assertEqual([p.name for p in ctx.providers], ["file_access"])
            self.assertTrue(ctx.providers[0].rb6)
            async with app.router.lifespan_context(app):
                self.assertIsInstance(ctx.title_reader, LocalDeckReader)
                self.assertFalse(hasattr(ctx,"streaming"))
            memory.assert_not_called()
            streaming.assert_not_called()
            self.assertFalse(any(r.path.startswith("/debug/observe") for r in app.routes))

    async def test_xml_timestamp_change_delivers_unplaced_load_then_manual_deck(self):
        with TemporaryDirectory() as root:
            song = Path(root)/"test song.mp3"
            song.write_bytes(b"dummy")
            xml = Path(root)/"collection.xml"
            xml.write_text(f'<DJ_PLAYLISTS><COLLECTION><TRACK Name="Title" Artist="Artist" '
                           f'Location="{song.as_uri()}"/></COLLECTION></DJ_PLAYLISTS>')
            with patch("bridge.app.running_version", return_value=None):
                app = bridge(screen_left=0, collection_xml=xml)
            ctx = app.state.ctx
            async with app.router.lifespan_context(app):
                self.assertTrue(ctx.local_only)
                self.assertEqual(ctx.local_titles, (("Artist", "Title"),))
                self.assertFalse(hasattr(ctx,"title_reader"))
                packets = asyncio.Queue()
                task = asyncio.create_task(stream_bridge(ctx, packets.put))
                try:
                    initial = await asyncio.wait_for(packets.get(), 2)
                    self.assertFalse(initial["playing"])
                    self.assertIsNone(initial["tempo_master_deck"])
                    watcher = ctx.providers[0]._watchers[-1]
                    for _ in range(100):
                        if watcher._seen:
                            break
                        await asyncio.sleep(.02)
                    self.assertTrue(watcher._seen)
                    st = song.stat()
                    os.utime(song, ns=(st.st_atime_ns-10_000_000_000, st.st_mtime_ns))
                    packet = clean_event(await asyncio.wait_for(packets.get(), 5))
                    self.assertEqual(packet["prepared_track"], {"artist":"Artist", "title":"Title"})
                    self.assertNotIn("test song", str(packet))
                    self.assertIsNone(ctx.engine.decks[1].track)
                    self.assertIsNone(ctx.engine.decks[2].track)
                    await place_stream(ctx, 2, "Artist", "Title")
                    await ctx.engine.flush_settles()
                    event = clean_event(await asyncio.wait_for(packets.get(), 2))
                    self.assertEqual((event["type"],event["deck"]), ("deck_track_loaded", 2))
                    self.assertIsNone(ctx.engine.tempo_master_deck)
                    self.assertFalse(ctx.engine.decks[2].playing)
                finally:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

    async def test_visible_local_pair_needs_two_reads_and_respects_reverse(self):
        engine = EventEngine(EventBus(), decks=2, settle_seconds=0)
        pair = ("Artist","Song")
        reader = LocalDeckReader(engine, LocalTitles([pair]), 2)
        def scan(pid, master, sides, apple, spotify, local, cache, lookup, candidates, pending):
            self.assertIsNone(master)
            self.assertIsNone(lookup)
            self.assertIsNone(spotify)
            cache[1] = ((1,2,0,False), pair, True, 0)
            return {1:pair}
        with patch("bridge.apple_titles.scan_headers", side_effect=scan):
            await reader.poll(1)
            self.assertIsNone(engine.decks[2].track)
            await reader.poll(1)
            await engine.flush_settles()
        self.assertIsNone(engine.decks[1].track)
        self.assertEqual(engine.decks[2].track.title,"Song")
        self.assertFalse(engine.decks[2].playing)
        self.assertIsNone(engine.tempo_master_deck)

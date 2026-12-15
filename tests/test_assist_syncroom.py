import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from server.assist.cues import Cues
from server.assist.syncroom import MidiOut, Routing, Syncroom


class Port:
    def __init__(self):
        self.log = []
        self.lost = False

    def volume(self, m, v):
        self.check()
        assert 1 <= m <= 5
        self.log.append((m, v))

    def monitor(self, v):
        self.check()
        self.log.append((-1, v))

    def check(self):
        if self.lost:
            raise OSError("lost")

    def close(self):
        pass


class SyncTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.port = Port()
        self.mix = Syncroom(lambda: self.port)
        self.config = Routing(members=[5, 0, 0, 0, 0, 2], volumes=[65,74,74,74,74,80])
        self.desk = SimpleNamespace(syncroom=self.mix, held=False, fader_mode="off",
                                    transition=SimpleNamespace(ms=100,style="mix"))
        self.cues = Cues(self.desk)
        self.cues.room = self.cues.lineup()
        for seat in self.cues.room.seats:
            seat.active = True

    def test_only_member_cc7(self):
        out = MidiOut.__new__(MidiOut)
        out.api = Mock()
        out.handle = object()
        out.api.midiOutShortMsg.return_value = 0
        for n in range(1,6):
            out.volume(n, 74)
            out.api.midiOutShortMsg.assert_called_with(out.handle, 0x4a07b0+n)
        for n, v in [(0,0), (6,20), (15,0), (1,128)]:
            with self.assertRaises(ValueError):
                out.volume(n,v)
        out.monitor(74)
        out.api.midiOutShortMsg.assert_called_with(out.handle, 0x4a07b0)
        for v in (-1, 128):
            with self.assertRaises(ValueError):
                out.monitor(v)

    async def test_self_silences_guests_without_touching_own_monitor(self):
        self.cues.select_guest(6)
        config = Routing(members=[1,0,0,0,0,-1], volumes=[74]*6)
        self.mix.apply(config,6)
        self.assertEqual(self.port.log, [(1,0)])
        self.assertEqual(self.mix.status()["members"],config.members)
        self.assertFalse(self.mix.status()["self_monitor"])
        self.cues.select_guest(1)
        await self.mix.task
        self.assertEqual(self.mix.values,{1:74})
        self.cues.select_guest(6)
        await self.mix.task
        self.assertEqual(self.mix.values,{1:0})
        self.assertEqual({m for m,v in self.port.log},{1})
        self.assertEqual(self.cues.on_air,6)
        with self.assertRaises(ValueError):
            self.cues.select_guest(2)
        self.assertEqual(self.cues.on_air,6)

    async def test_optional_monitor_crossfades_with_five_remote_members(self):
        self.cues.select_guest(1)
        config = Routing(members=[1,2,3,4,5,-1],volumes=[65,72,73,74,75,80],self_monitor=True)
        self.mix.apply(config,1)
        self.assertEqual(self.mix.values,{-1:0,1:65,2:0,3:0,4:0,5:0})
        self.assertTrue(self.mix.status()["self_monitor"])
        self.cues.select_guest(6)
        await self.mix.task
        self.assertTrue(any(m==-1 and 0<v<80 for m,v in self.port.log))
        self.assertEqual(self.mix.values,{-1:80,1:0,2:0,3:0,4:0,5:0})
        self.cues.select_guest(1)
        await self.mix.task
        self.assertEqual(self.mix.values[-1],0)
        self.assertEqual(self.mix.values[1],65)
        self.port.log.clear()
        self.mix.apply(Routing(members=config.members,volumes=config.volumes),1)
        self.assertNotIn(-1,self.mix.values)
        self.assertTrue(all(m>0 for m,_ in self.port.log))
        self.mix.stop()
        self.assertFalse(self.mix.status()["self_monitor"])

    async def test_dj_change_fades_only_confirmed_members_and_supports_sixth_dj(self):
        self.cues.select_guest(1)
        self.assertFalse(self.port.log)
        self.mix.apply(self.config,1)
        self.assertEqual(self.port.log,[(2,0),(5,65)])
        self.cues.select_guest(6)
        await self.mix.task
        self.assertEqual(self.cues.on_air,6)
        self.assertEqual(self.mix.values,{5:0,2:80})
        self.assertTrue(any(m==2 and 0<v<80 for m,v in self.port.log))
        self.assertEqual(set(m for m,v in self.port.log), {2,5})
        self.cues.select_guest(1)
        await asyncio.sleep(.04)
        self.cues.select_guest(6)
        await self.mix.task
        self.assertEqual(self.mix.values,{5:0,2:80})
        self.cues.stop()
        self.assertFalse(self.mix.routes)

    async def test_unmapped_or_missing_port_never_takes_program(self):
        self.mix.apply(self.config,None)
        self.assertEqual(self.mix.values,{5:0,2:0})
        with self.assertRaises(ValueError):
            self.cues.select_guest(2)
        self.port.lost = True
        with self.assertRaises(ValueError):
            self.cues.select_guest(1)
        self.assertIsNone(self.cues.on_air)
        self.assertTrue(self.mix.error)

    async def test_reject_duplicate_and_out_of_range_before_sending(self):
        for members in ([0]*6, [1]*6, [0,0,0,0,1,6], [0,0,0,0,1,0], [-1,1,2,3,4,-1], [-2,1,0,0,0,0]):
            with self.assertRaises(ValueError):
                self.mix.apply(Routing(members=members,volumes=[80]*6),1)
        with self.assertRaises(ValueError):
            self.mix.apply(Routing(members=self.config.members,volumes=[74]*6,self_monitor=True),1)
        self.assertEqual(self.port.log,[])

    async def test_cut_and_hold(self):
        self.mix.apply(self.config,None)
        self.desk.held = True
        with self.assertRaises(ValueError):
            self.cues.select_guest(1)
        self.desk.held = False
        self.desk.transition.style = "cut"
        self.cues.select_guest(1)
        self.assertIsNone(self.mix.task)
        self.assertEqual(self.mix.values,{5:65,2:0})

    async def test_repeat_endpoints_after_mix_and_cancel_obsolete_sends(self):
        config = Routing(members=[1,0,0,0,0,-1],volumes=[74]*6,self_monitor=True)
        self.mix.apply(config,1)
        old_handles = list(self.mix.resends)
        self.mix.switch(6,"mix",100)
        self.assertTrue(all(h.cancelled() for h in old_handles))
        await self.mix.task
        self.assertEqual(self.port.log[-2:],[(1,0),(-1,74)])
        self.port.log.clear()
        await asyncio.sleep(.65)
        self.assertEqual(self.port.log,[(1,0),(-1,74)]*3)
        self.mix.switch(1,"cut",0)
        self.mix.stop()
        self.port.log.clear()
        await asyncio.sleep(.22)
        self.assertEqual(self.port.log,[])

    async def test_midi_loss_during_resend_stops_batch(self):
        self.mix.apply(self.config,1)
        self.port.lost = True
        await asyncio.sleep(.15)
        self.assertEqual(self.mix.error,"lost")
        self.assertFalse(self.mix.resends)
        self.assertIsNone(self.mix.port)

    async def test_restore_does_not_mute_room_while_waiting_for_first_selection(self):
        config = Routing(members=[1,0,0,0,0,-1], volumes=[74]*6, self_monitor=True, previous_live=6)
        self.mix.apply(config,None)
        self.assertFalse(self.port.log)
        self.assertFalse(self.mix.resends)
        self.cues.select_guest(1)
        await self.mix.task
        self.assertEqual(self.mix.values,{-1:0,1:74})
        with self.assertRaises(ValueError):
            self.mix.apply(config,1)
        self.mix.stop()

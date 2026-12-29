"""Check which local collection files rekordbox itself has open.

Only query file attributes and file users, never open the process or read
the song. Access time is a shortlist, never proof of a load or deck number.
"""
from __future__ import annotations

import ctypes as c
import heapq
import ntpath
import os
import sys
import time
from dataclasses import dataclass, field
from functools import lru_cache


@lru_cache(maxsize=1)
def _apis():
    from ctypes import wintypes as w

    kernel = c.WinDLL("kernel32", use_last_error=True)
    create, close = kernel.CreateFileW, kernel.CloseHandle
    create.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
    create.restype = w.HANDLE
    close.argtypes = [w.HANDLE]
    close.restype = w.BOOL
    query = c.WinDLL("ntdll").NtQueryInformationFile
    query.argtypes = [w.HANDLE, c.c_void_p, c.c_void_p, w.ULONG, c.c_int]
    query.restype = c.c_long
    return create, close, query


class _FileUsers(c.Structure):
    _fields_ = [("count", c.c_uint32), ("pids", c.c_size_t * 128)]


def held_by(path, pid):
    """True/False for a completed query, None for unreadable/unsupported."""
    if sys.platform != "win32" or not pid:
        return None
    try:
        create, close, query = _apis()
        # FILE_READ_ATTRIBUTES, share read/write/delete, OPEN_EXISTING.
        handle = create(path, 0x80, 7, None, 3, 0, None)
        if handle in (None, c.c_void_p(-1).value):
            return None
        try:
            users = _FileUsers()
            io = (c.c_size_t * 2)()
            # FileProcessIdsUsingFileInformation, from FILE_INFORMATION_CLASS.
            status = query(handle, io, c.byref(users), c.sizeof(users), 47)
            needed = _FileUsers.pids.offset + users.count * c.sizeof(c.c_size_t)
            if status or users.count > len(users.pids) or not needed <= io[1] <= c.sizeof(users):
                return None
            return pid in users.pids[:users.count]
        finally:
            close(handle)
    except (AttributeError, OSError, ValueError):
        return None


@dataclass
class Snapshot:
    pid: int
    held: dict = field(default_factory=dict)
    closed: set = field(default_factory=set)
    fresh: set = field(default_factory=set)
    retained: set = field(default_factory=set)

    def bind(self, stable):
        """Remember the current pair separately from lingering old files."""
        wanted = set(stable.values())
        active = {k:v for k,v in self.held.items() if v in wanted}
        if len(wanted) != 2 or len(active) != 2 or set(active.values()) != wanted:
            return None
        return Snapshot(self.pid, active, retained=self.held.keys() - active.keys())

    def replacement(self, before, partner):
        """A single new file with a verified, unchanged partner.

        rekordbox may retain the replaced file for several seconds, so a
        positive query for that file is permitted. A failed query is not.
        """
        if not before or self.pid != before.pid or len(before.held) != 2:
            return None
        gone = before.held.keys() - self.held.keys()
        added = self.held.keys() - before.held.keys() - before.retained
        if len(added) != 1 or not gone <= self.closed or not added <= self.fresh:
            return None
        if not any(v == partner and self.held.get(k) == v for k,v in before.held.items()):
            return None
        entered = self.held[next(iter(added))]
        if entered in before.held.values():
            return None
        return entered


class TrackFiles:
    def __init__(self, index, *, query=held_by):
        self.rows = {path:pair for path,pair in index.items()
                     if ntpath.isabs(path) and not path.startswith(("\\\\", "//"))
                     and len(ntpath.splitdrive(path)[0]) == 2}
        self.query = query
        self.last_key = None
        self.recheck = 0
        self.shortlist = set()
        self.confirm = set()
        self.probed = set()

    def _latest(self):
        stamps = []
        for path in self.rows:
            try:
                stamps.append((os.stat(path).st_atime_ns, path))
            except (OSError, ValueError):
                continue
        return {path for _,path in heapq.nlargest(8, stamps)}

    def read(self, pid, key, before, hints):
        # Only run on initial placement or a changed/unresolved header. Do
        # not enumerate process handles or sweep file-user queries over a DB.
        now = time.monotonic()
        refresh = self.last_key != (pid, key) or now >= self.recheck
        if refresh:
            self.shortlist = self._latest()
            self.probed.clear()
            self.confirm.clear()
            self.last_key = pid, key
            self.recheck = now + 3
        hinted = {path for path,pair in self.rows.items() if pair in hints} if hints else set()
        paths = (self.shortlist - self.probed) | self.confirm | hinted
        if before and before.pid == pid:
            paths.update(before.held)
            paths.update(before.retained)
        sample = Snapshot(pid)
        for path in paths:
            result = self.query(path, pid)
            if result is True:
                sample.held[path] = self.rows[path]
                try:
                    if 0 <= time.time() - os.stat(path).st_atime <= 6:
                        sample.fresh.add(path)
                except (OSError, ValueError):
                    pass
            elif result is False:
                sample.closed.add(path)
        self.probed.update(paths)
        self.confirm = set(sample.held)
        return sample

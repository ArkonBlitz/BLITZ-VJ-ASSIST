"""Create the dedicated, non-persistent loopback pair in Windows MIDI Services.

Uses Microsoft's WindowsMidiServices.idl and the same transport config API as
MidiServiceTransportPluginConfigManager. No driver, registry or file changes.
"""
import ctypes as c
import json
import uuid

OUT = "VJ ASSIST Send"
IN = "VJ ASSIST Receive"
LOOPBACK = "{942BF02D-93C0-4EA8-B03E-D51156CA75E1}"
PAIR = "{696D46EA-4444-4A14-A9DD-1C615EAD6DE1}"


class GUID(c.Structure):
    _fields_ = [("data1", c.c_uint32), ("data2", c.c_uint16),
                ("data3", c.c_uint16), ("data4", c.c_ubyte * 8)]


def guid(value):
    return GUID.from_buffer_copy(uuid.UUID(value).bytes_le)


def create():
    ole = c.OleDLL("ole32")
    ptr = c.c_void_p
    ref = c.byref
    transport, manager, response = ptr(), ptr(), ptr()
    request = {"endpointTransportPluginSettings": {LOOPBACK: {"create": {PAIR: {
        "endpointA": {"name": OUT, "uniqueIdentifier": "BlitzVJAssistOut"},
        "endpointB": {"name": IN, "uniqueIdentifier": "BlitzVJAssistIn"},
    }}}}}

    def method(obj, index, *args):
        vtable = c.cast(obj, c.POINTER(c.POINTER(ptr))).contents
        return c.WINFUNCTYPE(c.HRESULT, ptr, *args)(vtable[index])

    def release(obj):
        if obj:
            vtable = c.cast(obj, c.POINTER(c.POINTER(ptr))).contents
            c.WINFUNCTYPE(c.c_ulong, ptr)(vtable[2])(obj)

    ole.CoInitializeEx(None, 0)
    try:
        ole.CoCreateInstance(ref(guid("2BA15E4E-5417-4A66-85B8-2B2260EFBC84")), None, 1,
                             ref(guid("EA264200-3328-49E5-8815-73649A8748BE")), ref(transport))
        method(transport, 3, ptr, ptr)(transport, ref(guid("F19DD642-1809-4497-9EEE-F230B11BD6FB")),
                                       ref(manager))
        method(manager, 3, GUID, ptr, ptr)(manager, guid(LOOPBACK), None, None)
        try:
            method(manager, 4, c.c_wchar_p, ptr)(manager, json.dumps(request), ref(response))
            return json.loads(c.wstring_at(response)) if response else {}
        finally:
            method(manager, 5)(manager)
    finally:
        if response:
            c.WinDLL("ole32").CoTaskMemFree(response)
        release(manager)
        release(transport)
        c.WinDLL("ole32").CoUninitialize()

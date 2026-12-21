"""Talk to a Kindle connected over USB (MTP) on macOS and Linux, via libmtp.

Does the same five actions as kindle_mtp.ps1 and returns the same dicts, with
two differences that come from the device:

- One connection serves the whole process. Some Kindles (the 12th generation
  Paperwhite, for one) drop off USB when an MTP session is closed and must be
  plugged in again, so the connection is kept open and never released. Just
  exiting leaves the Kindle ready for the next run.
- It is read-only: none of libmtp's functions that change the device are declared.

The structs below follow libmtp.h (libmtp 1.1, soname 9).
"""
from __future__ import annotations

import ctypes
import ctypes.util
import threading
from ctypes import POINTER, c_char_p, c_int, c_long, c_uint8, c_uint16, c_uint32, c_uint64, c_void_p
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

AMAZON = 0x1949
FOLDER = 0                   # LIBMTP_FILETYPE_FOLDER
NO_DEVICE = 5                # LIBMTP_ERROR_NO_DEVICE_ATTACHED
MAX_DEPTH = 3                # same as kindle_mtp.ps1
SKIP_FOLDERS = {"dictionaries", ".cache"}
# find_library() misses these when Python doesn't come from the same place.
LIBRARY_PATHS = ("/opt/homebrew/lib/libmtp.dylib", "/usr/local/lib/libmtp.dylib",
                 "/opt/local/lib/libmtp.dylib", "libmtp.so.9")


class LibmtpError(Exception):
    pass


class DeviceEntry(ctypes.Structure):
    _fields_ = [("vendor", c_char_p), ("vendor_id", c_uint16), ("product", c_char_p),
                ("product_id", c_uint16), ("device_flags", c_uint32)]


class RawDevice(ctypes.Structure):
    _fields_ = [("device_entry", DeviceEntry), ("bus_location", c_uint32), ("devnum", c_uint8)]


class File(ctypes.Structure):
    pass


File._fields_ = [("item_id", c_uint32), ("parent_id", c_uint32), ("storage_id", c_uint32),
                 ("filename", c_char_p), ("filesize", c_uint64), ("modificationdate", c_long),
                 ("filetype", c_int), ("next", POINTER(File))]

FUNCTIONS = {
    "LIBMTP_Init": (None, []),
    "LIBMTP_Detect_Raw_Devices": (c_int, [POINTER(POINTER(RawDevice)), POINTER(c_int)]),
    "LIBMTP_Open_Raw_Device_Uncached": (c_void_p, [POINTER(RawDevice)]),
    "LIBMTP_Get_Files_And_Folders": (POINTER(File), [c_void_p, c_uint32, c_uint32]),
    "LIBMTP_destroy_file_t": (None, [POINTER(File)]),
    "LIBMTP_Get_File_To_File": (c_int, [c_void_p, c_uint32, c_char_p, c_void_p, c_void_p]),
}


def load():
    """The libmtp library, or None if it isn't installed."""
    for path in (ctypes.util.find_library("mtp"), *LIBRARY_PATHS):
        if not path:
            continue
        try:
            lib = ctypes.CDLL(path)
            for name, (restype, argtypes) in FUNCTIONS.items():
                function = getattr(lib, name)
                function.restype, function.argtypes = restype, argtypes
        except (OSError, AttributeError):         # missing, or built for another CPU
            continue
        lib.LIBMTP_Init()
        return lib
    return None


@dataclass(frozen=True)
class Item:
    id: int
    name: str
    size: int
    folder: bool
    storage: int


# The top level, on any storage (LIBMTP_FILES_AND_FOLDERS_ROOT). Below it, a
# Kindle only lists a folder when asked with the ID of the storage it is on.
ROOT = Item(0xFFFFFFFF, "", 0, True, 0)


class Kindle:
    def __init__(self, lib):
        self.lib = lib
        self.device = None                        # LIBMTP_mtpdevice_t*
        self.address = None                       # (bus, device number) it was opened at
        self.folders: dict[Item, list[Item]] = {}    # contents by folder
        self.lock = threading.RLock()             # the GUI polls from its own thread

    # ---------------------------------------------------------------- connection
    def _attached(self) -> list[RawDevice]:
        found, count = POINTER(RawDevice)(), c_int(0)
        code = self.lib.LIBMTP_Detect_Raw_Devices(ctypes.byref(found), ctypes.byref(count))
        if code not in (0, NO_DEVICE):
            raise LibmtpError(f"libmtp couldn't look for USB devices (error {code}).")
        return [found[i] for i in range(count.value)
                if found[i].device_entry.vendor_id == AMAZON]

    def _connect(self):
        attached = self._attached()
        if self.device and self.address not in [(d.bus_location, d.devnum) for d in attached]:
            self.device = None                    # unplugged since
        if not attached:
            raise LibmtpError("No Kindle found. Plug it in, switch it on and unlock it.")
        if not self.device:
            self.device = self.lib.LIBMTP_Open_Raw_Device_Uncached(ctypes.byref(attached[0]))
            if not self.device:
                raise LibmtpError(
                    "The Kindle is plugged in but can't be opened. Quit other programs that "
                    "use it (calibre, OpenMTP), then unplug it and plug it in again.")
            self.address = (attached[0].bus_location, attached[0].devnum)

    # ---------------------------------------------------------------- reading
    def _items(self, folder: Item) -> list[Item]:
        if folder not in self.folders:
            items = []
            entry = self.lib.LIBMTP_Get_Files_And_Folders(self.device, folder.storage, folder.id)
            while entry:
                f = entry.contents
                name = (f.filename or b"").decode("utf-8", errors="replace")
                if name not in ("", ".", "..") and "/" not in name:
                    items.append(Item(f.item_id, name, f.filesize, f.filetype == FOLDER,
                                      f.storage_id))
                following = ctypes.cast(f.next, POINTER(File))    # a copy: entry is freed next
                self.lib.LIBMTP_destroy_file_t(entry)
                entry = following
            self.folders[folder] = items
        return self.folders[folder]

    def _child(self, folder: Item, name: str, is_folder: bool) -> Item | None:
        return next((i for i in self._items(folder)
                     if i.name == name and i.folder == is_folder), None)

    def _documents(self) -> Item:
        documents = self._child(ROOT, "documents", True)
        if not documents:
            raise LibmtpError("Kindle found but storage is not readable. Unlock it.")
        return documents

    def _copy(self, item: Item, dest) -> Path:
        dest = Path(dest)
        dest.mkdir(parents=True, exist_ok=True)
        target = dest / item.name
        part = dest / (item.name + ".part")
        try:
            code = self.lib.LIBMTP_Get_File_To_File(self.device, item.id, bytes(part), None, None)
            size = part.stat().st_size if part.exists() else 0
            if code or size != item.size:
                raise LibmtpError(f"Couldn't copy {item.name}: got {size} of {item.size} bytes. "
                                  "Is the Kindle still connected and unlocked?")
            part.replace(target)
        finally:
            part.unlink(missing_ok=True)
        return target

    def _copy_document(self, rel: str, dest) -> Path:
        *parents, name = rel.split("/")
        folder = self._documents()
        for parent in parents:
            found = self._child(folder, parent, True)
            if not found:
                raise LibmtpError(f"Folder not found: {parent}")
            folder = found
        item = self._child(folder, name, False)
        if not item:
            raise LibmtpError(f"File not found on the Kindle: {rel}")
        return self._copy(item, dest)

    def _walk(self, folder: Item, prefix: str = "", depth: int = 0):
        for item in self._items(folder):
            rel = prefix + item.name
            if not item.folder:
                yield {"path": rel, "folder": False, "type": "", "size": item.size}
            elif item.name.endswith(".sdr"):
                yield {"path": rel, "folder": True, "type": "sdr"}
            elif depth < MAX_DEPTH and item.name not in SKIP_FOLDERS:
                yield from self._walk(item, rel + "/", depth + 1)

    # ---------------------------------------------------------------- actions
    def run(self, action: str, params: dict, on_event: Callable[[dict], None] | None = None) -> dict:
        with self.lock:
            # pull-files runs once per batch of books, right after list-books:
            # no need to look for the Kindle and list its folders every time.
            if action != "pull-files" or not self.device:
                self._connect()
                self.folders.clear()
            if action == "status":
                self._documents()
                return {"ok": True}
            if action == "pull-db":
                return self._pull_db(params["Dest"])
            if action == "list-books":
                return {"ok": True, "items": list(self._walk(self._documents()))}
            if action == "pull-file":
                path = self._copy_document(params["Path"], params["Dest"])
                return {"ok": True, "name": path.name, "path": str(path)}
            if action == "pull-files":
                return self._pull_files(params["ListFile"], params["Dest"], on_event)
            raise ValueError(action)

    def _pull_db(self, dest) -> dict:
        self._documents()                         # says so if the Kindle is locked
        folder = ROOT
        for name in ("system", "ksdk", ".annotations"):
            found = self._child(folder, name, True)
            if not found:
                raise LibmtpError(f"Annotation folder not found (missing '{name}').")
            folder = found
        databases = [i for account in self._items(folder)
                     if account.folder and account.name.startswith("amzn1.account")
                     for i in self._items(account)
                     if not i.folder and i.name.startswith("ksdk_annotation")]
        if not databases:
            raise LibmtpError("No ksdk_annotation database found on the Kindle.")
        return {"ok": True, "files": [{"name": self._copy(i, dest).name} for i in databases]}

    def _pull_files(self, listfile, dest, on_event) -> dict:
        for rel in Path(listfile).read_text(encoding="utf-8").splitlines():
            if not rel.strip():
                continue
            try:
                event = {"path": str(self._copy_document(rel, dest))}
            except (LibmtpError, OSError) as exc:
                event = {"error": str(exc)}
            on_event({"event": "file", "rel": rel, **event})
        return {"ok": True}


_kindle: Kindle | None = None
_loading = threading.Lock()


def kindle() -> Kindle | None:
    """The one Kindle connection of this process, or None without libmtp."""
    global _kindle
    with _loading:
        if _kindle is None:
            lib = load()
            _kindle = Kindle(lib) if lib else None
        return _kindle


def run(action: str, params: dict, on_event: Callable[[dict], None] | None = None) -> dict:
    device = kindle()
    if device is None:
        raise LibmtpError("Reading the Kindle directly needs libmtp. Install it (macOS: "
                          "brew install libmtp; Debian/Ubuntu: apt install libmtp9), or copy "
                          "the files by hand and use offline mode.")
    return device.run(action, params, on_event)

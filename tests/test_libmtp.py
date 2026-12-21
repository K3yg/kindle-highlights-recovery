"""The macOS/Linux backend against a fake libmtp: python -m unittest -v"""
import ctypes
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from khr import device, libmtp

ASIN = "5IOZM7DCMSG9NZE79UY3F2RW3KNY6J0D"
ACCOUNT = "amzn1.account.TEST"
STORAGE = 0x10001


def tree():
    return {
        "documents": {
            "Alpha - Ann.kfx": f"xx{ASIN}".encode(),
            "Alpha - Ann.sdr": {"state.yjr": b"s"},
            "My Clippings.txt": b"old entries",
            "Downloads": {"Beta é - Bob.azw3": b"beta"},
            "dictionaries": {"Dict.kfx": b"d"},
        },
        "system": {"ksdk": {".annotations": {ACCOUNT: {
            "ksdk_annotation_v1.db": b"main", "ksdk_annotation_v1.db-wal": b"wal",
            "other.txt": b"no"}}}},
    }


class FakeLib:
    """Only what the backend may call, so any other libmtp function is an error."""

    def __init__(self, root):
        self.root, self.devices = root, [(libmtp.AMAZON, 1, 7)]
        self.opened = self.destroyed = self.listed = 0
        self.can_open, self.truncate = True, set()

    def LIBMTP_Detect_Raw_Devices(self, found, count):
        self.raw = (libmtp.RawDevice * max(1, len(self.devices)))()
        for raw, (vendor, bus, number) in zip(self.raw, self.devices):
            raw.device_entry.vendor_id, raw.bus_location, raw.devnum = vendor, bus, number
        found._obj.contents = self.raw[0]
        count._obj.value = len(self.devices)
        return 0 if self.devices else libmtp.NO_DEVICE

    def LIBMTP_Open_Raw_Device_Uncached(self, raw):
        self.opened += 1
        return 1234 if self.can_open else None

    def _index(self):
        """id -> (parent id, name, content), numbered in tree order."""
        index = {}

        def add(folder, parent):
            for name, content in folder.items():
                number = len(index) + 1
                index[number] = (parent, name, content)
                if isinstance(content, dict):
                    add(content, number)
        add(self.root, libmtp.ROOT.id)
        return index

    def LIBMTP_Get_Files_And_Folders(self, dev, storage, folder):
        self.kept, following = [], ctypes.POINTER(libmtp.File)()
        if folder != libmtp.ROOT.id and storage != STORAGE:
            return following                      # a Kindle refuses "any storage" here
        for number, (parent, name, content) in reversed(self._index().items()):
            if parent == folder:
                is_folder = isinstance(content, dict)
                entry = libmtp.File(item_id=number, storage_id=STORAGE, filename=name.encode(),
                                    filesize=0 if is_folder else len(content),
                                    filetype=libmtp.FOLDER if is_folder else 44, next=following)
                self.kept.append(entry)
                following = ctypes.pointer(entry)
        self.listed += len(self.kept)
        return following

    def LIBMTP_destroy_file_t(self, entry):
        self.destroyed += 1
        ctypes.memset(entry, 0, ctypes.sizeof(libmtp.File))    # freed: must not be read again

    def LIBMTP_Get_File_To_File(self, dev, number, path, callback, data):
        _, name, content = self._index()[number]
        Path(path.decode()).write_bytes(content[:-1] if name in self.truncate else content)
        return 0


class Backend(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.lib = FakeLib(tree())
        for patch in (mock.patch.object(libmtp, "_kindle", libmtp.Kindle(self.lib)),
                      mock.patch.object(sys, "platform", "darwin")):
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_whole_sync_uses_one_connection(self):
        device.status()
        db = device.pull_database(self.work)
        books = device.list_books()
        cache = device.identify(books, {ASIN}, self.work, log=lambda m: None)
        clippings = device.pull_clippings(self.work)

        self.assertEqual(self.lib.opened, 1)
        self.assertEqual(db.read_bytes(), b"main")
        self.assertEqual((self.work / "ksdk_annotation_v1.db-wal").read_bytes(), b"wal")
        self.assertFalse((self.work / "other.txt").exists())
        self.assertEqual({b.path: b.size for b in books},
                         {"Alpha - Ann.kfx": 34, "Downloads/Beta é - Bob.azw3": 4})
        self.assertEqual({b.name: b.asin for b in books if b.asin}, {"Alpha - Ann.kfx": ASIN})
        self.assertEqual(clippings.read_bytes(), b"old entries")
        beta = next(b for b in books if b.name.startswith("Beta"))
        self.assertEqual(device.pull_book(beta, cache, log=lambda m: None).read_bytes(), b"beta")
        self.assertEqual(self.lib.destroyed, self.lib.listed)      # nothing leaked

    def test_new_files_show_up_when_listing_again(self):
        device.list_books()
        self.lib.root["documents"]["New.kfx"] = b"new"
        self.assertIn("New.kfx", [b.path for b in device.list_books()])

    def test_locked_then_unlocked_keeps_the_connection(self):
        unlocked, self.lib.root = self.lib.root, {"FILE_SYSTEM_ACCESSIBILITY_FLAG": b""}
        with self.assertRaisesRegex(device.DeviceError, "Unlock"):
            device.pull_database(self.work)
        self.lib.root = unlocked
        self.assertTrue(device.connected())
        self.assertEqual(self.lib.opened, 1)

    def test_reopens_after_a_replug(self):
        device.status()
        self.lib.devices = []
        with self.assertRaisesRegex(device.DeviceError, "No Kindle found"):
            device.status()
        self.lib.devices = [(libmtp.AMAZON, 1, 8)]
        device.status()
        self.assertEqual(self.lib.opened, 2)

    def test_other_mtp_devices_are_never_opened(self):
        self.lib.devices = [(0x04E8, 1, 3)]
        self.assertFalse(device.connected())
        self.assertEqual(self.lib.opened, 0)

    def test_busy_kindle_says_what_to_do(self):
        self.lib.can_open = False
        with self.assertRaisesRegex(device.DeviceError, "Quit other programs"):
            device.status()

    def test_short_copy_is_an_error_and_leaves_no_file(self):
        self.lib.truncate = {"ksdk_annotation_v1.db", "Alpha - Ann.kfx"}
        with self.assertRaisesRegex(device.DeviceError, "got 3 of 4 bytes"):
            device.pull_database(self.work)
        book = next(b for b in device.list_books() if b.name.startswith("Alpha"))
        log = []
        self.assertIsNone(device.pull_book(book, device.Cache(self.work), log=log.append))
        self.assertEqual([p for p in self.work.rglob("*") if p.is_file()], [])


class WithoutLibmtp(unittest.TestCase):
    def test_says_how_to_install_it(self):
        with mock.patch.object(libmtp, "_kindle", None), \
                mock.patch.object(libmtp, "load", return_value=None), \
                mock.patch.object(sys, "platform", "darwin"):
            self.assertFalse(device.supported())
            with self.assertRaisesRegex(device.DeviceError, "brew install libmtp"):
                device.list_books()


if __name__ == "__main__":
    unittest.main()

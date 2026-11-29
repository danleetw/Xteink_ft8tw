"""Tests for tools/xteink_flash.py. A fake esptool stands in for the device."""

import hashlib
import json
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import xteink_flash as xf  # noqa: E402

SIZE = 16 * 1024 * 1024
MAC = "02:00:00:00:00:01"
KEY = "020000000001"

STOCK_TABLE = [
    ("nvs", 1, 2, 0x9000, 0x5000),
    ("otadata", 1, 0, 0xE000, 0x2000),
    ("app0", 0, 16, 0x10000, 0x770000),
    ("app1", 0, 17, 0x780000, 0x770000),
    ("spiffs", 1, 130, 0xEF0000, 0x100000),
]
NEW_TABLE = [
    ("nvs", 1, 2, 0x9000, 0x5000),
    ("otadata", 1, 0, 0xE000, 0x2000),
    ("app0", 0, 16, 0x10000, 0x640000),
    ("app1", 0, 17, 0x650000, 0x640000),
    ("spiffs", 1, 130, 0xC90000, 0x360000),
]


def table(entries):
    data = b"".join(
        struct.pack("<2sBBII16sI", b"\xaa\x50", t, s, o, n, name.encode(), 0) for name, t, s, o, n in entries
    )
    return data.ljust(0xC00, b"\xff")


def flash_image(app=b"stock application"):
    data = bytearray(b"\xff" * SIZE)
    data[0] = 0xE9
    data[0x8000:0x8C00] = table(STOCK_TABLE)
    body = b"\xe9" + app
    data[0x10000 : 0x10000 + len(body)] = body
    return bytes(data)


def app_image(app=b"CrossPoint new", size=0x2000):
    data = bytearray((b"\xe9" + b"\x00" * 31 + b"\x32\x54\xcd\xab" + app).ljust(size, b"\x00"))
    return bytes(data)


class FakeEsptool:
    def __init__(self, flash):
        self.flash = bytearray(flash)
        self.mac = MAC
        self.secure = "Secure Boot: Disabled\nFlash Encryption: Disabled\n"
        self.calls = []
        self.corrupt_read = False
        self.fail_write = False
        self.fail_verify = False
        self.image_ok = True
        self.image_chip = "ESP32-C3"

    def __call__(self, args):
        self.calls.append(list(args))
        command = next(a for a in args if a in xf.COMMANDS)
        rest = args[args.index(command) + 1 :]
        while rest and rest[0].startswith("--flash-"):
            rest = rest[2:]
        header = f"Chip type:          ESP32-C3 (QFN32) (revision v0.4)\nMAC:                {self.mac}\n"
        if command == "read-mac":
            return 0, header
        if command == "flash-id":
            return 0, header + "Detected flash size: 16MB\n"
        if command == "get-security-info":
            return 0, header + self.secure
        if command == "image-info":
            state = "valid" if self.image_ok else "invalid"
            return 0, f"Detected image type: {self.image_chip}\nChecksum: 0x0f ({state})\n"
        if command == "read-flash":
            offset, length, path = int(rest[0], 0), int(rest[1], 0), Path(rest[2])
            data = bytearray(self.flash[offset : offset + length])
            if self.corrupt_read and length == SIZE:
                data[0x20000] ^= 1
            path.write_bytes(data)
            return 0, "Read done\n"
        if command == "verify-flash":
            if self.fail_verify:
                return 2, "A fatal error occurred: port lost\n"
            offset, data = int(rest[0], 0), Path(rest[1]).read_bytes()
            if self.flash[offset : offset + len(data)] == data:
                return 0, "Verification successful (digest matched).\n"
            return 2, "Verification failed (digest mismatch).\n"
        if command == "write-flash":
            if self.fail_write:
                return 2, "A fatal error occurred\n"
            pairs = rest
            for offset, path in zip(pairs[::2], pairs[1::2]):
                data = Path(path).read_bytes()
                start = int(offset, 0)
                self.flash[start : start + len(data)] = data
            return 0, "Hash of data verified.\n"
        raise AssertionError(command)

    def writes(self):
        return [c for c in self.calls if "write-flash" in c]


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.root = self.dir / "backups"
        self.esp = FakeEsptool(flash_image())
        self.answers = []
        self.lines = []

    def run_tool(self, *argv, ports=("COM9",)):
        tool = xf.Tool(
            runner=self.esp,
            root=self.root,
            ask=lambda _prompt: self.answers.pop(0),
            say=self.lines.append,
            ports=lambda: list(ports),
        )
        return tool.main(list(argv))

    def output(self):
        return "\n".join(self.lines)

    def manifest(self):
        return json.loads((self.root / KEY / "manifest.json").read_text(encoding="utf-8"))

    def images(self, app=b"CrossPoint new", entries=NEW_TABLE, boot_size=0x4000, app_size=0x2000):
        folder = self.dir / "image"
        folder.mkdir(exist_ok=True)
        (folder / "bootloader.bin").write_bytes(b"\xe9" + b"b" * (boot_size - 1))
        (folder / "partitions.bin").write_bytes(table(entries))
        (folder / "boot_app0.bin").write_bytes(b"\x01\x00\x00\x00".ljust(0x2000, b"\xff"))
        (folder / "firmware.bin").write_bytes(app_image(app, app_size))
        return folder

    def source_backup(self, data=None, name="full.bin", sidecar=True):
        path = self.dir / name
        path.write_bytes(data if data is not None else flash_image())
        if sidecar:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            Path(f"{path}.sha256").write_text(f"{digest}  {name}\n", encoding="ascii")
        return path


class DeviceTests(Base):
    def test_security_enabled_stops(self):
        self.esp.secure = "Secure Boot: Enabled\nFlash Encryption: Disabled\n"
        self.assertEqual(self.run_tool("backup"), 1)
        self.assertFalse(any("read-flash" in c for c in self.esp.calls))

    def test_unknown_security_state_stops(self):
        self.esp.secure = ""
        self.assertEqual(self.run_tool("backup"), 1)

    def test_no_port_or_many_ports_stop(self):
        self.assertEqual(self.run_tool("backup", ports=()), 1)
        self.assertEqual(self.run_tool("backup", ports=("COM1", "COM2")), 1)
        self.assertEqual(self.esp.calls, [])

    def test_explicit_port_wins(self):
        self.assertEqual(self.run_tool("backup", "--port", "COM2", ports=("COM1", "COM2")), 0)
        self.assertTrue(all("COM2" in c for c in self.esp.calls))

    def test_unreadable_mac_stops(self):
        self.esp.mac = "??"
        self.assertEqual(self.run_tool("backup"), 1)


class BackupTests(Base):
    def test_stock_backup_is_recorded_as_original(self):
        self.assertEqual(self.run_tool("backup"), 0)
        entry = self.manifest()["backups"][0]
        self.assertEqual((entry["kind"], entry["source"], entry["verified_against_device"]), ("original", "device", True))
        self.assertFalse(entry["restore_tested"])
        self.assertEqual(entry["sha256"], hashlib.sha256(self.esp.flash).hexdigest())
        self.assertEqual(self.manifest()["mac"], MAC)

    def test_modified_firmware_is_not_original(self):
        self.esp.flash = bytearray(flash_image(b"CrossPoint reader"))
        self.assertEqual(self.run_tool("backup"), 0)
        self.assertEqual(self.manifest()["backups"][0]["kind"], "custom")
        self.assertEqual(self.run_tool("flash", str(self.images()), "--yes"), 1)

    def test_original_is_never_overwritten(self):
        self.run_tool("backup")
        first = self.manifest()["backups"][0]["file"]
        saved = (self.root / KEY / first).read_bytes()
        self.esp.flash[0x20000] = 0
        self.assertEqual(self.run_tool("backup"), 0)
        entries = self.manifest()["backups"]
        self.assertEqual(len(entries), 2)
        self.assertNotEqual(entries[1]["file"], first)
        self.assertEqual((self.root / KEY / first).read_bytes(), saved)

    def test_mismatch_leaves_no_record(self):
        self.esp.corrupt_read = True
        self.assertEqual(self.run_tool("backup"), 1)
        self.assertFalse((self.root / KEY / "manifest.json").exists())
        self.assertEqual(list((self.root / KEY).glob("*.bin")), [])

    def test_blank_flash_fails_structure_check(self):
        self.esp.flash = bytearray(b"\xff" * SIZE)
        self.assertEqual(self.run_tool("backup"), 1)

    def test_device_stays_in_bootloader_while_comparing(self):
        self.run_tool("backup")
        for call in self.esp.calls:
            self.assertIn("no-reset", call[: call.index(next(a for a in call if a in xf.COMMANDS))])


class ImportTests(Base):
    def test_import_records_unverified_original_and_keeps_source(self):
        source = self.source_backup()
        self.assertEqual(self.run_tool("import", str(source)), 0)
        entry = self.manifest()["backups"][0]
        self.assertEqual((entry["kind"], entry["source"], entry["verified_against_device"]), ("original", "import", False))
        self.assertTrue(source.exists())

    def test_sidecar_next_to_stem_is_accepted(self):
        source = self.source_backup()
        Path(f"{source}.sha256").rename(source.with_suffix(".sha256"))
        self.assertEqual(self.run_tool("import", str(source)), 0)

    def test_missing_or_wrong_checksum_is_refused(self):
        source = self.source_backup(sidecar=False)
        self.assertEqual(self.run_tool("import", str(source)), 1)
        Path(f"{source}.sha256").write_text("0" * 64, encoding="ascii")
        self.assertEqual(self.run_tool("import", str(source)), 1)

    def test_wrong_size_is_refused(self):
        self.assertEqual(self.run_tool("import", str(self.source_backup(flash_image()[:-1]))), 1)

    def test_other_mac_in_file_name_is_refused(self):
        source = self.source_backup(name="x3_0200000000ff_full.bin")
        self.assertEqual(self.run_tool("import", str(source)), 1)

    def test_missing_file_is_refused(self):
        self.assertEqual(self.run_tool("import", str(self.dir / "none.bin")), 1)

    def test_import_of_modified_dump_is_custom(self):
        source = self.source_backup(flash_image(b"CrossPoint"))
        self.assertEqual(self.run_tool("import", str(source)), 0)
        self.assertEqual(self.manifest()["backups"][0]["kind"], "custom")


class FlashTests(Base):
    def prepare(self):
        self.assertEqual(self.run_tool("backup"), 0)

    def test_without_backup_refuses(self):
        self.assertEqual(self.run_tool("flash", str(self.images()), "--yes"), 1)
        self.assertEqual(self.esp.writes(), [])

    def test_changed_or_missing_backup_refuses(self):
        self.prepare()
        path = self.root / KEY / self.manifest()["backups"][0]["file"]
        data = bytearray(path.read_bytes())
        data[100] ^= 1
        path.write_bytes(data)
        self.assertEqual(self.run_tool("flash", str(self.images()), "--yes"), 1)
        path.unlink()
        self.assertEqual(self.run_tool("flash", str(self.images()), "--yes"), 1)
        self.assertEqual(self.esp.writes(), [])

    def test_other_device_has_no_backup(self):
        self.prepare()
        self.esp.mac = "02:00:00:00:00:02"
        self.assertEqual(self.run_tool("flash", str(self.images()), "--yes"), 1)

    def test_writes_four_files_and_records(self):
        self.prepare()
        self.answers = ["YES"]
        self.assertEqual(self.run_tool("flash", str(self.images())), 0)
        write = self.esp.writes()[0]
        for offset in ("0x0", "0x8000", "0xe000", "0x10000"):
            self.assertIn(offset, write)
        self.assertEqual(write[write.index("--after") + 1], "no-reset")
        reset = self.esp.calls[-1]
        self.assertIn("read-mac", reset)
        self.assertEqual(reset[reset.index("--after") + 1], "hard-reset")
        record = self.manifest()["history"][-1]
        self.assertEqual((record["action"], record["result"]), ("flash", "ok"))
        self.assertEqual(len(record["files"]), 4)
        self.assertEqual(len(list((self.root / KEY).glob("nvs_*.bin"))), 1)

    def test_flash_settings_are_kept_explicitly(self):
        self.prepare()
        self.run_tool("flash", str(self.images()), "--yes")
        for call in self.esp.calls:
            if "write-flash" in call or "verify-flash" in call:
                self.assertEqual(call.count("keep"), 3, call)

    def test_settings_backup_uses_the_current_table(self):
        self.prepare()
        moved = [e if e[0] != "nvs" else ("nvs", 1, 2, 0x9000, 0x4000) for e in STOCK_TABLE]
        self.esp.flash[0x8000:0x8C00] = table(moved)
        self.run_tool("flash", str(self.images()), "--yes")
        self.assertEqual(next((self.root / KEY).glob("nvs_*.bin")).stat().st_size, 0x4000)

    def test_user_is_told_before_a_write(self):
        self.prepare()
        self.lines.clear()
        self.run_tool("flash", str(self.images()), "--yes")
        self.assertIn("不要拔線", self.output())
        self.lines.clear()
        self.run_tool("restore", "--yes")
        self.assertIn("不要拔線", self.output())

    def test_only_different_files_are_written(self):
        self.prepare()
        folder = self.images()
        self.run_tool("flash", str(folder), "--yes")
        (folder / "firmware.bin").write_bytes(app_image(b"newer"))
        self.assertEqual(self.run_tool("flash", str(folder), "--yes"), 0)
        write = self.esp.writes()[-1]
        self.assertIn("0x10000", write)
        self.assertNotIn("0x8000", write)

    def test_nothing_to_write(self):
        self.prepare()
        folder = self.images()
        self.run_tool("flash", str(folder), "--yes")
        self.assertEqual(self.run_tool("flash", str(folder)), 0)
        self.assertEqual(len(self.esp.writes()), 1)

    def test_no_confirmation_writes_nothing(self):
        self.prepare()
        self.answers = ["yes please"]
        self.assertEqual(self.run_tool("flash", str(self.images())), 1)
        self.assertEqual(self.esp.writes(), [])

    def test_missing_file_refuses(self):
        self.prepare()
        folder = self.images()
        (folder / "boot_app0.bin").unlink()
        self.assertEqual(self.run_tool("flash", str(folder), "--yes"), 1)

    def test_invalid_or_wrong_chip_image_refuses(self):
        self.prepare()
        self.esp.image_ok = False
        self.assertEqual(self.run_tool("flash", str(self.images()), "--yes"), 1)
        self.esp.image_ok, self.esp.image_chip = True, "ESP32-S3"
        self.assertEqual(self.run_tool("flash", str(self.images()), "--yes"), 1)
        self.assertEqual(self.esp.writes(), [])

    def test_bootloader_reaching_partition_table_refuses(self):
        self.prepare()
        self.assertEqual(self.run_tool("flash", str(self.images(boot_size=0x8001)), "--yes"), 1)

    def test_overlap_with_device_data_partition_refuses(self):
        self.prepare()
        self.esp.flash[0x8000:0x8C00] = table(STOCK_TABLE + [("keep", 1, 2, 0x11000, 0x1000)])
        self.assertEqual(self.run_tool("flash", str(self.images()), "--yes"), 1)

    def test_overlap_with_new_data_partition_refuses(self):
        self.prepare()
        entries = NEW_TABLE + [("keep", 1, 2, 0x11000, 0x1000)]
        self.assertEqual(self.run_tool("flash", str(self.images(entries=entries)), "--yes"), 1)

    def test_app_larger_than_slot_refuses(self):
        self.prepare()
        entries = [e if e[0] != "app0" else ("app0", 0, 16, 0x10000, 0x1000) for e in NEW_TABLE]
        self.assertEqual(self.run_tool("flash", str(self.images(entries=entries)), "--yes"), 1)

    def test_verify_error_is_not_treated_as_difference(self):
        self.prepare()
        self.esp.fail_verify = True
        self.assertEqual(self.run_tool("flash", str(self.images()), "--yes"), 1)
        self.assertEqual(self.esp.writes(), [])

    def test_failed_write_is_recorded(self):
        self.prepare()
        self.esp.fail_write = True
        self.assertEqual(self.run_tool("flash", str(self.images()), "--yes"), 1)
        self.assertEqual(self.manifest()["history"][-1]["result"], "failed")


class SafetyTests(Base):
    def prepare(self):
        self.assertEqual(self.run_tool("backup"), 0)

    def refused(self, folder):
        self.assertEqual(self.run_tool("flash", str(folder), "--yes"), 1)
        self.assertEqual(self.esp.writes(), [])

    def test_failed_write_never_reboots(self):
        self.prepare()
        self.esp.fail_write = True
        self.esp.calls.clear()
        self.run_tool("flash", str(self.images()), "--yes")
        for call in self.esp.calls:
            self.assertNotIn("hard-reset", call)

    def test_hex_text_is_refused_for_every_image(self):
        self.prepare()
        for name in ("bootloader.bin", "partitions.bin", "boot_app0.bin", "firmware.bin"):
            folder = self.images()
            (folder / name).write_bytes(b":020000040000FA\n:00000001FF\n".ljust(0x2000 if name == "boot_app0.bin" else 40, b"\n"))
            self.refused(folder)

    def test_image_content_is_checked(self):
        self.prepare()
        for name, data in (
            ("bootloader.bin", b"\x00" * 0x1000),
            ("firmware.bin", b"\x00" * 0x1000),
            ("firmware.bin", b"\xe9".ljust(0x1000, b"\x00")),  # a bootloader, e.g. a factory image
            ("boot_app0.bin", b"\x01" * 0x1000),
            ("partitions.bin", b"\x00" * 0xC00),
        ):
            folder = self.images()
            (folder / name).write_bytes(data)
            self.refused(folder)

    def test_dump_must_start_with_an_image(self):
        data = bytearray(flash_image())
        data[0], data[0x1000] = 0x3A, 0xE9
        self.assertEqual(self.run_tool("import", str(self.source_backup(bytes(data)))), 1)

    def test_unreadable_table_falls_back_to_the_backup(self):
        self.prepare()
        self.esp.flash[0x8000:0x8C00] = b"\xff" * 0xC00
        self.assertEqual(self.run_tool("flash", str(self.images()), "--yes"), 0)
        self.assertEqual(len(list((self.root / KEY).glob("nvs_*.bin"))), 1)

    def test_record_of_another_device_is_refused(self):
        self.prepare()
        other = "020000000002"
        (self.root / KEY).rename(self.root / other)
        self.esp.mac = "02:00:00:00:00:02"
        self.assertEqual(self.run_tool("restore", "--yes"), 1)
        self.assertEqual(self.esp.writes(), [])

    def test_backup_file_name_cannot_leave_the_folder(self):
        self.prepare()
        manifest = self.manifest()
        entry = manifest["backups"][0]
        outside = self.dir / "outside.bin"
        outside.write_bytes((self.root / KEY / entry["file"]).read_bytes())
        entry["file"] = str(outside)
        (self.root / KEY / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        self.assertEqual(self.run_tool("restore", "--yes"), 1)
        self.assertEqual(self.esp.writes(), [])

    def test_malformed_record_is_an_error_not_a_crash(self):
        self.prepare()
        (self.root / KEY / "manifest.json").write_text('{"mac": "02:00:00:00:00:01"}', encoding="utf-8")
        self.assertEqual(self.run_tool("restore", "--yes"), 1)

    def test_device_swapped_during_confirmation_is_refused(self):
        self.prepare()
        folder = self.images()

        def swap_device(_prompt):
            self.esp.mac = "02:00:00:00:00:02"
            return "YES"

        for argv in (("flash", str(folder)), ("restore",)):
            self.esp.mac = MAC
            tool = xf.Tool(self.esp, self.root, swap_device, self.lines.append, lambda: ["COM9"])
            self.assertEqual(tool.main(list(argv)), 1)
        self.assertEqual(self.esp.writes(), [])

    def test_relative_paths_reach_esptool_as_absolute(self):
        self.prepare()
        folder = self.images()
        previous = os.getcwd()
        os.chdir(self.dir)
        self.addCleanup(os.chdir, previous)
        self.assertEqual(self.run_tool("flash", folder.name, "--yes"), 0)
        write = self.esp.writes()[-1]
        self.assertTrue(all(Path(a).is_absolute() for a in write if a.endswith(".bin")))


class RunnerTests(unittest.TestCase):
    def test_esptool_does_not_load_from_the_current_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "esptool.py").write_text("print('planted')", encoding="utf-8")
            previous = os.getcwd()
            os.chdir(folder)
            try:
                _, output = xf.run_esptool(["version"])
            finally:
                os.chdir(previous)
        self.assertNotIn("planted", output)


class RestoreAndStatusTests(Base):
    def test_restore_writes_original_after_confirmation(self):
        self.run_tool("backup")
        original = bytes(self.esp.flash)
        self.run_tool("flash", str(self.images()), "--yes")
        self.answers = ["YES"]
        self.assertEqual(self.run_tool("restore"), 0)
        self.assertEqual(bytes(self.esp.flash), original)
        write = self.esp.writes()[-1]
        self.assertEqual(write.count("keep"), 3)
        self.assertEqual(self.manifest()["history"][-1]["action"], "restore")
        self.assertFalse(self.manifest()["backups"][0]["restore_tested"])

    def test_restore_needs_backup_and_confirmation(self):
        self.assertEqual(self.run_tool("restore", "--yes"), 1)
        self.run_tool("backup")
        self.answers = [""]
        self.assertEqual(self.run_tool("restore"), 1)
        self.assertEqual(self.esp.writes(), [])

    def test_confirm_restore_needs_a_restore_and_the_user(self):
        self.run_tool("backup")
        self.assertEqual(self.run_tool("confirm-restore"), 1)
        self.run_tool("restore", "--yes")
        self.answers = ["no"]
        self.assertEqual(self.run_tool("confirm-restore"), 1)
        self.answers = ["YES"]
        self.assertEqual(self.run_tool("confirm-restore"), 0)
        self.assertTrue(self.manifest()["backups"][0]["restore_tested"])

    def test_status_without_device_reports_missing_file(self):
        self.assertEqual(self.run_tool("status"), 0)
        self.run_tool("backup")
        (self.root / KEY / self.manifest()["backups"][0]["file"]).unlink()
        self.esp.calls.clear()
        self.lines.clear()
        self.assertEqual(self.run_tool("status"), 0)
        self.assertIn("遺失", self.output())
        self.assertEqual(self.esp.calls, [])


class HelperTests(unittest.TestCase):
    def test_usb_ports_keeps_only_espressif_serial_jtag(self):
        class Port:
            def __init__(self, device, vid, pid):
                self.device, self.vid, self.pid = device, vid, pid

        found = [Port("COM1", 0x303A, 0x1001), Port("COM2", 0x04E8, 0x6860), Port("COM3", None, None)]
        self.assertEqual(xf.usb_ports(lambda: found), ["COM1"])


if __name__ == "__main__":
    unittest.main()

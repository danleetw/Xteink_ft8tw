"""Back up, flash and restore an Xteink reader. Needs esptool 5 in this Python.

    flash.bat backup                 read the whole flash and record the device
    flash.bat import FILE            record a full backup made earlier (needs FILE.sha256)
    flash.bat flash FOLDER           write bootloader, partitions, boot_app0 and firmware
    flash.bat restore                write the original backup back
    flash.bat confirm-restore        record that a restored device booted correctly
    flash.bat status                 show devices, backups and history (no device needed)

Nothing is written without an intact original backup of the connected device.
Backups and records stay in backups/<mac>/. They hold personal data: never share them.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

COMMANDS = ("flash-id", "get-security-info", "image-info", "read-flash", "verify-flash", "write-flash", "read-mac")
# esp_app_desc_t of an application image; a bootloader or a factory image has none there.
APP_MAGIC_AT, APP_MAGIC = 0x20, bytes.fromhex("3254cdab")
USB_ID = (0x303A, 0x1001)
TABLE_AT, TABLE_BYTES = 0x8000, 0xC00
SECTOR = 0x1000
APP_AT, OTADATA_AT = 0x10000, 0xE000
# (file, offset, largest size; None: the app partition of the new table decides)
IMAGES = (
    ("bootloader.bin", 0x0, TABLE_AT),
    ("partitions.bin", TABLE_AT, SECTOR),
    ("boot_app0.bin", OTADATA_AT, 0x2000),
    ("firmware.bin", APP_AT, None),
)
APP, DATA, OTADATA, NVS = 0, 1, 0, 2
# Write and compare the files as they are, whatever ESPTOOL_F* says in the environment.
KEEP = ("--flash-mode", "keep", "--flash-freq", "keep", "--flash-size", "keep")
WAIT = "請不要拔線或按按鍵，整顆 flash 可能需要幾分鐘，期間畫面不會更新…"
# Present in the application of firmware known to be a replacement, not the factory one.
MODIFIED_MARKS = (b"CrossPoint",)


class ToolError(Exception):
    pass


def run_esptool(args):
    done = subprocess.run(
        [sys.executable, "-m", "esptool", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        # Never load modules or esptool settings from the folder the user stands in.
        cwd=Path(__file__).resolve().parent,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    return done.returncode, done.stdout.decode("utf-8", "replace")


def usb_ports(comports=None):
    if comports is None:
        from serial.tools.list_ports import comports
    return [port.device for port in comports() if (port.vid, port.pid) == USB_ID]


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def unused_path(folder, stem):
    path = folder / f"{stem}.bin"
    number = 2
    while path.exists():
        path = folder / f"{stem}_{number}.bin"
        number += 1
    return path


def check_image(path):
    """Refuses content that is not what its offset expects. esptool would also take Intel HEX
    text and write it wherever the text says, whatever offset was given."""
    data = path.read_bytes()
    name = path.name
    if data[:1] == b":":
        raise ToolError(f"{name} 是 Intel HEX 文字檔，拒絕寫入")
    if name in ("bootloader.bin", "firmware.bin") and data[0] != 0xE9:
        raise ToolError(f"{name} 不是映像檔")
    if name == "firmware.bin" and data[APP_MAGIC_AT : APP_MAGIC_AT + 4] != APP_MAGIC:
        raise ToolError(f"{name} 不是應用程式映像（不要使用 firmware.factory.bin）")
    if name == "partitions.bin" and data[:2] != b"\xaa\x50":
        raise ToolError(f"{name} 不是分區表")
    if name == "boot_app0.bin" and len(data) != 0x2000:
        raise ToolError(f"{name} 大小必須是 8192 bytes")


def partitions(data):
    """(name, type, subtype, offset, size) of a partition table."""
    found = []
    for at in range(0, min(len(data), TABLE_BYTES) - 31, 32):
        magic, kind, subtype, offset, size, name, _ = struct.unpack("<2sBBII16sI", data[at : at + 32])
        if magic != b"\xaa\x50":
            break
        found.append((name.split(b"\0")[0].decode("ascii", "replace"), kind, subtype, offset, size))
    return found


def inspect_dump(path, flash_size):
    """Checks the structure of a full flash dump and returns 'original' or 'custom'."""
    data = Path(path).read_bytes()
    if len(data) != flash_size:
        raise ToolError(f"備份大小 {len(data)} 與 flash 大小 {flash_size} 不同")
    if data[0] != 0xE9:
        raise ToolError("找不到開機程式，這不是完整的 flash 備份")
    apps = [p for p in partitions(data[TABLE_AT : TABLE_AT + TABLE_BYTES]) if p[1] == APP]
    if not any(offset < len(data) and data[offset] == 0xE9 for _, _, _, offset, _ in apps):
        raise ToolError("分區表或應用程式無法辨識")
    modified = any(mark in data[offset : offset + size] for _, _, _, offset, size in apps for mark in MODIFIED_MARKS)
    return "custom" if modified else "original"


class Device:
    def __init__(self, tool, port):
        self.tool = tool
        self.port = port
        identity = self.esptool("flash-id")
        security = self.esptool("get-security-info")
        mac = re.search(r"^MAC:\s+((?:[0-9a-f]{2}:){5}[0-9a-f]{2})\s*$", identity, re.I | re.M)
        chip = re.search(r"^Chip type:\s+(ESP32(?:-[A-Z]\d+)?)(.*)$", identity, re.M)
        size = re.search(r"Detected flash size:\s+(\d+)MB", identity)
        if not (mac and chip and size):
            raise ToolError("讀不到裝置的 MAC、晶片型號或 flash 大小")
        self.mac = mac.group(1).lower()
        self.key = self.mac.replace(":", "")
        self.chip = chip.group(1)
        self.description = (chip.group(1) + chip.group(2)).strip()
        self.flash_size = int(size.group(1)) * 1024 * 1024
        for feature in ("Secure Boot", "Flash Encryption"):
            if f"{feature}: Disabled" not in security:
                raise ToolError(f"無法確認 {feature} 為停用，停止（避免無法備份或裝置無法開機）")
        tool.say(f"裝置 {self.mac}，{self.description}，flash {size.group(1)}MB，埠 {port}")

    def esptool(self, command, *args, before=None, after="no-reset", check=True):
        line = ["--port", self.port]
        if before:
            line += ["--before", before]
        line += ["--after", after, command, *args]
        code, output = self.tool.runner(line)
        if check and code != 0:
            raise ToolError(f"esptool {command} 失敗：\n{output.strip()[-800:]}")
        return output

    def matches(self, offset, path):
        output = self.esptool("verify-flash", *KEEP, hex(offset), str(path), check=False)
        if "Verification successful" in output:
            return True
        if "Verification failed" in output:
            return False
        raise ToolError(f"無法比對裝置內容：\n{output.strip()[-800:]}")


class Tool:
    def __init__(self, runner=run_esptool, root=None, ask=input, say=print, ports=usb_ports):
        self.runner = runner
        self.root = Path(root) if root else Path(__file__).resolve().parent.parent / "backups"
        self.ask = ask
        self.say = say
        self.ports = ports

    # Records

    def manifest_path(self, key):
        return self.root / key / "manifest.json"

    def load(self, key):
        path = self.manifest_path(key)
        if not path.exists():
            return None
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
            names = [entry["file"] for entry in manifest["backups"]]
            owner = manifest["mac"].replace(":", "")
            valid = isinstance(manifest["history"], list) and all(name == Path(name).name for name in names)
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise ToolError(f"紀錄檔損壞：{path}（{error!r}）") from error
        if not valid or owner != key:
            raise ToolError(f"紀錄檔內容不屬於這個資料夾或格式錯誤：{path}")
        return manifest

    def save(self, manifest):
        path = self.manifest_path(manifest["mac"].replace(":", ""))
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, path)

    def record_of(self, device):
        manifest = self.load(device.key) or {"mac": device.mac, "backups": [], "history": []}
        manifest.update(chip=device.description, flash_size=device.flash_size, security="disabled")
        return manifest

    def backup_problem(self, key, entry):
        path = self.root / key / entry["file"]
        if not path.is_file():
            return "檔案遺失"
        if path.stat().st_size != entry["size"] or sha256_of(path) != entry["sha256"]:
            return "內容與紀錄不符"
        return None

    def original_backup(self, device, manifest):
        reasons = []
        for entry in manifest["backups"]:
            if entry["kind"] != "original":
                continue
            problem = self.backup_problem(device.key, entry)
            if not problem and entry["size"] != device.flash_size:
                problem = "大小與裝置不符"
            if not problem and not (entry["verified_against_device"] or entry["source"] == "import"):
                problem = "尚未驗證"
            if not problem:
                return entry
            reasons.append(f"{entry['file']}：{problem}")
        detail = "；".join(reasons) or "沒有原廠備份紀錄"
        raise ToolError(f"沒有可用的原廠備份（{detail}）。先執行 backup 或 import。")

    def add_backup(self, manifest, path, kind, source, verified):
        manifest["backups"].append(
            {
                "file": path.name,
                "sha256": sha256_of(path),
                "size": path.stat().st_size,
                "created": now(),
                "kind": kind,
                "source": source,
                "verified_against_device": verified,
                "restore_tested": False,
            }
        )
        self.save(manifest)
        if kind == "custom":
            self.say("警告：內容含改裝韌體，這份備份不算原廠備份，不能用來通過刷機檢查。")
        else:
            self.say("沒有發現已知的改裝韌體，記為原廠備份（程式無法證明它一定是原廠）。")
        self.say(f"已記錄：{path}")
        self.say("備份含 Wi-Fi 等個人資料，請另外複製一份保存，不要分享或放進 git。")

    def backup_name(self, manifest, folder, kind):
        first = kind == "original" and not any(e["kind"] == "original" for e in manifest["backups"])
        return unused_path(folder, "original" if first else f"{kind}_{time.strftime('%Y%m%d_%H%M%S')}")

    def confirm(self, question, assume_yes):
        if assume_yes:
            return
        try:
            answer = self.ask(f"{question} 輸入 YES 繼續：")
        except EOFError:
            answer = ""
        if answer.strip() != "YES":
            raise ToolError("已取消，沒有寫入任何資料（裝置停在下載模式時，按電源鍵或重新插拔 USB 開機）")

    def connect(self, port):
        if not port:
            found = self.ports()
            if len(found) != 1:
                listed = "、".join(found) or "無"
                raise ToolError(f"找到的 Xteink USB 序列埠：{listed}。請接上一台，或用 --port COMx 指定。")
            port = found[0]
        return Device(self, port)

    def still_connected(self, device):
        """The confirmation may take long: another device may sit on the port by now."""
        if Device(self, device.port).mac != device.mac:
            raise ToolError("確認期間裝置換了，沒有寫入任何資料")

    # Commands

    def backup(self, args):
        device = self.connect(args.port)
        manifest = self.record_of(device)
        folder = self.root / device.key
        folder.mkdir(parents=True, exist_ok=True)
        partial = folder / "backup.partial"
        try:
            self.say(f"讀出整顆 flash。{WAIT}")
            device.esptool("read-flash", "0x0", hex(device.flash_size), str(partial))
            self.say(f"與裝置內容比對。{WAIT}")
            if not device.matches(0, partial):
                raise ToolError("讀出的檔案與裝置內容不一致，請重新執行")
            kind = inspect_dump(partial, device.flash_size)
            path = self.backup_name(manifest, folder, kind)
            os.replace(partial, path)
        finally:
            partial.unlink(missing_ok=True)
        self.add_backup(manifest, path, kind, "device", True)
        self.say("裝置停在下載模式，請按電源鍵或重新插拔 USB 開機。")

    def import_(self, args):
        source = Path(args.file).resolve()
        if not source.is_file():
            raise ToolError(f"找不到檔案：{source}")
        sidecar = next((p for p in (Path(f"{source}.sha256"), source.with_suffix(".sha256")) if p.is_file()), None)
        if not sidecar:
            raise ToolError("缺少 SHA-256 檔（與備份同名的 .sha256）")
        expected = re.search(r"\b[0-9a-f]{64}\b", sidecar.read_text(encoding="utf-8", errors="replace").lower())
        if not expected or expected.group(0) != sha256_of(source):
            raise ToolError("備份檔與 SHA-256 檔不符")
        device = self.connect(args.port)
        others = set(re.findall(r"(?<![0-9a-f])[0-9a-f]{12}(?![0-9a-f])", source.name.lower())) - {device.key}
        if others:
            raise ToolError(f"檔名中的 MAC（{'、'.join(sorted(others))}）不是這台裝置")
        kind = inspect_dump(source, device.flash_size)
        manifest = self.record_of(device)
        folder = self.root / device.key
        folder.mkdir(parents=True, exist_ok=True)
        path = self.backup_name(manifest, folder, kind)
        shutil.copyfile(source, path)
        if sha256_of(path) != expected.group(0):
            path.unlink()
            raise ToolError("複製後的檔案不符，請檢查磁碟")
        self.say("匯入的備份沒有與裝置比對，程式也無法證明它來自這台裝置，請自行確認。")
        self.add_backup(manifest, path, kind, "import", False)

    def image_plan(self, device, folder, backup):
        """Checks the four images; returns [(offset, path, size)] and the device's table."""
        plan = []
        for name, offset, limit in IMAGES:
            path = folder / name
            if not path.is_file() or path.stat().st_size == 0:
                raise ToolError(f"映像資料夾缺少 {name}")
            size = path.stat().st_size
            if limit and size > limit:
                raise ToolError(f"{name} 太大（{size} bytes）")
            check_image(path)
            plan.append((offset, path, size))
        for name in ("bootloader.bin", "firmware.bin"):
            output = device.esptool("image-info", str(folder / name))
            if f"Detected image type: {device.chip}\n" not in output.replace("\r", ""):
                raise ToolError(f"{name} 不是 {device.chip} 的映像")
            if "(valid)" not in output or "(invalid" in output:
                raise ToolError(f"{name} 完整性檢查失敗")
        new = partitions((folder / "partitions.bin").read_bytes())
        slot = next((p for p in new if p[1] == APP and p[3] == APP_AT), None)
        if not slot or not any(p[1:4] == (DATA, OTADATA, OTADATA_AT) for p in new):
            raise ToolError("新分區表沒有預期的應用分區與啟動分區選擇")
        if (folder / "firmware.bin").stat().st_size > slot[4]:
            raise ToolError("firmware.bin 放不進新的應用分區")
        dump = self.root / device.key / "table.partial"
        try:
            device.esptool("read-flash", hex(TABLE_AT), hex(TABLE_BYTES), str(dump))
            current = partitions(dump.read_bytes())
        finally:
            dump.unlink(missing_ok=True)
        if not current:
            # An interrupted write may have left it blank: judge by the verified backup.
            self.say("裝置目前的分區表讀不到，改用原廠備份中的分區表檢查。")
            with open(backup, "rb") as stream:
                stream.seek(TABLE_AT)
                current = partitions(stream.read(TABLE_BYTES))
        if not current:
            raise ToolError("讀不到分區表")
        protected = [p for p in current + new if p[1] == DATA and p[2] != OTADATA]
        for offset, path, size in plan:
            end = offset + -(-size // SECTOR) * SECTOR
            for name, _, _, start, length in protected:
                if offset < start + length and start < end:
                    raise ToolError(f"{path.name} 會蓋到資料分區 {name}，拒絕寫入")
        return plan, current

    def flash(self, args):
        device = self.connect(args.port)
        manifest = self.record_of(device)
        backup = self.original_backup(device, manifest)
        self.say(f"原廠備份檢查通過：{backup['file']}")
        folder = Path(args.folder).resolve()
        plan, current = self.image_plan(device, folder, self.root / device.key / backup["file"])
        changed = [(offset, path) for offset, path, _ in plan if not device.matches(offset, path)]
        if not changed:
            self.say("裝置內容與映像相同，不需要寫入。按電源鍵或重新插拔 USB 開機。")
            return
        for offset, path in changed:
            self.say(f"  將寫入 {hex(offset):>8}  {path.name}  {sha256_of(path)}")
        self.confirm("開始刷機？", args.yes)
        self.still_connected(device)
        settings = self.root / device.key / f"nvs_{time.strftime('%Y%m%d_%H%M%S')}.bin"
        for _, kind, subtype, offset, size in current:
            if (kind, subtype) == (DATA, NVS):
                device.esptool("read-flash", hex(offset), hex(size), str(settings))
                break
        pairs = [part for offset, path in changed for part in (hex(offset), str(path))]
        record = {
            "time": now(),
            "action": "flash",
            "result": "failed",
            "files": {path.name: sha256_of(path) for _, path, _ in plan},
            "written": [hex(offset) for offset, _ in changed],
        }
        try:
            self.say(f"寫入中。{WAIT}")
            # no-reset: after a failure the device must not boot a half written flash.
            device.esptool("write-flash", *KEEP, *pairs)
            record["result"] = "ok"
        finally:
            manifest["history"].append(record)
            self.save(manifest)
            if record["result"] != "ok":
                self.say("寫入沒有完成：不要重開機，直接再執行同一個指令。")
        try:
            device.esptool("read-mac", after="hard-reset")
            self.say("刷機完成，資料已驗證，裝置自動重開。")
        except ToolError:
            self.say("刷機完成，資料已驗證。請按電源鍵或重新插拔 USB 開機。")

    def restore(self, args):
        device = self.connect(args.port)
        manifest = self.record_of(device)
        backup = self.original_backup(device, manifest)
        self.say(f"將把 {backup['file']} 寫回整顆 flash，目前的韌體與裝置設定會被覆蓋。")
        self.confirm("開始還原？", args.yes)
        self.still_connected(device)
        record = {"time": now(), "action": "restore", "result": "failed", "backup": backup["file"]}
        try:
            self.say(f"寫回中。{WAIT}")
            device.esptool("write-flash", *KEEP, "0x0", str(self.root / device.key / backup["file"]), before="no-reset")
            record["result"] = "ok"
        finally:
            manifest["history"].append(record)
            self.save(manifest)
            if record["result"] != "ok":
                self.say("寫入沒有完成：不要重開機，直接再執行同一個指令。")
        self.say("還原寫入完成。重新插拔 USB 或按電源鍵開機。")
        self.say("確認原廠畫面、開書與按鍵正常後，執行 confirm-restore 記錄。")

    def confirm_restore(self, args):
        keys = sorted(p.parent.name for p in self.root.glob("*/manifest.json"))
        if args.mac:
            keys = [k for k in keys if k == args.mac.replace(":", "").lower()]
        if len(keys) != 1:
            raise ToolError("請用 --mac 指定一台有紀錄的裝置")
        manifest = self.load(keys[0])
        done = [h for h in manifest["history"] if h["action"] == "restore" and h["result"] == "ok"]
        if not done:
            raise ToolError("沒有成功的還原紀錄")
        self.confirm("還原後的裝置已開機，原廠畫面、開書與按鍵都正常？", False)
        for entry in manifest["backups"]:
            if entry["file"] == done[-1]["backup"]:
                entry["restore_tested"] = True
        self.save(manifest)
        self.say("已記錄：這份備份實際還原過。")

    def status(self, _args):
        keys = sorted(p.parent.name for p in self.root.glob("*/manifest.json"))
        if not keys:
            self.say("還沒有任何紀錄。")
        for key in keys:
            manifest = self.load(key)
            self.say(f"裝置 {manifest['mac']}（{manifest.get('chip', '?')}）")
            for entry in manifest["backups"]:
                source = "已與裝置比對" if entry["verified_against_device"] else "匯入、未與裝置比對"
                kind = "原廠" if entry["kind"] == "original" else "非原廠"
                tested = "已實際還原過" if entry["restore_tested"] else "未實際還原過"
                state = self.backup_problem(key, entry) or "完好"
                self.say(f"  備份 {entry['file']}｜{kind}｜{source}｜{tested}｜檔案{state}｜{entry['created']}")
            for item in manifest["history"]:
                self.say(f"  紀錄 {item['time']} {item['action']} {item['result']}")

    def main(self, argv):
        parser = argparse.ArgumentParser(prog="flash.bat", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
        commands = parser.add_subparsers(dest="command", required=True)

        def add(name, handler, port=True):
            sub = commands.add_parser(name)
            sub.set_defaults(handler=handler)
            if port:
                sub.add_argument("--port", help="序列埠，例如 COM11；只接一台時可省略")
            return sub

        add("backup", self.backup)
        add("import", self.import_).add_argument("file")
        flash = add("flash", self.flash)
        flash.add_argument("folder")
        flash.add_argument("--yes", action="store_true", help="不詢問")
        add("restore", self.restore).add_argument("--yes", action="store_true", help="不詢問")
        add("confirm-restore", self.confirm_restore, port=False).add_argument("--mac")
        add("status", self.status, port=False)
        args = parser.parse_args(argv)
        try:
            args.handler(args)
        except (ToolError, OSError) as error:
            self.say(f"錯誤：{error}")
            return 1
        except KeyboardInterrupt:
            self.say("已中斷。若正在寫入，不要重開機，直接再執行同一個指令。")
            return 1
        return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    try:
        import esptool  # noqa: F401
        import serial  # noqa: F401
    except ImportError:
        sys.exit(f'需要 esptool 5："{sys.executable}" -m pip install "esptool>=5"')
    sys.exit(Tool().main(sys.argv[1:]))

"""Fixtures: a whole fake world (home, system root, /proc) under tmp_path.

No test may touch a real prefix: every path the program looks at comes from an
Env whose home, root and proc point into tmp_path, and the fake prefix's z:
drive points at the fake root, never at /.
"""

import hashlib
import importlib.util
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("wow_tts_fix", str(ROOT / "wow-tts-fix.py"))
wtf = importlib.util.module_from_spec(_spec)
sys.modules["wow_tts_fix"] = wtf  # dataclasses look the module up by name
_spec.loader.exec_module(wtf)

FAKE_DLL = b"MZ fake sapifix dll for tests"
FAKE_DLL_SHA256 = hashlib.sha256(FAKE_DLL).hexdigest()


def reg_escape(s):
    return s.replace("\\", "\\\\").replace('"', '\\"')


def reg_key(name, values, stamp="1797533918"):
    lines = ["[%s] %s" % (reg_escape(name), stamp), "#time=1dd8e58a045f8d8"]
    for k, v in values.items():
        k = "@" if k == "@" else '"%s"' % reg_escape(k)
        lines.append('%s="%s"' % (k, reg_escape(v)) if isinstance(v, str) else "%s=%s" % (k, v[0]))
    return "\n".join(lines) + "\n\n"


SAPIFIX_VOICE = "{FE430F78-ED03-4645-8FF9-11E560BC9D08}"
SAPIFIX_STREAM = "{F8BB12F6-862E-4F04-AB0C-CBF79AE522E2}"


def sapifix_reg_block():
    """The keys `regsvr32 sapifix.dll` (v1.4.0) writes."""
    parts = [reg_key(r"Software\Classes\CLSID\%s\TreatAs" % wtf.CLSID_SPVOICE, {"@": SAPIFIX_VOICE}),
             reg_key(r"Software\Classes\CLSID\%s\TreatAs" % wtf.CLSID_SPSTREAM, {"@": SAPIFIX_STREAM})]
    for c in (SAPIFIX_VOICE, SAPIFIX_STREAM):
        parts.append(reg_key(r"Software\Classes\CLSID\%s" % c, {"@": "SapiFix"}))
        parts.append(reg_key(r"Software\Classes\CLSID\%s\InprocServer32" % c,
                             {"@": r"C:\Program Files\SapiFix\sapifix.dll", "ThreadingModel": "Both"}))
    return "".join(parts)


def remove_sapifix_keys(text):
    """What `regsvr32 /u sapifix.dll` takes away: the SapiFix keys, blank-line separated like Wine writes them."""
    blocks = text.split("\n\n")
    keep = [b for b in blocks if not (b.startswith("[") and (
        "\\\\TreatAs]" in b.split("\n", 1)[0] or SAPIFIX_VOICE in b.split("\n", 1)[0]
        or SAPIFIX_STREAM in b.split("\n", 1)[0]))]
    return "\n\n".join(keep)


def system_reg(tokens=True, default="ProtonTTS_libritts-r_14", sapifix=True, wow_install=None):
    parts = ["WINE REGISTRY Version 2\n;; All keys relative to \\\\Machine\n\n#arch=win64\n\n"]
    # A hex value with continuation lines, as Wine writes them: the parser must skip it.
    parts.append(
        "[Software\\\\Microsoft\\\\Shared Tools\\\\MSInfo] 1784681205\n"
        '"SymbolicLinkValue"=hex(6):5c,00,52,00,65,00,\\\n  67,00,69,00\n"After"="x"\n\n'
    )
    for base in (r"Software\Microsoft\Speech\Voices", r"Software\Microsoft\Speech_OneCore\Voices"):
        values = {}
        if default:
            values["DefaultDefaultTokenId"] = "HKEY_LOCAL_MACHINE\\%s\\Tokens\\%s" % (base, default)
        parts.append(reg_key(base, values))
        if tokens:
            for n in (14, 3):
                name = "ProtonTTS_libritts-r_%d" % n
                parts.append(reg_key(base + "\\Tokens\\" + name,
                                     {"@": "Proton Voice - English (United States) - libritts-r %d" % n}))
                parts.append(reg_key(base + "\\Tokens\\" + name + "\\Attributes", {"Gender": "Female"}))
    parts.append(reg_key(r"Software\Classes\CLSID\%s" % wtf.CLSID_SPVOICE, {"@": "SpVoice"}))
    parts.append(reg_key(r"Software\Classes\CLSID\%s" % wtf.CLSID_SPSTREAM, {"@": "SpStream"}))
    if sapifix:
        parts.append(sapifix_reg_block())
    if wow_install:
        parts.append(reg_key(r"Software\Wow6432Node\Blizzard Entertainment\World of Warcraft",
                             {"InstallPath": wow_install}))
    return "".join(parts)


class World:
    """A fake computer: Faugus, a Proton, a Faugus/umu prefix with WoW, an empty /proc."""

    def __init__(self, base: Path):
        self.base = base
        self.home = base / "home" / "user"
        self.root = base / "root"
        self.proc = base / "proc"
        for d in (self.home, self.root, self.proc):
            d.mkdir(parents=True)
        self.env = wtf.Env(home=self.home, environ={"LANG": "en_US.UTF-8"}, root=self.root, proc=self.proc,
                           own_pid=1)
        self.faugus_data = self.home / ".local/share/faugus-launcher"
        self.faugus_config = self.home / ".config/faugus-launcher"
        self.prefix = self.home / "Faugus" / "battlenet"
        self.proton = self.home / ".local/share/Steam/compatibilitytools.d/Proton-CachyOS Latest"

    # -- pieces

    def write(self, path: Path, data, mode="w"):
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes):
            path.write_bytes(data)
        else:
            path.write_text(data, encoding="utf-8")
        return path

    def add_faugus(self, games=None, config=None, version="2.6.5", flatpak=False):
        import json

        if flatpak:
            data = self.home / ".var/app" / wtf.FAUGUS_FLATPAK_ID / "data/faugus-launcher"
            conf = self.home / ".var/app" / wtf.FAUGUS_FLATPAK_ID / "config/faugus-launcher"
            src = self.root / "var/lib/flatpak/app" / wtf.FAUGUS_FLATPAK_ID / \
                "current/active/files/lib/python3.12/site-packages/faugus/launcher.py"
        else:
            data, conf = self.faugus_data, self.faugus_config
            src = self.root / "usr/lib/python3.14/site-packages/faugus/launcher.py"
        if games is None:
            games = [{
                "gameid": "battlenet", "title": "Battle.net",
                "path": str(self.prefix / "drive_c/Program Files (x86)/Battle.net/Battle.net.exe"),
                "prefix": "~/Faugus/battlenet", "runner": "Proton-CachyOS Latest",
                "launch_arguments": "WINE_SIMULATE_WRITECOPY=1",
            }]
        if config is None:
            config = {"default-prefix": str(self.home / "Faugus"), "default-runner": "Proton-CachyOS Latest"}
        self.write(data / "games.json", json.dumps(games))
        self.write(conf / "config.json", json.dumps(config))
        for f in wtf.VOICE_FILES:
            self.write(data / "voices" / f, b"model")
        if version:
            self.write(src, 'import os\n\nVERSION = "%s"\n' % version)
        return data

    def add_proton(self, path=None, tts=True, version="1797453517 cachyos-11.0-20261204-slr"):
        path = path or self.proton
        self.write(path / "proton", "#!/usr/bin/env python3\n")
        self.write(path / "version", version + "\n")
        self.write(path / "files/lib/wine/x86_64-windows/ntdll.dll", b"x")
        if tts:
            self.write(path / "files/lib/wine/x86_64-unix/protontts.so", b"x")
            self.write(path / "files/lib/wine/x86_64-windows/protontts.dll", b"x")
        # A protontts.dll under share/default_pfx alone must not count.
        self.write(path / "files/share/default_pfx/drive_c/windows/system32/protontts.dll", b"x")
        return path

    def add_prefix(self, prefix=None, layout="umu", reg=None, wow=True, platform_tts='SET winePlatformTTS "1"\r\n',
                   dll=FAKE_DLL, proton=None):
        prefix = prefix or self.prefix
        prefix.mkdir(parents=True, exist_ok=True)
        if layout == "umu":
            os.symlink(".", str(prefix / "pfx"))
            wp = prefix
        elif layout == "steam":
            wp = prefix / "pfx"
            wp.mkdir()
        else:  # wine
            wp = prefix
        if layout in ("umu", "steam"):
            self.write(prefix / "version", "11.0-100\n")
            fonts = str(proton or self.proton) + "/files/share/fonts/"
            self.write(prefix / "config_info", "11.0-100\n%s\n%s/files/lib/\n" % (fonts, proton or self.proton))
        drive_c = wp / "drive_c"
        drive_c.mkdir(parents=True)
        dosdevices = wp / "dosdevices"
        dosdevices.mkdir()
        os.symlink("../drive_c", str(dosdevices / "c:"))
        os.symlink(str(self.root), str(dosdevices / "z:"))  # the fake root, never the real /
        os.symlink("/dev/sdz", str(dosdevices / "d::"))  # a raw device link: must be ignored
        self.write(drive_c / "Program Files (x86)/Battle.net/Battle.net.exe", b"x")
        if wow:
            flavor = drive_c / "Program Files (x86)/World of Warcraft/_retail_"
            self.write(flavor / "Wow.exe", b"x")
            self.write(flavor.parent / ".build.info", "x")
            if platform_tts is not None:
                self.write(flavor / "WTF/Config.wtf", 'SET Sound_MasterVolume "0.3"\r\n' + platform_tts)
            else:
                (flavor / "WTF").mkdir(parents=True)
        if dll is not None:
            self.write(drive_c / "Program Files/SapiFix/sapifix.dll", dll)
        self.write(wp / "system.reg", reg if reg is not None else system_reg())
        return wp

    def add_process(self, pid, comm, cmdline, environ=None, cwd=None):
        d = self.proc / str(pid)
        d.mkdir()
        (d / "comm").write_text(comm + "\n")
        (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in cmdline) + b"\0")
        if environ is not None:
            (d / "environ").write_bytes(b"\0".join(("%s=%s" % kv).encode() for kv in environ.items()) + b"\0")
        if cwd is not None:
            os.symlink(cwd, str(d / "cwd"))

    def standard(self):
        self.add_faugus()
        self.add_proton()
        return self.add_prefix()

    def snapshot(self):
        """Every file and link under the world, with content hash and mtime: to prove nothing was written."""
        out = {}
        for dirpath, dirnames, filenames in os.walk(str(self.base)):
            for n in dirnames + filenames:
                p = os.path.join(dirpath, n)
                st = os.lstat(p)
                if os.path.islink(p):
                    out[p] = ("link", os.readlink(p))
                elif os.path.isfile(p):
                    with open(p, "rb") as f:
                        out[p] = ("file", hashlib.sha256(f.read()).hexdigest(), st.st_mtime_ns)
                else:
                    out[p] = ("dir", st.st_mtime_ns)
        return out


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """No test may reach the network: downloads are always mocked."""

    def refuse(*args, **kwargs):
        raise AssertionError("network access in a test")

    monkeypatch.setattr(wtf, "fetch_url", refuse)
    monkeypatch.setattr(wtf.urllib.request, "urlopen", refuse)


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(wtf, "SAPIFIX_DLL_SHA256", FAKE_DLL_SHA256)
    monkeypatch.setattr(wtf, "LANG", "en")
    return World(tmp_path)

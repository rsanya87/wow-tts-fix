#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wow-tts-fix: good-quality World of Warcraft text-to-speech on Linux.

Automates docs/wow-tts-proton-setup-hu.pdf: Proton Voice Files, the default SAPI
voice, winePlatformTTS 1 and SapiFix. Python 3.8+, standard library only.

This version implements the read-only `check` command.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

VERSION = "0.1.0"

# The only tested setup (see CLAUDE.md / PLAN.md).
TESTED_FAUGUS_VERSION = "2.6.5"
MIN_FAUGUS_VERSION = (2, 6, 0)  # the guide's prerequisite: Proton Voice Files arrived here
TESTED_PROTON = "Proton-CachyOS (cachyos-11.0-20261204-slr)"

# SapiFix, pinned to the tested release.
SAPIFIX_VERSION = "1.4.0"
SAPIFIX_ZIP_URL = (
    "https://github.com/androosio/quest-to-speech-engine/releases/download/"
    "v1.4.0/QuestToSpeechVoices-Linux.zip"
)
SAPIFIX_ZIP_SHA256 = "02fcf8d522c181cfbe05897ee96b4171e8246b116a3a3acb8ac76510e2edb28d"
SAPIFIX_DLL_SHA256 = "7987a9e8714a7b7e73c09eb2efce6e99b0ac2127c2556fef2957dc4939364db5"
SAPIFIX_DLL_WIN = r"C:\Program Files\SapiFix\sapifix.dll"

# `regsvr32 sapifix.dll` points SAPI's own classes at SapiFix with TreatAs
# (seen in a registered prefix's system.reg, v1.4.0).
CLSID_SPVOICE = "{96749377-3391-11D2-9EE3-00C04F797396}"
CLSID_SPSTREAM = "{715D9C59-4442-11D2-9605-00C04F8EE628}"

# Faugus downloads these into <data>/voices (faugus/components.py).
VOICE_FILES = ("en_US-libritts_r-medium.onnx", "en_US-libritts_r-medium.onnx.json")
TOKEN_PREFIX = "ProtonTTS_"
TOKEN_MALE = "ProtonTTS_libritts-r_3"
TOKEN_FEMALE = "ProtonTTS_libritts-r_14"
VOICES_KEYS = (r"Software\Microsoft\Speech\Voices", r"Software\Microsoft\Speech_OneCore\Voices")
WOW_REG_KEYS = (
    r"Software\Wow6432Node\Blizzard Entertainment\World of Warcraft",
    r"Software\Blizzard Entertainment\World of Warcraft",
)

FAUGUS_FLATPAK_ID = "io.github.Faugus.faugus-launcher"
STEAM_FLATPAK_ID = "com.valvesoftware.Steam"
# Faugus runners that are not a Proton (faugus/runner.py).
NON_PROTON_RUNNERS = {
    "linux-native", "steam", "umu-steamrt4", "umu-sniper", "umu-soldier", "umu-scout", "umu-host",
}
UMU_DEFAULT_PROTON = "UMU-Latest"  # umu-launcher's default when PROTONPATH is empty

WOW_EXE_RE = re.compile(r"^wow[a-z0-9-]*\.exe$", re.IGNORECASE)
BATTLENET_EXE_RE = re.compile(r"^battle\.net.*\.exe$", re.IGNORECASE)
FLAVOR_RE = re.compile(r"^_[a-z0-9_]+_$", re.IGNORECASE)

OK, MISSING, IMPOSSIBLE, WARN = "ok", "missing", "impossible", "warn"
SEVERITY = {OK: 0, WARN: 0, MISSING: 1, IMPOSSIBLE: 2}
EXIT_INTERNAL = 3


# --------------------------------------------------------------------------- messages

LANG = "en"

MSG: Dict[str, Tuple[str, str]] = {
    "status.ok": ("OK", "OK"),
    "status.missing": ("MISSING", "HIÁNYZIK"),
    "status.impossible": ("NOT POSSIBLE", "NEM LEHETSÉGES"),
    "status.warn": ("WARNING", "FIGYELEM"),
    "action": ("What to do", "Teendő"),
    "header": ("wow-tts-fix {v}: check (read only, changes nothing)",
               "wow-tts-fix {v}: ellenőrzés (csak olvas, semmit nem módosít)"),
    "not_implemented": ("The '{cmd}' command is not implemented yet. Only 'check' works in this version.",
                        "A(z) „{cmd}” parancs még nincs kész. Ebben a verzióban csak a „check” működik."),
    "dry_run_only_apply": ("--dry-run only applies to apply and undo.",
                           "A --dry-run csak az apply és az undo mellett használható."),
    # Faugus
    "faugus.title": ("Faugus Launcher", "Faugus Launcher"),
    "faugus.found": ("Faugus Launcher {ver} ({kind}): {path}", "Faugus Launcher {ver} ({kind}): {path}"),
    "faugus.native": ("native", "natív"),
    "faugus.flatpak": ("Flatpak, not tested", "Flatpak, nem tesztelt"),
    "faugus.ver_unknown": ("(version unknown)", "(ismeretlen verzió)"),
    "faugus.untested_ver": ("Not tested with this version (tested: {t}).",
                            "Ezzel a verzióval nincs tesztelve (tesztelt: {t})."),
    "faugus.entries": ("{n} game entries, of them Battle.net/WoW: {w}",
                       "{n} játékbejegyzés, ebből Battle.net/WoW: {w}"),
    "faugus.bad_file": ("Could not read {path}: {err}", "Nem olvasható: {path}: {err}"),
    "faugus.too_old": ("Faugus {ver} is too old: Proton Voice Files need 2.6.0 or newer.",
                       "A Faugus {ver} túl régi: a Proton Voice Files 2.6.0-s vagy újabb verziót igényel."),
    "faugus.too_old.do": ("Update Faugus Launcher.", "Frissítsd a Faugus Launchert."),
    "faugus.none": ("Faugus Launcher was not found.", "Nem találtam Faugus Launchert."),
    "faugus.none.do": ("Install Faugus Launcher (2.6.0 or newer) and add Battle.net in it, or name the prefix with "
                       "--prefix (other launchers are not tested).",
                       "Telepítsd a Faugus Launchert (2.6.0 vagy újabb), és vedd fel benne a Battle.netet, vagy add "
                       "meg a prefixet a --prefix kapcsolóval (más launcherek nincsenek tesztelve)."),
    "faugus.manual": ("Faugus was not found; the --prefix given is used (not tested).",
                      "Faugust nem találtam; a megadott --prefix-et használom (nem tesztelt)."),
    # Targets
    "targets.none": ("No Battle.net/WoW prefix was found.", "Nem találtam Battle.net/WoW prefixet."),
    "targets.none.do": ("Add Battle.net in Faugus and install WoW with it, or name the prefix: --prefix DIR "
                        "(the folder with drive_c in it).",
                        "Vedd fel a Battle.netet a Faugusban, és telepítsd vele a WoW-ot, vagy add meg a prefixet: "
                        "--prefix MAPPA (amiben a drive_c van)."),
    "target.header": ("Prefix: {path}", "Prefix: {path}"),
    "target.src.entry": ("Faugus entry: \u201c{title}\u201d", "Faugus-bejegyzés: „{title}”"),
    "target.src.scan": ("found in the Faugus prefix folder (no game entry)",
                        "a Faugus prefixmappájában találtam (nincs hozzá játékbejegyzés)"),
    "target.src.manual": ("given with --prefix", "a --prefix kapcsolóval megadva"),
    "target.src.manual_entry": ("given with --prefix; Faugus entry: \u201c{title}\u201d",
                                "a --prefix kapcsolóval megadva; Faugus-bejegyzés: „{title}”"),
    "target.not_faugus": ("Not a Faugus prefix: this path is not tested.",
                          "Nem Faugus-prefix: ez az út nincs tesztelve."),
    # Prefix
    "prefix.title": ("Prefix and STEAM_COMPAT_DATA_PATH", "Prefix és STEAM_COMPAT_DATA_PATH"),
    "prefix.kind.umu": ("umu/Faugus layout (pfx -> . symlink)", "umu/Faugus elrendezés (pfx -> . symlink)"),
    "prefix.kind.steam": ("Steam compatdata layout (real pfx folder)", "Steam compatdata elrendezés (valódi pfx mappa)"),
    "prefix.compat": ("STEAM_COMPAT_DATA_PATH = {p}", "STEAM_COMPAT_DATA_PATH = {p}"),
    "prefix.wine": ("Wine prefix (system.reg) = {p}", "Wine-prefix (system.reg) = {p}"),
    "prefix.version": ("Prefix version (Proton): {v}", "Prefix-verzió (Proton): {v}"),
    "prefix.missing": ("The prefix folder does not exist: {p}", "A prefixmappa nem létezik: {p}"),
    "prefix.missing.do": ("Check the path, or let Faugus create the prefix by launching Battle.net once.",
                          "Ellenőrizd az útvonalat, vagy hozd létre a prefixet a Battle.net egyszeri "
                          "elindításával a Faugusból."),
    "prefix.uninit": ("The prefix has not been started yet (there is no system.reg).",
                      "A prefix még nem indult el (nincs system.reg)."),
    "prefix.uninit.do": ("Start Battle.net once from Faugus, then close it completely.",
                         "Indítsd el egyszer a Battle.netet a Faugusból, majd zárd be teljesen."),
    "prefix.wine_only": ("This is a plain Wine prefix, not a Proton one. Plain Wine has no protontts, so this "
                         "method does not work with it.",
                         "Ez sima Wine-prefix, nem Proton. A sima Wine-ban nincs protontts, ezért ez a módszer "
                         "vele nem működik."),
    "prefix.wine_only.do": ("Run Battle.net/WoW with Proton: in Faugus with the Proton-CachyOS runner.",
                            "Futtasd a Battle.netet/WoW-ot Protonnal: a Faugusban Proton-CachyOS runnerrel."),
    "prefix.unknown": ("Not a Wine/Proton prefix (no system.reg, no pfx): {p}",
                       "Ez nem Wine/Proton-prefix (nincs system.reg, sem pfx): {p}"),
    "prefix.unknown.do": ("Give the folder that has drive_c and system.reg in it (or its parent with pfx).",
                          "Azt a mappát add meg, amiben a drive_c és a system.reg van (vagy a pfx-et tartalmazó "
                          "szülőjét)."),
    "prefix.reg_bad": ("Could not read system.reg: {err}", "A system.reg nem olvasható: {err}"),
    # Proton
    "proton.title": ("Proton with Proton Voice (protontts)", "Proton Proton Voice-szal (protontts)"),
    "proton.src.arg": ("given with --proton", "a --proton kapcsolóval megadva"),
    "proton.src.faugus": ("the Faugus runner: \u201c{r}\u201d", "a Faugus runnere: „{r}”"),
    "proton.src.faugus_default": ("the Faugus runner: \u201cDefault\u201d = \u201c{r}\u201d",
                                  "a Faugus runnere: „Default” = „{r}”"),
    "proton.src.config_info": ("the Proton that last ran the prefix (config_info)",
                               "a prefixet legutóbb futtató Proton (config_info)"),
    "proton.found": ("{name} ({ver})", "{name} ({ver})"),
    "proton.tts_files": ("protontts: {files}", "protontts: {files}"),
    "proton.no_tts": ("This Proton has no protontts, so it cannot speak with Proton Voice: {p}",
                      "Ebben a Protonban nincs protontts, ezért Proton Voice-szal nem tud beszélni: {p}"),
    "proton.need": ("A Proton build with Proton Voice (protontts.* files) is needed. Tested: {t}. In Faugus, set "
                    "the game's runner to \u201cProton-CachyOS Latest\u201d.",
                    "Proton Voice-os (protontts.* fájlokat tartalmazó) Proton kell. Tesztelt: {t}. A Faugusban "
                    "állítsd a játék runnerét „Proton-CachyOS Latest”-re."),
    "proton.capable_list": ("Proton builds with protontts on this computer: {l}",
                            "Protontts-képes Proton ezen a gépen: {l}"),
    "proton.capable_none": ("No Proton with protontts was found on this computer.",
                            "Ezen a gépen nem találtam protontts-képes Protont."),
    "proton.not_proton": ("Not a Proton folder (there is no proton script in it): {p}",
                          "Ez nem Proton-mappa (nincs benne proton szkript): {p}"),
    "proton.runner_missing": ("The Faugus runner \u201c{r}\u201d is not installed (looked in: {where}).",
                              "A Faugus runnere („{r}”) nincs telepítve (itt kerestem: {where})."),
    "proton.runner_missing.do": ("Start the game once from Faugus (it downloads the runner), or choose an installed "
                                 "one, or give it with --proton DIR.",
                                 "Indítsd el egyszer a játékot a Faugusból (letölti a runnert), vagy válassz "
                                 "telepítettet, vagy add meg: --proton MAPPA."),
    "proton.runner_not_proton": ("The Faugus runner \u201c{r}\u201d is not a Proton.",
                                 "A Faugus runnere („{r}”) nem Proton."),
    "proton.unknown": ("Could not tell which Proton runs this prefix.",
                       "Nem derült ki, melyik Proton futtatja ezt a prefixet."),
    "proton.unknown.do": ("Give it with --proton DIR.", "Add meg: --proton MAPPA."),
    "proton.untested": ("Not the tested Proton build (tested: {t}).", "Nem a tesztelt Proton-build (tesztelt: {t})."),
    # Voices
    "voices.title": ("Proton Voice Files (voice model)", "Proton Voice Files (hangmodell)"),
    "voices.ok": ("{p}", "{p}"),
    "voices.missing": ("Missing from {p}: {files}", "Hiányzik innen: {p}: {files}"),
    "voices.missing.do": ("In Faugus, download the Proton Voice Files (in the TTS setting), or give the folder "
                          "with --voices DIR.",
                          "A Faugusban töltsd le a Proton Voice Files csomagot (a TTS-beállításnál), vagy add meg "
                          "a mappát: --voices MAPPA."),
    "voices.unknown": ("No voices folder is known (no Faugus).", "Nincs ismert hangmappa (nincs Faugus)."),
    "voices.env_note": ("Outside Faugus the launcher has to pass PROTON_VOICE_FILES={p} (not tested).",
                        "Faugus nélkül a launchernek kell átadnia: PROTON_VOICE_FILES={p} (nem tesztelt)."),
    # Tokens
    "tokens.title": ("Proton voices in the prefix (system.reg)", "Proton-hangok a prefixben (system.reg)"),
    "tokens.list": ("Tokens: {l}", "Tokenek: {l}"),
    "tokens.none": ("There is no ProtonTTS voice token in system.reg.", "A system.reg-ben nincs ProtonTTS-hangtoken."),
    "tokens.none.do": ("Download the Proton Voice Files in Faugus, start Battle.net/WoW once from Faugus, then "
                       "close it completely.",
                       "Töltsd le a Proton Voice Files csomagot a Faugusban, indítsd el egyszer a Battle.netet/"
                       "WoW-ot a Faugusból, majd zárd be teljesen."),
    "tokens.partial": ("Expected {a} and {b}; missing: {m}.", "A {a} és {b} kellene; hiányzik: {m}."),
    # Default voice
    "default.title": ("Default voice (DefaultDefaultTokenId)", "Alapértelmezett hang (DefaultDefaultTokenId)"),
    "default.line": ("{key}: {tok}", "{key}: {tok}"),
    "default.female": ("The female voice (libritts-r 14) is the default, as in the tested setup.",
                       "A női hang (libritts-r 14) az alapértelmezett, mint a kipróbált összeállításban."),
    "default.male": ("The male voice (libritts-r 3) is the default. That works; the tested setup uses the female "
                     "voice (14).",
                     "A férfi hang (libritts-r 3) az alapértelmezett. Ez is működik; a kipróbált összeállítás a "
                     "női hangot (14) használja."),
    "default.male.do": ("Only if you want the female voice: apply will switch it (with a backup).",
                        "Csak ha a női hangot szeretnéd: az apply átállítja (mentéssel)."),
    "default.other": ("The default voice is not a Proton voice.", "Az alapértelmezett hang nem Proton-hang."),
    "default.other.do": ("apply sets it to {t} (with a backup).", "Az apply beállítja erre: {t} (mentéssel)."),
    "default.unset": ("(not set)", "(nincs beállítva)"),
    "default.mixed": ("The two default voice entries differ.", "A két alapértelmezett-hang bejegyzés eltér."),
    # WoW
    "wow.title": ("World of Warcraft", "World of Warcraft"),
    "wow.none": ("World of Warcraft was not found in this prefix (also looked on its drives).",
                 "Ebben a prefixben nem találtam World of Warcraftot (a meghajtóit is átnéztem)."),
    "wow.none.do": ("Install WoW with Battle.net in this prefix, then start it once.",
                    "Telepítsd a WoW-ot a Battle.nettel ebbe a prefixbe, majd indítsd el egyszer."),
    "wow.root": ("Install folder: {p}", "Telepítési mappa: {p}"),
    "wow.no_flavors": ("No game folder (_retail_, _classic_, ...) in: {p}",
                       "Nincs játékmappa (_retail_, _classic_ stb.) itt: {p}"),
    "wow.no_flavors.do": ("Finish installing WoW in Battle.net.", "Fejezd be a WoW telepítését a Battle.netben."),
    "wow.flavor_title": ("winePlatformTTS in {f}", "winePlatformTTS: {f}"),
    "wow.on": ("SET winePlatformTTS \"1\" ({p})", "SET winePlatformTTS \"1\" ({p})"),
    "wow.off": ("winePlatformTTS is \"{v}\" ({p})", "A winePlatformTTS értéke \"{v}\" ({p})"),
    "wow.absent": ("There is no winePlatformTTS line in Config.wtf ({p}).",
                   "A Config.wtf-ben nincs winePlatformTTS sor ({p})."),
    "wow.nofile": ("There is no WTF/Config.wtf yet in {p}.", "Még nincs WTF/Config.wtf itt: {p}."),
    "wow.flag.do": ("In this WoW, type /console winePlatformTTS 1 in chat, quit and restart it; or apply writes it "
                    "(WoW closed). Without it WoW uses its robotic Vivox voices.",
                    "Ebben a WoW-ban írd a chatbe: /console winePlatformTTS 1, majd lépj ki és indítsd újra; vagy "
                    "az apply beírja (zárt WoW mellett). Enélkül a WoW a robotos Vivox-hangjait használja."),
    # SapiFix
    "sapifix.dll_title": ("SapiFix DLL (C:\\Program Files\\SapiFix)", "SapiFix DLL (C:\\Program Files\\SapiFix)"),
    "sapifix.dll_ok": ("sapifix.dll v{v} (SHA256 matches)", "sapifix.dll v{v} (SHA256 egyezik)"),
    "sapifix.dll_other": ("sapifix.dll is there, but it is not the tested v{v} (SHA256 {h}).",
                          "A sapifix.dll megvan, de nem a kipróbált v{v} (SHA256 {h})."),
    "sapifix.dll_other.do": ("apply can replace it with the tested v{v} (with a backup).",
                             "Az apply lecserélheti a kipróbált v{v}-ra (mentéssel)."),
    "sapifix.dll_missing": ("sapifix.dll is not in the prefix.", "A sapifix.dll nincs a prefixben."),
    "sapifix.dll_missing.do": ("apply downloads SapiFix v{v} (only the DLL; install.sh is never run) and copies it "
                               "into C:\\Program Files\\SapiFix. Without it the Proton voices are listed in WoW but "
                               "stay silent.",
                               "Az apply letölti a SapiFix v{v}-t (csak a DLL-t; az install.sh-t soha nem futtatja), "
                               "és bemásolja a C:\\Program Files\\SapiFix mappába. Enélkül a Proton-hangok "
                               "látszanak a WoW-ban, de némák."),
    "sapifix.reg_title": ("SapiFix registration (regsvr32)", "SapiFix-regisztráció (regsvr32)"),
    "sapifix.reg_line": ("{name} {clsid} -> TreatAs {treat} -> {server}",
                         "{name} {clsid} -> TreatAs {treat} -> {server}"),
    "sapifix.reg_none": ("SapiFix is not registered in this prefix.", "A SapiFix nincs regisztrálva ebben a prefixben."),
    "sapifix.reg_partial": ("SapiFix is only partly registered.", "A SapiFix csak részben van regisztrálva."),
    "sapifix.reg_nofile": ("Registered, but the registered DLL is missing: {p}",
                           "Regisztrálva van, de a regisztrált DLL hiányzik: {p}"),
    "sapifix.reg.do": ("apply registers it with regsvr32 through proton run (WoW and Battle.net closed). Without it "
                       "the voice is silent or says \u201cstart\u201d \u2026 \u201cend\u201d.",
                       "Az apply regisztrálja regsvr32-vel a proton run úton (zárt WoW és Battle.net mellett). "
                       "Enélkül a hang néma, vagy kimondja: „start” … „end”."),
    "none": ("(none)", "(nincs)"),
    # Processes
    "proc.title": ("Running programs in this prefix", "Futó programok ebben a prefixben"),
    "proc.none": ("Nothing is running in this prefix.", "Ebben a prefixben semmi nem fut."),
    "proc.line": ("{name} (PID {pid})", "{name} (PID {pid})"),
    "proc.running": ("While these run, apply and undo change nothing; system.reg may also be up to ~30 s behind "
                     "what is shown here.",
                     "Amíg ezek futnak, az apply és az undo semmit nem módosít; a system.reg is akár ~30 mp-cel "
                     "elmaradhat a fent mutatott állapottól."),
    "proc.running.do": ("Before apply, close WoW and Battle.net completely (also from the tray), then wait a few "
                        "seconds.",
                        "Az apply előtt zárd be teljesen a WoW-ot és a Battle.netet (a tálcáról is), majd várj pár "
                        "másodpercet."),
    "proc.unknown": ("{name} (PID {pid}): could not tell which prefix it belongs to",
                     "{name} (PID {pid}): nem derült ki, melyik prefixhez tartozik"),
    # Summary
    "summary.ok": ("Everything is set up.", "Minden be van állítva."),
    "summary.missing": ("Something is missing: see \u201cWhat to do\u201d above.",
                        "Valami hiányzik: lásd fent a „Teendő” sorokat."),
    "summary.impossible": ("This method cannot work here: see above why.",
                           "Ez a módszer itt nem működhet: fent látod, miért."),
    "error.internal": ("Internal error: {err}", "Belső hiba: {err}"),
}


def detect_lang(environ: Dict[str, str]) -> str:
    """Hungarian if LANG is hu_*, else English (CLAUDE.md)."""
    return "hu" if environ.get("LANG", "").lower().startswith("hu") else "en"


def t(msg_id: str, **kw: object) -> str:
    en, hu = MSG[msg_id]
    text = hu if LANG == "hu" else en
    return text.format(**kw) if kw else text


# --------------------------------------------------------------------------- environment


@dataclass
class Env:
    """Where the outside world is. Tests point every field at a fixture tree."""

    home: Path
    environ: Dict[str, str]
    root: Path = Path("/")
    proc: Path = Path("/proc")
    own_pid: int = 0

    @classmethod
    def from_os(cls) -> "Env":
        return cls(home=Path.home(), environ=dict(os.environ), own_pid=os.getpid())

    def xdg(self, var: str, default_rel: str) -> Path:
        value = self.environ.get(var, "")
        if value and os.path.isabs(value):
            return Path(value)
        return self.home / default_rel

    def sys_path(self, path: str) -> Path:
        return self.root / path.lstrip("/")

    def data_dirs(self) -> List[Path]:
        raw = self.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
        dirs = [self.sys_path(d) for d in raw.split(":") if d]
        for extra in ("/usr/local/share", "/usr/share"):
            p = self.sys_path(extra)
            if p not in dirs:
                dirs.append(p)
        return dirs

    def tilde(self, path: object) -> str:
        """A path for display, with the home folder as ~."""
        s = str(path)
        h = str(self.home)
        if s == h:
            return "~"
        if s.startswith(h + os.sep):
            return "~" + s[len(h):]
        return s


def expand(env: Env, value: str) -> str:
    """Like Faugus' expand_path: ~ and $VARS, against our Env."""
    if not value:
        return value
    if value == "~" or value.startswith("~/"):
        value = str(env.home) + value[1:]

    def var(m: "re.Match[str]") -> str:
        name = m.group(1) or m.group(2)
        if name == "HOME":
            return str(env.home)
        return env.environ.get(name, m.group(0))

    return re.sub(r"\$(?:\{(\w+)\}|(\w+))", var, value)


def realpath(p: Path) -> str:
    return os.path.realpath(str(p))


def read_text(path: Path, limit: Optional[int] = None) -> str:
    with open(str(path), "r", encoding="utf-8", errors="replace") as f:
        return f.read() if limit is None else f.read(limit)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ci_child(parent: Path, name: str) -> Optional[Path]:
    """parent/name, matched case-insensitively as Windows (and Wine) does."""
    exact = parent / name
    if os.path.lexists(str(exact)):
        return exact
    try:
        for entry in os.listdir(str(parent)):
            if entry.lower() == name.lower():
                return parent / entry
    except OSError:
        pass
    return None


def ci_resolve(base: Path, parts: Sequence[str]) -> Optional[Path]:
    cur = base
    for part in parts:
        nxt = ci_child(cur, part)
        if nxt is None:
            return None
        cur = nxt
    return cur


# --------------------------------------------------------------------------- registry


def _reg_unescape(s: str) -> str:
    out: List[str] = []
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            n = s[i + 1]
            if n == "x":
                m = re.match(r"[0-9a-fA-F]{1,4}", s[i + 2:])
                if m:
                    out.append(chr(int(m.group(0), 16)))
                    i += 2 + len(m.group(0))
                    continue
            out.append({"n": "\n", "r": "\r", "t": "\t", "0": "\0"}.get(n, n))
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _reg_quoted(s: str, start: int) -> Tuple[Optional[str], int]:
    """The quoted string at s[start] == '"': (unescaped text, index after the closing quote)."""
    i = start + 1
    while i < len(s):
        if s[i] == "\\":
            i += 2
            continue
        if s[i] == '"':
            return _reg_unescape(s[start + 1:i]), i + 1
        i += 1
    return None, len(s)


class Registry:
    """A read-only view of a Wine registry file (system.reg / user.reg).

    Keys and value names are case-insensitive. String values are unescaped; other
    types (dword:, hex:) are kept as their raw text.
    """

    def __init__(self) -> None:
        self._keys: Dict[str, Dict[str, str]] = {}
        self._names: Dict[str, str] = {}

    @classmethod
    def parse(cls, text: str) -> "Registry":
        reg = cls()
        current: Optional[Dict[str, str]] = None
        continued = False
        for line in text.splitlines():
            if continued:
                continued = line.endswith("\\")
                continue
            if not line or line[0] in "#;":
                continue
            if line[0] == "[":
                end = line.rfind("]")
                if end <= 0:
                    current = None
                    continue
                name = _reg_unescape(line[1:end])
                current = reg._keys.setdefault(name.lower(), {})
                reg._names.setdefault(name.lower(), name)
                continue
            if current is None:
                continue
            if line[0] == "@":
                vname, rest = "@", line[1:]
            elif line[0] == '"':
                vname_q, pos = _reg_quoted(line, 0)
                if vname_q is None:
                    continue
                vname, rest = vname_q, line[pos:]
            else:
                continue
            if not rest.startswith("="):
                continue
            rest = rest[1:]
            if rest.startswith("str(2):"):
                rest = rest[len("str(2):"):]
            if rest.startswith('"'):
                value, _ = _reg_quoted(rest, 0)
                current[vname.lower()] = value if value is not None else ""
            else:
                current[vname.lower()] = rest
                continued = rest.endswith("\\")
        return reg

    @classmethod
    def load(cls, path: Path) -> "Registry":
        return cls.parse(read_text(path))

    def has_key(self, key: str) -> bool:
        return key.lower() in self._keys

    def value(self, key: str, name: str = "@") -> Optional[str]:
        values = self._keys.get(key.lower())
        if values is None:
            return None
        return values.get(name.lower())

    def keys_under(self, key: str) -> Iterator[str]:
        """The key itself and every key below it (their original spelling)."""
        low = key.lower()
        for k in self._keys:
            if k == low or k.startswith(low + "\\"):
                yield self._names[k]

    def subkey_names(self, key: str) -> List[str]:
        low = key.lower() + "\\"
        out = []
        for k in self._keys:
            if k.startswith(low) and "\\" not in k[len(low):]:
                out.append(self._names[k][len(low):])
        return out


# --------------------------------------------------------------------------- prefix layout


@dataclass
class PrefixLayout:
    given: Path
    kind: str  # umu | steam | wine | uninit | missing | unknown
    compat_data: Optional[Path] = None  # STEAM_COMPAT_DATA_PATH
    wineprefix: Optional[Path] = None  # where system.reg is

    @property
    def is_proton(self) -> bool:
        return self.kind in ("umu", "steam")


def detect_layout(path: Path) -> PrefixLayout:
    """How a prefix is laid out, and the paths Proton needs for it.

    umu-launcher (umu_run.setup_pfx) puts a `pfx -> .` symlink into WINEPREFIX and
    passes STEAM_COMPAT_DATA_PATH=WINEPREFIX. Steam keeps compatdata/<id>/pfx as a
    real folder. Proton itself writes `version` and `config_info` into the compat
    data folder. A prefix with none of these is a plain Wine prefix.
    """
    p = path
    if not p.is_dir():
        return PrefixLayout(p, "missing")
    pfx = p / "pfx"
    if pfx.is_symlink():
        target = Path(realpath(pfx))
        if str(target) == realpath(p):
            if (p / "system.reg").is_file():
                return PrefixLayout(p, "umu", p, p)
            return PrefixLayout(p, "uninit", p, p)
        if (target / "system.reg").is_file():
            return PrefixLayout(p, "steam", p, pfx)
    elif pfx.is_dir():
        if (pfx / "system.reg").is_file():
            return PrefixLayout(p, "steam", p, pfx)
        return PrefixLayout(p, "uninit", p, pfx)
    if p.name == "pfx" and (p / "system.reg").is_file() and (
        (p.parent / "version").is_file() or (p.parent / "config_info").is_file()
    ):
        return PrefixLayout(p, "steam", p.parent, p)
    if (p / "system.reg").is_file():
        return PrefixLayout(p, "wine", None, p)
    if (p / "version").is_file() or (p / "config_info").is_file():
        return PrefixLayout(p, "uninit", p, p / "pfx")
    return PrefixLayout(p, "unknown")


def wineserver_dir_name(wineprefix: Path) -> Optional[str]:
    """Wine's server folder for a prefix: server-<st_dev hex>-<st_ino hex> (wineserver chdirs into it)."""
    try:
        st = os.stat(str(wineprefix))
    except OSError:
        return None
    return "server-%x-%x" % (st.st_dev, st.st_ino)


def win_to_linux(wineprefix: Path, winpath: str) -> Optional[Path]:
    """A Windows path in the prefix (C:\\...) as a Linux path, through dosdevices."""
    m = re.match(r"^([A-Za-z]):[\\/]*(.*)$", winpath.strip())
    if not m:
        return None
    letter, rest = m.group(1).lower(), m.group(2)
    drive = wineprefix / "dosdevices" / (letter + ":")
    drive_c = wineprefix / "drive_c"
    if letter == "c" and drive_c.is_dir() and (not drive.exists() or realpath(drive) == realpath(drive_c)):
        drive = drive_c  # the same folder, under the name people know
    elif not drive.exists():
        return None
    parts = [x for x in re.split(r"[\\/]+", rest) if x]
    return ci_resolve(drive, parts)


# --------------------------------------------------------------------------- Proton


@dataclass
class ProtonInfo:
    path: Path
    version: Optional[str]
    tts_files: List[Path]

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def tts_capable(self) -> bool:
        return bool(self.tts_files)


def inspect_proton(path: Path) -> Optional[ProtonInfo]:
    if not (path / "proton").is_file():
        return None
    version = None
    try:
        version = read_text(path / "version", 4096).strip() or None
    except OSError:
        pass
    tts: List[Path] = []
    for sub in ("files", "dist"):
        base = path / sub
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(str(base)):
            # share/ holds fonts and default_pfx (a copy of a prefix): not where Wine's libraries are.
            if dirpath == str(base):
                dirnames[:] = [d for d in dirnames if d != "share"]
            for fn in filenames:
                if fn.lower().startswith("protontts."):
                    tts.append(Path(dirpath) / fn)
    tts.sort()
    return ProtonInfo(path, version, tts)


def steam_roots(env: Env) -> List[Path]:
    candidates = [
        env.home / ".steam/root",
        env.home / ".steam/steam",
        env.home / ".local/share/Steam",
        env.home / ".var/app" / STEAM_FLATPAK_ID / ".local/share/Steam",
        env.home / ".var/app" / STEAM_FLATPAK_ID / "data/Steam",
        env.home / "snap/steam/common/.local/share/Steam",
    ]
    out, seen = [], set()
    for c in candidates:
        if c.is_dir():
            rp = realpath(c)
            if rp not in seen:
                seen.add(rp)
                out.append(c)
    return out


def steam_libraries(steam_root: Path) -> List[Path]:
    libs = [steam_root]
    vdf = steam_root / "steamapps" / "libraryfolders.vdf"
    try:
        text = read_text(vdf)
    except OSError:
        return libs
    for m in re.finditer(r'"path"\s+"((?:[^"\\]|\\.)*)"', text):
        p = Path(m.group(1).replace("\\\\", "\\"))
        if p not in libs:
            libs.append(p)
    return libs


def find_protons(env: Env) -> List[ProtonInfo]:
    dirs: List[Path] = []
    for root in steam_roots(env):
        dirs.append(root / "compatibilitytools.d")
    for d in env.data_dirs():
        dirs.append(d / "steam" / "compatibilitytools.d")
    candidates: List[Path] = []
    for d in dirs:
        try:
            candidates.extend(sorted(d.iterdir()))
        except OSError:
            pass
    for root in steam_roots(env):
        for lib in steam_libraries(root):
            common = lib / "steamapps" / "common"
            try:
                candidates.extend(sorted(c for c in common.iterdir() if c.name.lower().startswith("proton")))
            except OSError:
                pass
    out, seen = [], set()
    for c in candidates:
        rp = realpath(c)
        if rp in seen:
            continue
        seen.add(rp)
        info = inspect_proton(c)
        if info:
            out.append(info)
    return out


def proton_from_config_info(compat_data: Path) -> Optional[Path]:
    """The Proton that last set up the prefix: config_info's 2nd line is its fonts dir (proton script)."""
    try:
        lines = read_text(compat_data / "config_info", 65536).splitlines()
    except OSError:
        return None
    if len(lines) < 2:
        return None
    fonts = lines[1].strip().rstrip("/")
    for suffix in ("/files/share/fonts", "/dist/share/fonts"):
        if fonts.endswith(suffix):
            return Path(fonts[: -len(suffix)])
    return None


# --------------------------------------------------------------------------- Faugus


@dataclass
class FaugusInstall:
    kind: str  # native | flatpak
    data_dir: Path
    config_dir: Path
    version: Optional[str]
    games: List[dict]
    config: dict
    problems: List[str] = field(default_factory=list)

    @property
    def voices_dir(self) -> Path:
        return self.data_dir / "voices"

    def default_prefix(self, env: Env) -> Path:
        value = str(self.config.get("default-prefix", "")).strip('"')
        return Path(expand(env, value)) if value else env.home / "Faugus"


def _faugus_version(env: Env, kind: str) -> Optional[str]:
    if kind == "native":
        patterns = [
            (env.sys_path("/usr/lib"), "python3*/site-packages/faugus/launcher.py"),
            (env.sys_path("/usr/lib64"), "python3*/site-packages/faugus/launcher.py"),
            (env.sys_path("/usr/lib"), "python3/dist-packages/faugus/launcher.py"),
            (env.sys_path("/usr/local/lib"), "python3*/site-packages/faugus/launcher.py"),
            (env.home / ".local/lib", "python3*/site-packages/faugus/launcher.py"),
        ]
    else:
        tail = FAUGUS_FLATPAK_ID + "/current/active/files"
        patterns = [
            (env.sys_path("/var/lib/flatpak/app") / tail, "lib/python3*/site-packages/faugus/launcher.py"),
            (env.home / ".local/share/flatpak/app" / tail, "lib/python3*/site-packages/faugus/launcher.py"),
        ]
    for base, pattern in patterns:
        try:
            hits = sorted(base.glob(pattern))
        except OSError:
            continue
        for hit in hits:
            try:
                m = re.search(r'^VERSION\s*=\s*["\']([^"\']+)["\']', read_text(hit, 65536), re.MULTILINE)
            except OSError:
                continue
            if m:
                return m.group(1)
    return None


def _load_faugus_config(config_dir: Path, problems: List[str], env: Env) -> dict:
    cfg_json = config_dir / "config.json"
    if cfg_json.is_file():
        try:
            data = json.loads(read_text(cfg_json))
            if isinstance(data, dict):
                return data
        except (OSError, ValueError) as e:
            problems.append(t("faugus.bad_file", path=env.tilde(cfg_json), err=e))
    cfg_ini = config_dir / "config.ini"  # older Faugus versions: key=value lines
    if cfg_ini.is_file():
        try:
            out = {}
            for line in read_text(cfg_ini).splitlines():
                if "=" in line and not line.lstrip().startswith(("#", ";", "[")):
                    k, v = line.split("=", 1)
                    out[k.strip()] = v.strip()
            return out
        except OSError as e:
            problems.append(t("faugus.bad_file", path=env.tilde(cfg_ini), err=e))
    return {}


def _load_faugus_games(data_dir: Path, problems: List[str], env: Env) -> List[dict]:
    path = data_dir / "games.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(read_text(path))
    except (OSError, ValueError) as e:
        problems.append(t("faugus.bad_file", path=env.tilde(path), err=e))
        return []
    if not isinstance(data, list):
        problems.append(t("faugus.bad_file", path=env.tilde(path), err="not a list"))
        return []
    return [g for g in data if isinstance(g, dict)]


def discover_faugus(env: Env) -> List[FaugusInstall]:
    """Faugus' own paths (faugus/path_manager.py): XDG data/config, or the Flatpak's under ~/.var/app."""
    places = [
        ("native", env.xdg("XDG_DATA_HOME", ".local/share") / "faugus-launcher",
         env.xdg("XDG_CONFIG_HOME", ".config") / "faugus-launcher"),
        ("flatpak", env.home / ".var/app" / FAUGUS_FLATPAK_ID / "data/faugus-launcher",
         env.home / ".var/app" / FAUGUS_FLATPAK_ID / "config/faugus-launcher"),
    ]
    out = []
    for kind, data_dir, config_dir in places:
        if not (data_dir.is_dir() or config_dir.is_dir()):
            continue
        problems: List[str] = []
        out.append(FaugusInstall(
            kind=kind,
            data_dir=data_dir,
            config_dir=config_dir,
            version=_faugus_version(env, kind),
            games=_load_faugus_games(data_dir, problems, env),
            config=_load_faugus_config(config_dir, problems, env),
            problems=problems,
        ))
    return out


def is_wow_entry(entry: dict) -> bool:
    exe = re.split(r"[\\/]", str(entry.get("path", "")))[-1]
    if WOW_EXE_RE.match(exe) or BATTLENET_EXE_RE.match(exe) or exe.lower() == "world of warcraft launcher.exe":
        return True
    title = str(entry.get("title", ""))
    return bool(re.search(r"battle\.?net|warcraft|\bwow\b", title, re.IGNORECASE))


def has_blizzard_dirs(prefix: Path) -> bool:
    for wp in (prefix, prefix / "pfx"):
        pf = ci_resolve(wp, ["drive_c", "Program Files (x86)"])
        if pf and (ci_child(pf, "World of Warcraft") or ci_child(pf, "Battle.net")):
            return True
    return False


def faugus_compat_dirs(env: Env) -> List[Path]:
    """Where Faugus looks for a runner by name (path_manager.get_compatibilitytools_dirs)."""
    base = Path(env.environ["HOST_XDG_DATA_HOME"]) if env.environ.get("HOST_XDG_DATA_HOME") else (
        env.home / ".local/share")
    return [base / "Steam/compatibilitytools.d",
            env.home / ".var/app" / STEAM_FLATPAK_ID / ".local/share/Steam/compatibilitytools.d"]


@dataclass
class RunnerResolution:
    runner: str
    shown: str  # message for where it came from
    path: Optional[Path] = None
    not_proton: bool = False
    searched: List[Path] = field(default_factory=list)


def resolve_faugus_runner(env: Env, fi: FaugusInstall, runner: str) -> RunnerResolution:
    """A Faugus runner name as a Proton folder (core.resolve_game_runner / resolve_protonpath, runner.py)."""
    runner = (runner or "").strip()
    shown = t("proton.src.faugus", r=runner)
    if runner == "Default":
        runner = str(fi.config.get("default-runner", "")).strip('"').strip()
        shown = t("proton.src.faugus_default", r=runner)
    res = RunnerResolution(runner, shown)
    if runner.lower() in NON_PROTON_RUNNERS:
        res.not_proton = True
        return res
    if runner == "Proton-CachyOS (System)":
        for d in env.data_dirs():
            c = d / "steam/compatibilitytools.d/proton-cachyos-slr"
            res.searched.append(c)
            if c.is_dir():
                res.path = c
                return res
        return res
    name = runner or UMU_DEFAULT_PROTON
    if os.path.isabs(name):
        res.searched.append(Path(name))
        if Path(name).is_dir():
            res.path = Path(name)
        return res
    for d in faugus_compat_dirs(env):
        c = d / name
        res.searched.append(c)
        if c.is_dir():
            res.path = c
            return res
    return res


# --------------------------------------------------------------------------- targets


@dataclass
class Target:
    prefix: Path
    source: str  # entry | scan | manual | manual_entry
    faugus: Optional[FaugusInstall] = None
    entry: Optional[dict] = None


def select_targets(env: Env, faugus: List[FaugusInstall], manual_prefix: Optional[Path]) -> List[Target]:
    if manual_prefix is not None:
        want = realpath(manual_prefix)
        for fi in faugus:
            for e in fi.games:
                p = expand(env, str(e.get("prefix", "")))
                if p and want in (realpath(Path(p)), realpath(Path(p) / "pfx")):
                    return [Target(manual_prefix, "manual_entry", fi, e)]
        return [Target(manual_prefix, "manual", faugus[0] if faugus else None)]

    targets: List[Target] = []
    seen = set()

    def add(prefix: Path, source: str, fi: FaugusInstall, entry: Optional[dict]) -> None:
        rp = realpath(prefix)
        if rp in seen:
            return
        seen.add(rp)
        targets.append(Target(prefix, source, fi, entry))

    for fi in faugus:
        # WoW-looking entries first, then any entry whose prefix holds WoW or Battle.net.
        for e in sorted(fi.games, key=lambda g: not is_wow_entry(g)):
            p = expand(env, str(e.get("prefix", "")))
            if p and (is_wow_entry(e) or has_blizzard_dirs(Path(p))):
                add(Path(p), "entry", fi, e)
        base = fi.default_prefix(env)
        try:
            children = sorted(c for c in base.iterdir() if c.is_dir())
        except OSError:
            children = []
        for c in children:
            if has_blizzard_dirs(c):
                add(c, "scan", fi, None)
    return targets


# --------------------------------------------------------------------------- WoW


def is_flavor_dir(d: Path) -> bool:
    if not FLAVOR_RE.match(d.name) or not d.is_dir():
        return False
    try:
        names = os.listdir(str(d))
    except OSError:
        return False
    return any(WOW_EXE_RE.match(n) for n in names) or any(n.lower() == "wtf" for n in names)


def flavors_in(root: Path) -> List[Path]:
    try:
        return sorted((root / n for n in os.listdir(str(root)) if is_flavor_dir(root / n)), key=lambda p: p.name)
    except OSError:
        return []


def is_wow_root(d: Path) -> bool:
    if d.name.lower() == "world of warcraft" and d.is_dir():
        return True
    return (d / ".build.info").is_file() and bool(flavors_in(d))


def _scan_drive(drive: Path, skip: Sequence[str], budget: List[int], depth: int = 2) -> List[Path]:
    found: List[Path] = []
    level = [drive]
    for d_ in range(depth + 1):
        nxt: List[Path] = []
        for d in level:
            if budget[0] <= 0:
                return found
            budget[0] -= 1
            if is_wow_root(d):
                found.append(d)
                continue
            if d_ == depth:
                continue
            try:
                with os.scandir(str(d)) as it:
                    for e in it:
                        if e.is_dir(follow_symlinks=False) and os.path.join(str(d), e.name) not in skip:
                            nxt.append(Path(d) / e.name)
            except OSError:
                pass
        level = nxt
    return found


def find_wow_roots(env: Env, layout: PrefixLayout, reg: Optional[Registry]) -> List[Path]:
    """WoW install folders: the registry's InstallPath, the default place, and the prefix's drives."""
    wp = layout.wineprefix
    assert wp is not None
    roots: List[Path] = []
    if reg is not None:
        for key in WOW_REG_KEYS:
            for k in reg.keys_under(key):
                v = reg.value(k, "InstallPath")
                if not v:
                    continue
                p = win_to_linux(wp, v)
                if p is None:
                    continue
                roots.append(p.parent if FLAVOR_RE.match(p.name) else p)
    for pf in ("Program Files (x86)", "Program Files"):
        p = ci_resolve(wp, ["drive_c", pf, "World of Warcraft"])
        if p:
            roots.append(p)
    dosdevices = wp / "dosdevices"
    skip = [str(env.sys_path(x)) for x in ("/proc", "/sys", "/dev")]
    budget = [20000]
    try:
        drives = sorted(n for n in os.listdir(str(dosdevices)) if re.match(r"^[a-z]:$", n, re.IGNORECASE))
    except OSError:
        drives = []
    for n in drives:
        target = Path(realpath(dosdevices / n))
        if target.is_dir():
            roots.extend(_scan_drive(target, skip, budget))
    out, seen = [], set()
    for r in roots:
        if not r.is_dir():
            continue
        rp = realpath(r)
        if rp not in seen:
            seen.add(rp)
            out.append(r)
    return out


def read_platform_tts(flavor: Path) -> Tuple[str, Optional[str], Path]:
    """winePlatformTTS in a game folder's WTF/Config.wtf: (on|off|absent|nofile, value, path)."""
    wtf = ci_child(flavor, "WTF")
    cfg = ci_child(wtf, "Config.wtf") if wtf else None
    if cfg is None or not cfg.is_file():
        return "nofile", None, (wtf or flavor / "WTF") / "Config.wtf"
    value = None
    try:
        for line in read_text(cfg).splitlines():
            m = re.match(r'^\s*SET\s+winePlatformTTS\s+"?([^"\s]*)"?', line, re.IGNORECASE)
            if m:
                value = m.group(1)  # the last one wins, as when WoW reads it
    except OSError:
        return "nofile", None, cfg
    if value is None:
        return "absent", None, cfg
    return ("on" if value == "1" else "off"), value, cfg


# --------------------------------------------------------------------------- processes


@dataclass
class ProcHit:
    pid: int
    name: str
    belongs: Optional[bool]  # None: could not tell


def _read_proc(path: Path) -> Optional[bytes]:
    try:
        with open(str(path), "rb") as f:
            return f.read()
    except OSError:
        return None


def _proc_env(pdir: Path) -> Optional[Dict[str, str]]:
    raw = _read_proc(pdir / "environ")
    if raw is None:
        return None
    out = {}
    for item in raw.split(b"\0"):
        if b"=" in item:
            k, v = item.split(b"=", 1)
            out[k.decode("utf-8", "replace")] = v.decode("utf-8", "replace")
    return out


def scan_processes(env: Env, layout: PrefixLayout) -> List[ProcHit]:
    """wineserver, Battle.net and WoW processes of this prefix (read from /proc only)."""
    assert layout.wineprefix is not None
    ours = {realpath(layout.wineprefix)}
    if layout.compat_data is not None:
        ours.add(realpath(layout.compat_data))
    server = wineserver_dir_name(layout.wineprefix)
    hits: List[ProcHit] = []
    try:
        pids = sorted(int(n) for n in os.listdir(str(env.proc)) if n.isdigit())
    except OSError:
        return hits
    for pid in pids:
        if pid == env.own_pid:
            continue
        pdir = env.proc / str(pid)
        comm = (_read_proc(pdir / "comm") or b"").decode("utf-8", "replace").strip()
        cmdline = [a.decode("utf-8", "replace") for a in (_read_proc(pdir / "cmdline") or b"").split(b"\0") if a]
        arg0 = re.split(r"[\\/]", cmdline[0])[-1] if cmdline else ""
        names = {comm.lower(), arg0.lower()}
        joined = " ".join(cmdline).lower()
        if "wineserver" in names:
            kind = "wineserver"
        elif any(WOW_EXE_RE.match(n) for n in names):
            kind = arg0 if WOW_EXE_RE.match(arg0) else comm
        elif any(BATTLENET_EXE_RE.match(n) for n in names):
            kind = arg0 if BATTLENET_EXE_RE.match(arg0) else comm
        elif "agent.exe" in names and ("battle.net" in joined or "blizzard" in joined):
            kind = "Agent.exe"
        else:
            continue
        belongs: Optional[bool] = None
        if kind == "wineserver" and server:
            try:
                belongs = os.path.basename(os.readlink(str(pdir / "cwd"))) == server
            except OSError:
                belongs = None
        if belongs is None:
            penv = _proc_env(pdir)
            if penv is not None:
                vals = [penv.get("WINEPREFIX"), penv.get("STEAM_COMPAT_DATA_PATH")]
                vals = [v for v in vals if v]
                belongs = any(realpath(Path(v)) in ours for v in vals) if vals else False
        if belongs is False:
            continue
        hits.append(ProcHit(pid, kind, belongs))
    return hits


# --------------------------------------------------------------------------- check


@dataclass
class Step:
    status: str
    title: str
    details: List[str] = field(default_factory=list)
    action: Optional[str] = None


class Printer:
    COLORS = {OK: "32", MISSING: "33", IMPOSSIBLE: "31", WARN: "36"}

    def __init__(self, stream=None, color: Optional[bool] = None, environ: Optional[Dict[str, str]] = None):
        self.stream = stream or sys.stdout
        environ = environ if environ is not None else {}
        if color is None:
            color = hasattr(self.stream, "isatty") and self.stream.isatty() and "NO_COLOR" not in environ
        self.color = color
        self.width = max(len(t("status." + s)) for s in (OK, MISSING, IMPOSSIBLE, WARN)) + 2

    def line(self, text: str = "") -> None:
        print(text, file=self.stream)

    def step(self, s: Step) -> None:
        label = "[" + t("status." + s.status) + "]"
        pad = label.ljust(self.width)
        if self.color:
            pad = "\033[%sm%s\033[0m%s" % (self.COLORS[s.status], label, " " * (self.width - len(label)))
        indent = " " * (self.width + 1)
        self.line("%s %s" % (pad, s.title))
        for d in s.details:
            self.line(indent + d)
        if s.action:
            self.line(indent + "-> " + t("action") + ": " + s.action)


def check_faugus(env: Env, faugus: List[FaugusInstall], manual: bool) -> Step:
    if not faugus:
        if manual:
            return Step(WARN, t("faugus.title"), [t("faugus.manual")])
        return Step(MISSING, t("faugus.title"), [t("faugus.none")], t("faugus.none.do"))
    details: List[str] = []
    status = OK
    action = None
    for fi in faugus:
        kind = t("faugus." + fi.kind)
        ver = fi.version or t("faugus.ver_unknown")
        details.append(t("faugus.found", ver=ver, kind=kind, path=env.tilde(fi.data_dir)))
        details.append("  " + t("faugus.entries", n=len(fi.games), w=sum(1 for g in fi.games if is_wow_entry(g))))
        if fi.version:
            nums = tuple(int(x) for x in re.findall(r"\d+", fi.version)[:3])
            if nums and nums < MIN_FAUGUS_VERSION:
                status, action = MISSING, t("faugus.too_old.do")
                details.append("  " + t("faugus.too_old", ver=fi.version))
            elif fi.version != TESTED_FAUGUS_VERSION:
                details.append("  " + t("faugus.untested_ver", t=TESTED_FAUGUS_VERSION))
        details.extend("  " + p for p in fi.problems)
    return Step(status, t("faugus.title"), details, action)


def check_prefix(env: Env, layout: PrefixLayout) -> Step:
    title = t("prefix.title")
    if layout.kind == "missing":
        return Step(MISSING, title, [t("prefix.missing", p=env.tilde(layout.given))], t("prefix.missing.do"))
    if layout.kind == "wine":
        return Step(IMPOSSIBLE, title, [t("prefix.wine_only")], t("prefix.wine_only.do"))
    if layout.kind == "unknown":
        return Step(IMPOSSIBLE, title, [t("prefix.unknown", p=env.tilde(layout.given))], t("prefix.unknown.do"))
    if layout.kind == "uninit":
        return Step(MISSING, title, [t("prefix.uninit")], t("prefix.uninit.do"))
    details = [t("prefix.kind." + layout.kind),
               t("prefix.compat", p=env.tilde(layout.compat_data)),
               t("prefix.wine", p=env.tilde(layout.wineprefix))]
    assert layout.compat_data is not None
    try:
        details.append(t("prefix.version", v=read_text(layout.compat_data / "version", 256).strip()))
    except OSError:
        pass
    return Step(OK, title, details)


def check_proton(env: Env, target: Target, layout: PrefixLayout, manual_proton: Optional[Path],
                 all_protons: List[ProtonInfo]) -> Step:
    title = t("proton.title")
    capable = [p for p in all_protons if p.tts_capable]
    capable_line = (t("proton.capable_list", l=", ".join(env.tilde(p.path) for p in capable))
                    if capable else t("proton.capable_none"))
    path: Optional[Path] = None
    source = ""
    if manual_proton is not None:
        path, source = manual_proton, t("proton.src.arg")
    elif target.entry is not None and target.faugus is not None:
        res = resolve_faugus_runner(env, target.faugus, str(target.entry.get("runner", "")))
        if res.not_proton:
            return Step(IMPOSSIBLE, title, [t("proton.runner_not_proton", r=res.runner), capable_line],
                        t("proton.need", t=TESTED_PROTON))
        if res.path is None:
            where = ", ".join(env.tilde(p) for p in res.searched)
            return Step(MISSING, title, [t("proton.runner_missing", r=res.runner or UMU_DEFAULT_PROTON, where=where),
                                         capable_line], t("proton.runner_missing.do"))
        path, source = res.path, res.shown
    elif layout.compat_data is not None:
        path = proton_from_config_info(layout.compat_data)
        source = t("proton.src.config_info")
    if path is None:
        return Step(MISSING, title, [t("proton.unknown"), capable_line], t("proton.unknown.do"))
    info = inspect_proton(path)
    if info is None:
        return Step(MISSING, title, [t("proton.not_proton", p=env.tilde(path)), capable_line], t("proton.unknown.do"))
    details = [t("proton.found", name=info.name, ver=info.version or "?"), env.tilde(info.path), source]
    if not info.tts_capable:
        details.insert(0, t("proton.no_tts", p=env.tilde(info.path)))
        details.append(capable_line)
        return Step(IMPOSSIBLE, title, details, t("proton.need", t=TESTED_PROTON))
    rel = [str(f.relative_to(info.path)) for f in info.tts_files]
    details.append(t("proton.tts_files", files=", ".join(rel)))
    if "cachyos" not in (info.version or "").lower():
        details.append(t("proton.untested", t=TESTED_PROTON))
    return Step(OK, title, details)


def check_voices(env: Env, target: Target, faugus: List[FaugusInstall], manual_voices: Optional[Path]) -> Step:
    title = t("voices.title")
    if manual_voices is not None:
        vdir = manual_voices
    elif target.faugus is not None:
        vdir = target.faugus.voices_dir
    elif faugus:
        vdir = faugus[0].voices_dir
    else:
        return Step(MISSING, title, [t("voices.unknown")], t("voices.missing.do"))
    missing = [f for f in VOICE_FILES if not (vdir / f).is_file()]
    if missing:
        return Step(MISSING, title, [t("voices.missing", p=env.tilde(vdir), files=", ".join(missing))],
                    t("voices.missing.do"))
    details = [t("voices.ok", p=env.tilde(vdir))]
    if target.source == "manual":  # not launched by Faugus, which is what sets PROTON_VOICE_FILES
        details.append(t("voices.env_note", p=env.tilde(vdir)))
    return Step(OK, title, details)


def check_tokens(reg: Registry) -> Step:
    title = t("tokens.title")
    tokens = set()
    for key in VOICES_KEYS:
        for name in reg.subkey_names(key + r"\Tokens"):
            if name.lower().startswith(TOKEN_PREFIX.lower()):
                tokens.add(name)
    if not tokens:
        return Step(MISSING, title, [t("tokens.none")], t("tokens.none.do"))
    details = [t("tokens.list", l=", ".join(sorted(tokens, key=lambda s: (len(s), s))))]
    low = {x.lower() for x in tokens}
    missing = [x for x in (TOKEN_MALE, TOKEN_FEMALE) if x.lower() not in low]
    if missing:
        details.append(t("tokens.partial", a=TOKEN_MALE, b=TOKEN_FEMALE, m=", ".join(missing)))
        return Step(MISSING, title, details, t("tokens.none.do"))
    return Step(OK, title, details)


def check_default_voice(reg: Registry) -> Step:
    title = t("default.title")
    values = []
    for key in VOICES_KEYS:
        if reg.has_key(key):
            v = reg.value(key, "DefaultDefaultTokenId")
            values.append((key, v.rsplit("\\", 1)[-1] if v else None))
    details = [t("default.line", key=k, tok=tok or t("default.unset")) for k, tok in values]
    toks = {(tok or "").lower() for _, tok in values}
    if values and toks == {TOKEN_FEMALE.lower()}:
        return Step(OK, title, details + [t("default.female")])
    if values and toks <= {TOKEN_FEMALE.lower(), TOKEN_MALE.lower()}:
        if len(toks) > 1:
            details.append(t("default.mixed"))
        return Step(WARN, title, details + [t("default.male")], t("default.male.do"))
    return Step(MISSING, title, details + [t("default.other")], t("default.other.do", t=TOKEN_FEMALE))


def check_wow(env: Env, layout: PrefixLayout, reg: Optional[Registry]) -> List[Step]:
    roots = find_wow_roots(env, layout, reg)
    if not roots:
        return [Step(MISSING, t("wow.title"), [t("wow.none")], t("wow.none.do"))]
    steps = []
    for root in roots:
        flavors = flavors_in(root)
        if not flavors:
            steps.append(Step(MISSING, t("wow.title"), [t("wow.no_flavors", p=env.tilde(root))],
                              t("wow.no_flavors.do")))
            continue
        steps.append(Step(OK, t("wow.title"), [t("wow.root", p=env.tilde(root)),
                                               ", ".join(f.name for f in flavors)]))
        for f in flavors:
            state, value, cfg = read_platform_tts(f)
            title = t("wow.flavor_title", f=f.name)
            rel = env.tilde(cfg)
            if state == "on":
                steps.append(Step(OK, title, [t("wow.on", p=rel)]))
            elif state == "off":
                steps.append(Step(MISSING, title, [t("wow.off", v=value, p=rel)], t("wow.flag.do")))
            elif state == "absent":
                steps.append(Step(MISSING, title, [t("wow.absent", p=rel)], t("wow.flag.do")))
            else:
                steps.append(Step(MISSING, title, [t("wow.nofile", p=env.tilde(f))], t("wow.flag.do")))
    return steps


def check_sapifix(env: Env, layout: PrefixLayout, reg: Registry) -> List[Step]:
    wp = layout.wineprefix
    assert wp is not None
    dll = win_to_linux(wp, SAPIFIX_DLL_WIN)
    if dll is not None and dll.is_file():
        digest = sha256_file(dll)
        if digest == SAPIFIX_DLL_SHA256:
            dll_step = Step(OK, t("sapifix.dll_title"), [t("sapifix.dll_ok", v=SAPIFIX_VERSION), env.tilde(dll)])
        else:
            dll_step = Step(WARN, t("sapifix.dll_title"), [t("sapifix.dll_other", v=SAPIFIX_VERSION, h=digest),
                                                          env.tilde(dll)], t("sapifix.dll_other.do", v=SAPIFIX_VERSION))
    else:
        dll_step = Step(MISSING, t("sapifix.dll_title"), [t("sapifix.dll_missing")],
                        t("sapifix.dll_missing.do", v=SAPIFIX_VERSION))

    details = []
    good = 0
    for name, clsid in (("SpVoice", CLSID_SPVOICE), ("SpStream", CLSID_SPSTREAM)):
        treat = reg.value(r"Software\Classes\CLSID\%s\TreatAs" % clsid)
        server = reg.value(r"Software\Classes\CLSID\%s\InprocServer32" % treat) if treat else None
        details.append(t("sapifix.reg_line", name=name, clsid=clsid, treat=treat or t("none"),
                         server=server or t("none")))
        if server and server.lower().replace("/", "\\").endswith("\\sapifix.dll"):
            good += 1
            target = win_to_linux(wp, server)
            if target is None or not target.is_file():
                details.append(t("sapifix.reg_nofile", p=server))
                good -= 1
    if good == 2:
        reg_step = Step(OK, t("sapifix.reg_title"), details)
    else:
        details.insert(0, t("sapifix.reg_none") if good == 0 else t("sapifix.reg_partial"))
        reg_step = Step(MISSING, t("sapifix.reg_title"), details, t("sapifix.reg.do"))
    return [dll_step, reg_step]


def check_processes(env: Env, layout: PrefixLayout) -> Step:
    hits = scan_processes(env, layout)
    if not hits:
        return Step(OK, t("proc.title"), [t("proc.none")])
    details = []
    groups: Dict[Tuple[str, bool], List[int]] = {}
    for h in hits:
        groups.setdefault((h.name, h.belongs is None), []).append(h.pid)
    for (name, unknown), pids in groups.items():
        pid_list = ", ".join(str(p) for p in pids)
        details.append(t("proc.unknown" if unknown else "proc.line", name=name, pid=pid_list))
    details.append(t("proc.running"))
    return Step(WARN, t("proc.title"), details, t("proc.running.do"))


def check_target(env: Env, target: Target, faugus: List[FaugusInstall], args: argparse.Namespace,
                 all_protons: List[ProtonInfo]) -> List[Step]:
    steps: List[Step] = []
    layout = detect_layout(target.prefix)
    steps.append(check_prefix(env, layout))
    if not layout.is_proton:
        return steps
    steps.append(check_proton(env, target, layout, args.proton, all_protons))
    steps.append(check_voices(env, target, faugus, args.voices))
    assert layout.wineprefix is not None
    try:
        reg: Optional[Registry] = Registry.load(layout.wineprefix / "system.reg")
    except OSError as e:
        steps.append(Step(MISSING, t("tokens.title"), [t("prefix.reg_bad", err=e)], t("prefix.uninit.do")))
        reg = None
    if reg is not None:
        steps.append(check_tokens(reg))
        steps.append(check_default_voice(reg))
    steps.extend(check_wow(env, layout, reg))
    if reg is not None:
        steps.extend(check_sapifix(env, layout, reg))
    steps.append(check_processes(env, layout))
    return steps


def run_check(env: Env, args: argparse.Namespace, out: Printer) -> int:
    out.line(t("header", v=VERSION))
    out.line()
    faugus = discover_faugus(env)
    manual = args.prefix is not None
    worst = 0

    def show(s: Step) -> None:
        nonlocal worst
        worst = max(worst, SEVERITY[s.status])
        out.step(s)

    show(check_faugus(env, faugus, manual))
    targets = select_targets(env, faugus, args.prefix)
    if not targets:
        show(Step(MISSING, t("targets.none"), [], t("targets.none.do")))
    all_protons = find_protons(env)
    for target in targets:
        out.line()
        out.line(t("target.header", path=env.tilde(target.prefix)))
        title = str(target.entry.get("title", "")) if target.entry else ""
        src = {
            "entry": lambda: t("target.src.entry", title=title),
            "scan": lambda: t("target.src.scan"),
            "manual": lambda: t("target.src.manual"),
            "manual_entry": lambda: t("target.src.manual_entry", title=title),
        }[target.source]()
        out.line("  " + src)
        if target.source == "manual":
            out.line("  " + t("target.not_faugus"))
        for s in check_target(env, target, faugus, args, all_protons):
            show(s)
    out.line()
    out.line({0: t("summary.ok"), 1: t("summary.missing"), 2: t("summary.impossible")}[worst])
    return worst


# --------------------------------------------------------------------------- CLI


def _common_options(suppress: bool) -> argparse.ArgumentParser:
    # The subcommands' copies default to SUPPRESS, so an option given before the
    # subcommand (wow-tts-fix --prefix X check) is not reset by the subparser.
    d = {"default": argparse.SUPPRESS} if suppress else {}
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--prefix", type=Path, help="the Wine/Proton prefix (the folder with drive_c, or its parent "
                                                "with pfx)", **d)
    p.add_argument("--proton", type=Path, help="the Proton folder (the one with the proton script)", **d)
    p.add_argument("--voices", type=Path, help="the Proton Voice Files folder", **d)
    p.add_argument("--dry-run", action="store_true", help="apply/undo: only show what would be done", **d)
    return p


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wow-tts-fix",
        description="Good-quality World of Warcraft text-to-speech on Linux (Proton Voice + winePlatformTTS + "
                    "SapiFix).",
        parents=[_common_options(False)],
    )
    common = _common_options(True)
    parser.add_argument("--version", action="version", version="%(prog)s " + VERSION)
    sub = parser.add_subparsers(dest="command")
    for name, text in (("check", "read-only: show what is set up and what is missing"),
                       ("apply", "set up what is missing (with backups)"),
                       ("undo", "undo the last apply"),
                       ("report", "read-only: a diagnostic report to paste into a bug report")):
        sub.add_parser(name, help=text, parents=[common])
    return parser


def main(argv: Optional[Sequence[str]] = None, env: Optional[Env] = None) -> int:
    global LANG
    env = env or Env.from_os()
    LANG = detect_lang(env.environ)
    args = build_parser().parse_args(argv)
    for opt in ("prefix", "proton", "voices"):
        value = getattr(args, opt)
        if value is not None:
            setattr(args, opt, Path(expand(env, str(value))))
    out = Printer(environ=env.environ)
    command = args.command
    if args.dry_run and command not in ("apply", "undo"):
        print(t("dry_run_only_apply"), file=sys.stderr)
        return 2
    if command != "check":
        print(t("not_implemented", cmd=command or "wizard"), file=sys.stderr)
        return EXIT_INTERNAL
    try:
        return run_check(env, args, out)
    except Exception as e:  # noqa: BLE001 - a beginner should see a clear line, not a traceback
        if env.environ.get("WOW_TTS_FIX_DEBUG"):
            raise
        print(t("error.internal", err="%s: %s" % (type(e).__name__, e)), file=sys.stderr)
        return EXIT_INTERNAL


if __name__ == "__main__":
    sys.exit(main())

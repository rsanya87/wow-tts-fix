#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 rsanya87. https://github.com/rsanya87/wow-tts-fix (see LICENSE there).
"""wow-tts-fix: good-quality World of Warcraft text-to-speech on Linux.

Automates docs/wow-tts-proton-setup-hu.pdf: Proton Voice Files, the default SAPI
voice, winePlatformTTS 1 and SapiFix. Python 3.8+, standard library only.

Commands: check and report (read only), apply and undo; with no command, a wizard.
Apply works on Faugus Launcher prefixes only in this version.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

VERSION = "0.3.0"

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
UMU_DEFAULT_PROTON = "UMU-Latest"
REPO_URL = "https://github.com/rsanya87/wow-tts-fix"
ISSUES_URL = REPO_URL + "/issues"  # umu-launcher's default when PROTONPATH is empty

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
    # wizard
    "wizard.header": ("wow-tts-fix {v}: good-quality WoW text-to-speech on Linux",
                      "wow-tts-fix {v}: jó minőségű WoW-felolvasás (TTS) Linuxon"),
    "wizard.intro": ("First it looks at what is set up already (this changes nothing), then it asks before doing "
                     "anything.",
                     "Először megnézem, mi van már beállítva (ez semmit nem módosít), és mielőtt bármit tennék, "
                     "rákérdezek."),
    "wizard.no_faugus": ("Faugus Launcher was not found. This version works only with Faugus Launcher "
                         "(Steam, Lutris and Heroic are planned).",
                         "Nem találtam Faugus Launchert. Ez a verzió csak a Faugus Launcherrel működik (a Steam, a "
                         "Lutris és a Heroic támogatása tervben van)."),
    "wizard.not_faugus": ("{p} is not a Faugus prefix. This version supports only Faugus Launcher; other launchers "
                          "are planned. The read-only check works on any prefix: wow-tts-fix.py check --prefix ...",
                          "A(z) {p} nem Faugus-prefix. Ez a verzió még csak a Faugus Launchert támogatja; a többi "
                          "launcher tervben van. A csak olvasó ellenőrzés bármely prefixen fut: wow-tts-fix.py "
                          "check --prefix ..."),
    "wizard.issues": ("Questions, other launchers, problems: {url}", "Kérdés, más launcher, hiba: {url}"),
    "wizard.impossible": ("This setup cannot work in this prefix (see NOT POSSIBLE above). Nothing was changed.",
                          "Ebben a prefixben ez a beállítás nem működhet (lásd fent: NEM LEHETSÉGES). Semmit nem "
                          "módosítottam."),
    "wizard.details": ("Details: python3 wow-tts-fix.py check", "Részletek: python3 wow-tts-fix.py check"),
    "wizard.close_first": ("WoW or Battle.net is still running in this prefix. Close both completely (Battle.net "
                           "also from the tray), then wait a few seconds.",
                           "A WoW vagy a Battle.net még fut ebben a prefixben. Zárd be mindkettőt teljesen (a "
                           "Battle.netet a tálcáról is), majd várj pár másodpercet."),
    "wizard.running_note": ("Note: WoW or Battle.net is running in this prefix. While its wineserver runs, "
                            "system.reg may be up to ~30 s behind, so a change made in the last half minute may not "
                            "show here yet.",
                            "Megjegyzés: a WoW vagy a Battle.net fut ebben a prefixben. Amíg a wineservere fut, a "
                            "system.reg akár ~30 mp-et késhet, így az utolsó fél percben történt változás még nem "
                            "biztos, hogy itt látszik."),
    "wizard.press_enter": ("Press Enter when they are closed (q: quit): ",
                           "Nyomj Entert, ha bezártad őket (q: kilépés): "),
    "wizard.no_terminal": ("Something is missing. To set it up, run this in a terminal, or: python3 wow-tts-fix.py "
                           "apply --yes",
                           "Valami hiányzik. A beállításhoz futtasd terminálban, vagy: python3 wow-tts-fix.py "
                           "apply --yes"),
    "wizard.will_apply": ("Some of it is still missing. Here is what I would do; nothing changes until you say yes. "
                          "Everything is backed up first and can be undone with: python3 wow-tts-fix.py undo",
                          "Még hiányzik néhány dolog. Megmutatom, mit csinálnék; amíg nem mondasz igent, semmi nem "
                          "változik. Minden előbb mentésre kerül, és visszavonható: python3 wow-tts-fix.py undo"),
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
    "faugus.entries.one": ("{n} game entry, of them Battle.net/WoW: {w}",
                           "{n} játékbejegyzés, ebből Battle.net/WoW: {w}"),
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
    "proton.title": ("Proton with Proton Voice support (protontts)", "Proton Voice-képes Proton (protontts)"),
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
    "proton.need": ("A Proton build with Proton Voice support (protontts.* files) is needed: Proton-CachyOS "
                    "(tested: {t}), or Valve's Proton Experimental or Proton Hotfix (protontts is detected, not "
                    "tested; Valve's Proton has it since 10.0). In Faugus, set the game's runner to "
                    "\u201cProton-CachyOS Latest\u201d.",
                    "Proton Voice-képes (protontts.* fájlokat tartalmazó) Proton kell: Proton-CachyOS (tesztelt: "
                    "{t}), vagy a Valve Proton Experimental vagy Proton Hotfix (a protontts-t felismeri, nem "
                    "tesztelt; a Valve Protonjában a 10.0 óta van benne). A Faugusban állítsd a játék runnerét "
                    "„Proton-CachyOS Latest”-re."),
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
    "proton.untested": ("protontts is there, but this Proton build is not tested (tested: {t}).",
                        "A protontts megvan, de ez a Proton-build nem tesztelt (tesztelt: {t})."),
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
    "timed_out": ("timed out", "időtúllépés"),
    # Processes
    "proc.title": ("Running programs in this prefix", "Futó programok ebben a prefixben"),
    "proc.none": ("Nothing is running in this prefix.", "Ebben a prefixben semmi nem fut."),
    "proc.line.one": ("{name} (PID {pid})", "{name} (PID {pid})"),
    "proc.line": ("{name} (PIDs {pid})", "{name} (PID {pid})"),
    "proc.running": ("While these run, apply and undo change nothing; system.reg may also be up to ~30 s behind "
                     "what is shown here.",
                     "Amíg ezek futnak, az apply és az undo semmit nem módosít; a system.reg is akár ~30 mp-cel "
                     "elmaradhat a fent mutatott állapottól."),
    "proc.running.do": ("Before apply, close WoW and Battle.net completely (also from the tray), then wait a few "
                        "seconds.",
                        "Az apply előtt zárd be teljesen a WoW-ot és a Battle.netet (a tálcáról is), majd várj pár "
                        "másodpercet."),
    "proc.unknown.one": ("{name} (PID {pid}): could not tell which prefix it belongs to",
                         "{name} (PID {pid}): nem derült ki, melyik prefixhez tartozik"),
    "proc.unknown": ("{name} (PIDs {pid}): could not tell which prefix they belong to",
                     "{name} (PID {pid}): nem derült ki, melyik prefixhez tartozik"),
    # Summary
    "summary.ok": ("Everything is set up.", "Minden be van állítva."),
    "summary.missing": ("Something is missing: see \u201cWhat to do\u201d above.",
                        "Valami hiányzik: lásd fent a „Teendő” sorokat."),
    "summary.impossible": ("This method cannot work here: see above why.",
                           "Ez a módszer itt nem működhet: fent látod, miért."),
    "error.internal": ("Internal error: {err}", "Belső hiba: {err}"),
    "yes_no": (" [y/N] ", " [i/N] "),
    "yes_no_default_yes": (" [Y/n] ", " [I/n] "),
    "choose": ("Choose (1-{n}, Enter = {d}): ", "Válassz (1-{n}, Enter = {d}): "),
    # apply
    "apply.header": ("wow-tts-fix {v}: apply", "wow-tts-fix {v}: beállítás (apply)"),
    "apply.check_first": ("First the check (read only):", "Előbb az ellenőrzés (csak olvas):"),
    "apply.many_targets": ("More than one Battle.net/WoW prefix was found. Say which one with --prefix:",
                           "Több Battle.net/WoW prefixet is találtam. Add meg, melyiket: --prefix"),
    "apply.pick_target": ("Which prefix should be set up?", "Melyik prefixet állítsam be?"),
    "apply.blocked": ("Programs are running in this prefix, so nothing was changed.",
                      "Ebben a prefixben programok futnak, ezért semmit nem módosítottam."),
    "apply.blocked.do": ("Close WoW and Battle.net completely (also from the tray), wait a few seconds, then run "
                         "this again.",
                         "Zárd be teljesen a WoW-ot és a Battle.netet (a tálcáról is), várj pár másodpercet, majd "
                         "futtasd újra."),
    "apply.not_possible": ("This prefix cannot be set up this way: see the check above.",
                           "Ez a prefix így nem állítható be: lásd fent az ellenőrzést."),
    "apply.plan": ("To do:", "Teendők:"),
    "apply.faugus_only": ("apply works only on Faugus prefixes for now (this one is not in Faugus). check works "
                          "on any prefix.",
                          "Az apply egyelőre csak Faugus-prefixen működik (ez nem Faugusban van). A check bármely "
                          "prefixen fut."),
    "apply.nothing": ("Everything is already set up: nothing to do.", "Minden be van már állítva: nincs teendő."),
    "apply.plan.voice": ("default voice -> {tok} (system.reg, only the DefaultDefaultTokenId lines)",
                         "alapértelmezett hang -> {tok} (system.reg, csak a DefaultDefaultTokenId sorok)"),
    "apply.plan.tts": ("SET winePlatformTTS \"1\" in {p}", "SET winePlatformTTS \"1\" ide: {p}"),
    "apply.plan.dll": ("copy SapiFix {v} sapifix.dll to {p}", "a SapiFix {v} sapifix.dll bemásolása ide: {p}"),
    "apply.plan.dll_replace": ("  (replaces the sapifix.dll there now, SHA256 {h})",
                               "  (lecseréli az ott lévő sapifix.dll-t, SHA256 {h})"),
    "apply.plan.dll_src": ("  from: {src}", "  forrás: {src}"),
    "apply.plan.register": ("register SapiFix: regsvr32 /s through proton run (at most {s} s)",
                            "SapiFix regisztrálása: regsvr32 /s a proton run úton (legfeljebb {s} mp)"),
    "apply.plan.backup": ("Every file is backed up first, under {p}", "Minden fájlról előbb mentés készül ide: {p}"),
    "apply.src.download": ("download {url}", "letöltés: {url}"),
    "apply.src.cache": ("already downloaded: {p}", "már letöltve: {p}"),
    "apply.src.zip": ("local file {p}", "helyi fájl: {p}"),
    "apply.src.latest": ("the latest release on GitHub (not tested)", "a GitHub legújabb kiadása (nem tesztelt)"),
    "apply.note.tokens": ("The default voice is left as it is: there are no ProtonTTS voices in the prefix yet "
                          "(see the check above).",
                          "Az alapértelmezett hangot nem módosítom: még nincsenek ProtonTTS-hangok a prefixben "
                          "(lásd fent)."),
    "apply.note.token_missing": ("The default voice is left as it is: {tok} is not in the prefix.",
                                 "Az alapértelmezett hangot nem módosítom: a {tok} nincs a prefixben."),
    "apply.note.nofile": ("{f}: there is no WTF/Config.wtf yet. Start this WoW version once from Faugus, close it, "
                          "then run apply again.",
                          "{f}: még nincs WTF/Config.wtf. Indítsd el egyszer ezt a WoW-változatot a Faugusból, zárd "
                          "be, majd futtasd újra az apply-t."),
    "apply.note.no_wow": ("No WoW game folder was found: winePlatformTTS cannot be set yet.",
                          "Nem találtam WoW-játékmappát: a winePlatformTTS még nem állítható be."),
    "apply.note.voice_noninteractive": ("Default voice: unchanged (no --voice and no terminal to ask on).",
                                        "Alapértelmezett hang: változatlan (nincs --voice, és nincs terminál a "
                                        "kérdéshez)."),
    "apply.voice_question": ("Which voice should be the default SAPI voice?",
                             "Melyik hang legyen az alapértelmezett SAPI-hang?"),
    "apply.voice.female": ("female (libritts-r 14), as in the tested setup", "női (libritts-r 14), mint a kipróbált "
                                                                            "összeállításban"),
    "apply.voice.male": ("male (libritts-r 3)", "férfi (libritts-r 3)"),
    "apply.voice.keep": ("leave it as it is (now: {cur})", "maradjon, ahogy van (most: {cur})"),
    "apply.dry_run": ("--dry-run: nothing was written.", "--dry-run: semmit nem írtam."),
    "apply.confirm": ("Do these now?", "Végrehajtsam?"),
    "apply.need_yes": ("There is no terminal to ask on: run it again with --yes to go ahead.",
                       "Nincs terminál a kérdéshez: futtasd újra --yes kapcsolóval, ha mehet."),
    "apply.cancelled": ("Cancelled: nothing was changed.", "Megszakítva: semmit nem módosítottam."),
    "apply.backup_dir": ("Backups, manifest and logs: {p}", "Mentések, manifest és naplók: {p}"),
    "apply.done.voice": ("Default voice set: {tok}", "Alapértelmezett hang beállítva: {tok}"),
    "apply.done.tts": ("winePlatformTTS on: {p}", "winePlatformTTS bekapcsolva: {p}"),
    "apply.done.dll": ("sapifix.dll copied: {p}", "sapifix.dll bemásolva: {p}"),
    "apply.registering": ("Registering SapiFix (proton run regsvr32, at most {s} s) ...",
                          "A SapiFix regisztrálása (proton run regsvr32, legfeljebb {s} mp) ..."),
    "apply.done.register": ("SapiFix registered (exit code 0, the TreatAs keys are in system.reg).",
                            "A SapiFix regisztrálva (0-s kilépési kód, a TreatAs kulcsok a system.reg-ben)."),
    "apply.register_timeout_ok": ("proton run did not end within {s} s, but the TreatAs keys are in system.reg: "
                                  "the registration is saved.",
                                  "A proton run nem ért véget {s} mp alatt, de a TreatAs kulcsok a system.reg-ben "
                                  "vannak: a regisztráció elmentődött."),
    "apply.register_failed": ("Registering SapiFix failed (exit code: {code}, TreatAs keys: {keys}). Log: {log}",
                              "A SapiFix regisztrálása nem sikerült (kilépési kód: {code}, TreatAs kulcsok: {keys}). "
                              "Napló: {log}"),
    "apply.verify_failed": ("The check after writing failed: {what}", "Az írás utáni ellenőrzés nem sikerült: {what}"),
    "apply.failed": ("Stopped: {err}", "Leálltam: {err}"),
    "apply.failed.do": ("What was done so far is in the backup and can be undone: python3 wow-tts-fix.py undo",
                        "Ami eddig elkészült, az a mentésben van, és visszavonható: python3 wow-tts-fix.py undo"),
    "apply.wineserver_left": ("The prefix's wineserver did not stop: system.reg may not be written out yet.",
                              "A prefix wineservere nem állt le: lehet, hogy a system.reg még nincs kiírva."),
    "apply.voice_test_q": ("Play a short voice test now (the prefix's default voice, without WoW)?",
                           "Lejátsszak most egy rövid hangtesztet (a prefix alapértelmezett hangján, WoW nélkül)?"),
    "apply.voice_testing": ("Voice test: you should hear \u201cHello, this is the Proton Voice test.\u201d ...",
                            "Hangteszt: ezt kell hallanod: „Hello, this is the Proton Voice test.” ..."),
    "apply.voice_heard_q": ("Did you hear it?", "Hallottad?"),
    "apply.voice_heard": ("The voice engine and the model work.", "A hangmotor és a modell működik."),
    "apply.voice_not_heard": ("If it stayed silent: check the sound output and the Proton Voice Files. Log: {log}",
                              "Ha néma maradt: ellenőrizd a hangkimenetet és a Proton Voice Files csomagot. "
                              "Napló: {log}"),
    "apply.undo_hint": ("To undo it: python3 wow-tts-fix.py undo", "Visszavonás: python3 wow-tts-fix.py undo"),
    "apply.after": ("The check after apply:", "Az ellenőrzés az apply után:"),
    "apply.ingame": ("In WoW: Options -> Accessibility -> Audio Assist. Choose \u201cProton Voice - English (United "
                     "States) - libritts-r 14\u201d (female) or \u201c... libritts-r 3\u201d (male) in:\n"
                     "  - Combat Audio Alerts -> Combat Speaker Voice (what most players use)\n"
                     "  - Chat Text to Speech (Configure Text to Speech): reads the chat aloud\n"
                     "  - Screen Narrator -> Screen Narrator Voice",
                     "A WoW-ban: Options -> Accessibility -> Audio Assist. A „Proton Voice - English (United States) - "
                     "libritts-r 14” (női) vagy a „... libritts-r 3” (férfi) hangot itt választhatod:\n"
                     "  - Combat Audio Alerts -> Combat Speaker Voice (a legtöbb játékos ezt használja)\n"
                     "  - Chat Text to Speech (Configure Text to Speech): a chat felolvasása\n"
                     "  - Screen Narrator -> Screen Narrator Voice"),
    # SapiFix download
    "sapifix.downloading": ("Downloading {url} ...", "Letöltés: {url} ..."),
    "sapifix.err.download": ("Could not download {url}: {err}", "Nem sikerült letölteni: {url}: {err}"),
    "sapifix.err.download.do": ("Check the internet connection, or download the file in a browser and give it with "
                                "--sapifix-zip FILE.",
                                "Ellenőrizd az internetkapcsolatot, vagy töltsd le a fájlt böngészőben, és add meg: "
                                "--sapifix-zip FÁJL."),
    "sapifix.err.zip_hash": ("The zip is not the SapiFix v{v} release (its SHA256 is {h}): it is not used.",
                             "A zip nem a SapiFix v{v} kiadása (SHA256: {h}): nem használom."),
    "sapifix.err.dll_hash": ("The DLL is not the tested v{v} (its SHA256 is {h}): it is not used.",
                             "A DLL nem a kipróbált v{v} (SHA256: {h}): nem használom."),
    "sapifix.err.no_dll": ("There is no single sapifix.dll in the zip.", "A zipben nincs (egyetlen) sapifix.dll."),
    "sapifix.err.bad_zip": ("Not a usable zip file: {err}", "Nem használható zip fájl: {err}"),
    "sapifix.err.read": ("Could not read {p}: {err}", "Nem olvasható: {p}: {err}"),
    "sapifix.err.version": ("--sapifix-version must be {v} or latest.", "A --sapifix-version értéke {v} vagy latest "
                                                                        "lehet."),
    "sapifix.err.api": ("Could not read the latest release from GitHub: {err}",
                        "Nem sikerült lekérni a legújabb kiadást a GitHubról: {err}"),
    "sapifix.err.no_asset": ("The latest release ({tag}) has no {a}.", "A legújabb kiadásban ({tag}) nincs {a}."),
    "sapifix.latest_warn": ("SapiFix {tag} (latest) is not tested; the tested one is v{v}. Its SHA256 is not pinned: "
                            "only what GitHub says about the zip is checked.",
                            "A SapiFix {tag} (latest) nincs tesztelve; a kipróbált a v{v}. Az SHA256-ja nincs "
                            "rögzítve: csak a zipnek a GitHub által közölt SHA256-ját ellenőrzöm."),
    "sapifix.latest_is_pinned": ("The latest release is the tested v{v}: its pinned SHA256 is checked.",
                                 "A legújabb kiadás a kipróbált v{v}: a rögzített SHA256-ot ellenőrzöm."),
    "sapifix.latest_nodigest": ("GitHub gives no SHA256 for this file.", "A GitHub nem közöl SHA256-ot ehhez a "
                                                                         "fájlhoz."),
    "sapifix.verified": ("SapiFix v{v}: the zip's and the DLL's SHA256 match the pinned ones.",
                         "SapiFix v{v}: a zip és a DLL SHA256-ja egyezik a rögzítettel."),
    "sapifix.zip_ok": ("The zip's SHA256 matches what GitHub gives.", "A zip SHA256-ja egyezik a GitHub által "
                                                                      "közölttel."),
    "sapifix.sig_ok": ("Signature: valid (osslsigncode).", "Aláírás: érvényes (osslsigncode)."),
    "sapifix.sig_bad": ("Signature: osslsigncode could not verify it: {msg}",
                        "Aláírás: az osslsigncode nem tudta ellenőrizni: {msg}"),
    "sapifix.sig_bad_pinned": ("The SHA256 is the pinned one, so it is used anyway.",
                               "Az SHA256 a rögzített, ezért így is használom."),
    "sapifix.sig_bad_latest": ("Without a pinned SHA256 an unverified DLL is not used.",
                               "Rögzített SHA256 nélkül ellenőrizetlen DLL-t nem használok."),
    "sapifix.sig_none": ("osslsigncode is not installed: the signature was not checked (the SHA256 is pinned).",
                         "Az osslsigncode nincs telepítve: az aláírást nem ellenőriztem (az SHA256 rögzített)."),
    "sapifix.sig_none_latest": ("osslsigncode is not installed: neither a pinned SHA256 nor the signature can be "
                                "checked for this build.",
                                "Az osslsigncode nincs telepítve: ennél a buildnél sem rögzített SHA256, sem aláírás "
                                "nem ellenőrizhető."),
    # undo
    "undo.header": ("wow-tts-fix {v}: undo", "wow-tts-fix {v}: visszavonás (undo)"),
    "undo.none": ("There is nothing to undo (no apply backup in {p}).",
                  "Nincs mit visszavonni (nincs apply-mentés itt: {p})."),
    "undo.no_session": ("No such backup: {s}", "Nincs ilyen mentés: {s}"),
    "undo.bad_manifest": ("The manifest cannot be read: {p}: {err}", "A manifest nem olvasható: {p}: {err}"),
    "undo.already": ("This apply was already undone ({when}).", "Ezt az apply-t már visszavontad ({when})."),
    "undo.session": ("Undoing the apply of {when}: {p}", "A(z) {when} apply visszavonása: {p}"),
    "undo.prefix": ("Prefix: {p}", "Prefix: {p}"),
    "undo.changed_q": ("{p} has changed since the apply. Restore its backup anyway (what changed since then is "
                       "lost)?",
                       "A(z) {p} megváltozott az apply óta. Visszaállítsam mégis a mentésből (az azóta történt "
                       "változások elvesznek)?"),
    "undo.changed_missing": ("{p} is gone since the apply.", "A(z) {p} eltűnt az apply óta."),
    "undo.plan.restore": ("restore {p} from the backup", "{p} visszaállítása a mentésből"),
    "undo.plan.delete": ("delete {p}", "{p} törlése"),
    "undo.plan.unregister": ("unregister SapiFix (regsvr32 /u through proton run), keeping the rest of the "
                             "registry", "a SapiFix regisztrációjának törlése (regsvr32 /u a proton run úton), a "
                                         "registry többi része marad"),
    "undo.plan.line": ("put winePlatformTTS back as it was in {p} (only that line)",
                       "a winePlatformTTS sor visszaállítása itt: {p} (csak az a sor)"),
    "undo.plan.voice": ("put the default voice back in {p} (only the DefaultDefaultTokenId lines)",
                        "az alapértelmezett hang visszaállítása itt: {p} (csak a DefaultDefaultTokenId sorok)"),
    "undo.plan.keep": ("keep {p} as it is now", "{p} marad, ahogy most van"),
    "undo.plan.nothing_registered": ("SapiFix is not registered any more: nothing to unregister.",
                                     "A SapiFix már nincs regisztrálva: nincs mit törölni."),
    "undo.confirm": ("Undo these?", "Visszavonjam ezeket?"),
    "undo.done": ("Undone. The state before the undo is saved in {p}",
                  "Visszavonva. A visszavonás előtti állapot mentése: {p}"),
    "undo.partial": ("Undone in part: see above.", "Részben vontam vissza: lásd fent."),
    "undo.restored": ("Restored: {p}", "Visszaállítva: {p}"),
    "undo.deleted": ("Deleted: {p}", "Törölve: {p}"),
    "undo.kept": ("Kept: {p}", "Megtartva: {p}"),
    "undo.reverted": ("Put back: {p}", "Visszaállítva (csak a módosított sor): {p}"),
    "undo.unregistering": ("Unregistering SapiFix (proton run regsvr32 /u, at most {s} s) ...",
                           "A SapiFix regisztrációjának törlése (proton run regsvr32 /u, legfeljebb {s} mp) ..."),
    "undo.unregistered": ("SapiFix unregistered.", "A SapiFix regisztrációja törölve."),
    "undo.unreg_failed": ("Unregistering SapiFix failed (exit code: {code}). Log: {log}",
                          "A SapiFix regisztrációjának törlése nem sikerült (kilépési kód: {code}). Napló: {log}"),
    "undo.no_proton": ("Cannot unregister SapiFix: the Proton the apply used is gone ({p}).",
                       "A SapiFix regisztrációja nem törölhető: az apply által használt Proton már nincs meg ({p})."),
    "undo.dll_needed": ("Cannot unregister SapiFix: sapifix.dll is gone, so it is kept registered.",
                        "A SapiFix regisztrációja nem törölhető: a sapifix.dll eltűnt."),
}


def detect_lang(environ: Dict[str, str], override: Optional[str] = None) -> str:
    """The message language: --lang, else the POSIX locale order (LC_ALL, LC_MESSAGES, LANG).

    The first non-empty variable decides; Hungarian if it is hu or hu_*, English for
    anything else, C and POSIX included.
    """
    if override in ("hu", "en"):
        return override
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = environ.get(var, "")
        if value:
            lang = value.split(".", 1)[0].split("@", 1)[0].lower()
            return "hu" if lang == "hu" or lang.startswith("hu_") else "en"
    return "en"


def t(msg_id: str, **kw: object) -> str:
    en, hu = MSG[msg_id]
    text = hu if LANG == "hu" else en
    return text.format(**kw) if kw else text


def tn(msg_id: str, count: int, **kw: object) -> str:
    """t() for a message about `count` things: the "<msg_id>.one" variant when count is 1."""
    one = msg_id + ".one"
    return t(one if count == 1 and one in MSG else msg_id, **kw)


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
        details.append("  " + tn("faugus.entries", len(fi.games), n=len(fi.games),
                                 w=sum(1 for g in fi.games if is_wow_entry(g))))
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


@dataclass
class ProtonLocation:
    path: Optional[Path]
    source: str = ""
    problem: Optional[str] = None  # not_proton_runner | runner_missing | unknown
    runner: str = ""
    searched: List[Path] = field(default_factory=list)


def locate_proton(env: Env, target: Target, layout: PrefixLayout, manual_proton: Optional[Path]) -> ProtonLocation:
    """The Proton for a prefix: --proton, else the Faugus runner, else the one in config_info."""
    if manual_proton is not None:
        return ProtonLocation(manual_proton, t("proton.src.arg"))
    if target.entry is not None and target.faugus is not None:
        res = resolve_faugus_runner(env, target.faugus, str(target.entry.get("runner", "")))
        if res.not_proton:
            return ProtonLocation(None, res.shown, "not_proton_runner", res.runner)
        if res.path is None:
            return ProtonLocation(None, res.shown, "runner_missing", res.runner or UMU_DEFAULT_PROTON, res.searched)
        return ProtonLocation(res.path, res.shown, runner=res.runner)
    if layout.compat_data is not None:
        path = proton_from_config_info(layout.compat_data)
        if path is not None:
            return ProtonLocation(path, t("proton.src.config_info"))
    return ProtonLocation(None, "", "unknown")


def check_proton(env: Env, target: Target, layout: PrefixLayout, manual_proton: Optional[Path],
                 all_protons: List[ProtonInfo]) -> Step:
    title = t("proton.title")
    capable = [p for p in all_protons if p.tts_capable]
    capable_line = (t("proton.capable_list", l=", ".join(env.tilde(p.path) for p in capable))
                    if capable else t("proton.capable_none"))
    loc = locate_proton(env, target, layout, manual_proton)
    if loc.problem == "not_proton_runner":
        return Step(IMPOSSIBLE, title, [t("proton.runner_not_proton", r=loc.runner), capable_line],
                    t("proton.need", t=TESTED_PROTON))
    if loc.problem == "runner_missing":
        where = ", ".join(env.tilde(p) for p in loc.searched)
        return Step(MISSING, title, [t("proton.runner_missing", r=loc.runner, where=where), capable_line],
                    t("proton.runner_missing.do"))
    if loc.path is None:
        return Step(MISSING, title, [t("proton.unknown"), capable_line], t("proton.unknown.do"))
    info = inspect_proton(loc.path)
    if info is None:
        return Step(MISSING, title, [t("proton.not_proton", p=env.tilde(loc.path)), capable_line],
                    t("proton.unknown.do"))
    details = [t("proton.found", name=info.name, ver=info.version or "?"), env.tilde(info.path), loc.source]
    if not info.tts_capable:
        details.insert(0, t("proton.no_tts", p=env.tilde(info.path)))
        details.append(capable_line)
        return Step(IMPOSSIBLE, title, details, t("proton.need", t=TESTED_PROTON))
    rel = [str(f.relative_to(info.path)) for f in info.tts_files]
    details.append(t("proton.tts_files", files=", ".join(rel)))
    if "cachyos" not in (info.version or "").lower():
        details.append(t("proton.untested", t=TESTED_PROTON))
    return Step(OK, title, details)


def locate_voices(target: Target, faugus: List[FaugusInstall], manual_voices: Optional[Path]) -> Optional[Path]:
    if manual_voices is not None:
        return manual_voices
    if target.faugus is not None:
        return target.faugus.voices_dir
    return faugus[0].voices_dir if faugus else None


def check_voices(env: Env, target: Target, faugus: List[FaugusInstall], manual_voices: Optional[Path]) -> Step:
    title = t("voices.title")
    vdir = locate_voices(target, faugus, manual_voices)
    if vdir is None:
        return Step(MISSING, title, [t("voices.unknown")], t("voices.missing.do"))
    missing = [f for f in VOICE_FILES if not (vdir / f).is_file()]
    if missing:
        return Step(MISSING, title, [t("voices.missing", p=env.tilde(vdir), files=", ".join(missing))],
                    t("voices.missing.do"))
    details = [t("voices.ok", p=env.tilde(vdir))]
    if target.source == "manual":  # not launched by Faugus, which is what sets PROTON_VOICE_FILES
        details.append(t("voices.env_note", p=env.tilde(vdir)))
    return Step(OK, title, details)


def proton_token_names(reg: Registry) -> List[str]:
    tokens = set()
    for key in VOICES_KEYS:
        for name in reg.subkey_names(key + r"\Tokens"):
            if name.lower().startswith(TOKEN_PREFIX.lower()):
                tokens.add(name)
    return sorted(tokens, key=lambda s: (len(s), s))


def has_token(reg: Registry, token: str) -> bool:
    return token.lower() in {x.lower() for x in proton_token_names(reg)}


def default_voice_tokens(reg: Registry) -> List[Tuple[str, Optional[str]]]:
    """(key, token) for each SAPI voices key that exists: the token DefaultDefaultTokenId names."""
    values = []
    for key in VOICES_KEYS:
        if reg.has_key(key):
            v = reg.value(key, "DefaultDefaultTokenId")
            values.append((key, v.rsplit("\\", 1)[-1] if v else None))
    return values


def check_tokens(reg: Registry) -> Step:
    title = t("tokens.title")
    tokens = proton_token_names(reg)
    if not tokens:
        return Step(MISSING, title, [t("tokens.none")], t("tokens.none.do"))
    details = [t("tokens.list", l=", ".join(tokens))]
    missing = [x for x in (TOKEN_MALE, TOKEN_FEMALE) if not has_token(reg, x)]
    if missing:
        details.append(t("tokens.partial", a=TOKEN_MALE, b=TOKEN_FEMALE, m=", ".join(missing)))
        return Step(MISSING, title, details, t("tokens.none.do"))
    return Step(OK, title, details)


def check_default_voice(reg: Registry) -> Step:
    title = t("default.title")
    values = default_voice_tokens(reg)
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


@dataclass
class RegRow:
    name: str
    clsid: str
    treat: Optional[str]
    server: Optional[str]
    points_at_sapifix: bool
    file_ok: bool

    @property
    def ok(self) -> bool:
        return self.points_at_sapifix and self.file_ok


def sapifix_registration(reg: Registry, wineprefix: Path) -> List[RegRow]:
    """SpVoice and SpStream: TreatAs -> a CLSID whose InprocServer32 is sapifix.dll (regsvr32 sapifix.dll)."""
    rows = []
    for name, clsid in (("SpVoice", CLSID_SPVOICE), ("SpStream", CLSID_SPSTREAM)):
        treat = reg.value(r"Software\Classes\CLSID\%s\TreatAs" % clsid)
        server = reg.value(r"Software\Classes\CLSID\%s\InprocServer32" % treat) if treat else None
        points = bool(server and server.lower().replace("/", "\\").endswith("\\sapifix.dll"))
        target = win_to_linux(wineprefix, server) if points and server else None
        rows.append(RegRow(name, clsid, treat, server, points, bool(target is not None and target.is_file())))
    return rows


def sapifix_registered(reg: Registry, wineprefix: Path) -> bool:
    return all(r.ok for r in sapifix_registration(reg, wineprefix))


def sapifix_any_registration(reg: Registry, wineprefix: Path) -> bool:
    return any(r.points_at_sapifix for r in sapifix_registration(reg, wineprefix))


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
    for row in sapifix_registration(reg, wp):
        details.append(t("sapifix.reg_line", name=row.name, clsid=row.clsid, treat=row.treat or t("none"),
                         server=row.server or t("none")))
        if row.points_at_sapifix and not row.file_ok:
            details.append(t("sapifix.reg_nofile", p=row.server))
        if row.ok:
            good += 1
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
        details.append(tn("proc.unknown" if unknown else "proc.line", len(pids), name=name, pid=pid_list))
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


# --------------------------------------------------------------------------- apply / undo: building blocks

REG_FILES = ("system.reg", "user.reg", "userdef.reg")
REGSVR32_WIN = r"C:\windows\system32\regsvr32.exe"
CSCRIPT_WIN = r"C:\windows\system32\cscript.exe"
REGSVR32_TIMEOUT = 60
VOICE_TEST_TIMEOUT = 30
VOICE_TEST_FILE = "wow-tts-fix-voice-test.vbs"
# The guide's test script (docs/wow-tts-proton-setup-hu.pdf, "Ellenőrző teszt játék nélkül").
VOICE_TEST_VBS = 'Set voice = CreateObject("SAPI.SpVoice")\r\nvoice.Speak "Hello, this is the Proton Voice test.", 16\r\n'
SAPIFIX_API_LATEST = "https://api.github.com/repos/androosio/quest-to-speech-engine/releases/latest"
SAPIFIX_ASSET = "QuestToSpeechVoices-Linux.zip"
MAX_DOWNLOAD = 64 << 20
PLATFORM_TTS_LINE = 'SET winePlatformTTS "1"'
VOICE_CHOICES = {"female": TOKEN_FEMALE, "male": TOKEN_MALE}


class ApplyError(Exception):
    """A clear, translated reason to stop."""

    def __init__(self, message: str, action: Optional[str] = None):
        super().__init__(message)
        self.action = action


def sha256_or_none(path: Path) -> Optional[str]:
    return sha256_file(path) if path.is_file() else None


def read_latin1(path: Path) -> str:
    """A text file's exact bytes as a str (latin-1 maps every byte), so writing it back changes nothing else."""
    with open(str(path), "rb") as f:
        return f.read().decode("latin-1")


def atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name("." + path.name + ".wow-tts-fix.tmp")
    with open(str(tmp), "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    if path.exists():
        shutil.copymode(str(path), str(tmp))
    os.replace(str(tmp), str(path))


def _reg_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def set_default_voice_text(text: str, tokens: Dict[str, Optional[str]]) -> Tuple[str, Dict[str, Optional[str]]]:
    """system.reg with DefaultDefaultTokenId set in the given keys; nothing else is touched.

    tokens: key -> token name (None: remove the value, to undo an insert). Like the guide's
    sed, only the token at the end of the existing value is replaced. Returns the new text
    and, per key (as spelled in the file), the token it named before (None: no value).
    """
    want = {k.lower(): v for k, v in tokens.items()}
    lines = text.splitlines(keepends=True)
    nl = "\r\n" if lines and lines[0].endswith("\r\n") else "\n"
    out: List[str] = []
    before: Dict[str, Optional[str]] = {}
    state = {"key": None, "name": None, "start": 0, "seen": False}

    def finish() -> None:
        key = state["key"]
        if key in want and not state["seen"] and want[key] is not None:
            pos = len(out)
            while pos > state["start"] and out[pos - 1].strip() == "":
                pos -= 1
            value = "HKEY_LOCAL_MACHINE\\%s\\Tokens\\%s" % (state["name"], want[key])
            out.insert(pos, '"DefaultDefaultTokenId"="%s"%s' % (_reg_escape(value), nl))
            before[state["name"]] = None

    for line in lines:
        body = line.rstrip("\r\n")
        if body.startswith("["):
            finish()
            end = body.rfind("]")
            name = _reg_unescape(body[1:end]) if end > 0 else None
            state.update(key=name.lower() if name else None, name=name, start=len(out) + 1, seen=False)
            out.append(line)
            continue
        key = state["key"]
        prefix = '"DefaultDefaultTokenId"='
        if key in want and body.lower().startswith(prefix.lower()):
            value, _ = _reg_quoted(body, len(prefix))
            state["seen"] = True
            before[state["name"]] = value.rsplit("\\", 1)[-1] if value else None
            token = want[key]
            if token is None:
                continue
            if value and "\\tokens\\" in value.lower():
                new_value = value.rsplit("\\", 1)[0] + "\\" + token
            else:
                new_value = "HKEY_LOCAL_MACHINE\\%s\\Tokens\\%s" % (state["name"], token)
            out.append(body[:len(prefix)] + '"%s"' % _reg_escape(new_value) + line[len(body):])
            continue
        out.append(line)
    finish()
    return "".join(out), before


def set_platform_tts_text(text: str, restore: Optional[Tuple[bool, Optional[str]]] = None) -> Tuple[str, Optional[str]]:
    """Config.wtf with SET winePlatformTTS "1", keeping the file's own line ends.

    The first winePlatformTTS line is replaced (any later ones dropped), or the line is
    added at the end. restore=(True, line) puts the line back as it was instead (None:
    remove it). Returns the new text and the line it replaced (None: there was none).
    """
    lines = text.splitlines(keepends=True)
    nl = "\r\n" if "\r\n" in text else "\n"
    out: List[str] = []
    found: Optional[str] = None
    replaced = False
    for line in lines:
        body = line.rstrip("\r\n")
        if re.match(r"^\s*SET\s+winePlatformTTS\b", body, re.IGNORECASE):
            if not replaced:
                replaced = True
                found = body
                new = restore[1] if restore else PLATFORM_TTS_LINE
                if new is not None:
                    out.append(new + line[len(body):])
            continue
        out.append(line)
    if not replaced and not restore:
        if out and not out[-1].endswith(("\n", "\r")):
            out[-1] += nl
        out.append(PLATFORM_TTS_LINE + nl)
    return "".join(out), found


def sapifix_dll_target(wineprefix: Path) -> Path:
    """Where C:\\Program Files\\SapiFix\\sapifix.dll is, or would be created."""
    drive_c = wineprefix / "drive_c"
    pf = ci_child(drive_c, "Program Files") or drive_c / "Program Files"
    folder = ci_child(pf, "SapiFix") or pf / "SapiFix"
    return ci_child(folder, "sapifix.dll") or folder / "sapifix.dll"


def backups_root(env: Env) -> Path:
    return env.xdg("XDG_STATE_HOME", ".local/state") / "wow-tts-fix" / "backups"


class BackupSession:
    """One apply (or undo): the backed-up files and manifest.json, written after every step."""

    def __init__(self, env: Env, kind: str, info: Dict[str, object]):
        root = backups_root(env)
        root.mkdir(parents=True, exist_ok=True)
        os.chmod(str(root), 0o700)
        stamp = time.strftime("%Y%m%d-%H%M%S") + ("-undo" if kind == "undo" else "")
        name, n = stamp, 1
        while (root / name).exists():
            n += 1
            name = "%s-%d" % (stamp, n)
        self.dir = root / name
        (self.dir / "files").mkdir(parents=True)
        self.count = 0
        self.manifest: Dict[str, object] = {
            "format": 1, "tool": "wow-tts-fix", "version": VERSION, "kind": kind,
            "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "undone": None, "steps": [],
        }
        self.manifest.update(info)
        self.save()

    def backup(self, path: Path) -> Dict[str, Optional[str]]:
        """Copy a file into the session before it is changed: its manifest record."""
        rec: Dict[str, Optional[str]] = {"path": str(path), "backup": None, "sha256_before": None,
                                         "sha256_after": None}
        if path.is_file():
            self.count += 1
            rel = "files/%02d-%s" % (self.count, path.name)
            shutil.copy2(str(path), str(self.dir / rel))
            rec["backup"] = rel
            rec["sha256_before"] = sha256_file(path)
        return rec

    def add(self, step: Dict[str, object]) -> None:
        for rec in step.get("files", []):  # type: ignore[union-attr]
            if rec.get("sha256_after") is None:
                rec["sha256_after"] = sha256_or_none(Path(rec["path"]))
        self.manifest["steps"].append(step)  # type: ignore[union-attr]
        self.save()

    def save(self) -> None:
        atomic_write(self.dir / "manifest.json",
                     (json.dumps(self.manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


class Prompter:
    def __init__(self, interactive: bool, assume_yes: bool = False, input_fn=input, out=None):
        self.interactive = interactive
        self.assume_yes = assume_yes
        self.input_fn = input_fn
        self.out = out or sys.stdout

    def _ask(self, prompt: str) -> Optional[str]:
        try:
            return self.input_fn(prompt).strip().lower()
        except EOFError:
            return None

    def confirm(self, question: str, default: bool = False) -> bool:
        if not self.interactive:
            return default
        ans = self._ask(question + t("yes_no_default_yes" if default else "yes_no"))
        if not ans:
            return default
        return ans in ("y", "yes", "i", "igen")

    def pause(self, prompt: str) -> bool:
        """Wait for Enter; False on q or end of input."""
        if not self.interactive:
            return False
        ans = self._ask(prompt)
        return ans is not None and ans not in ("q", "quit", "k", "kilép")

    def choose(self, question: str, options: Sequence[Tuple[str, str]], default: str) -> str:
        if not self.interactive:
            return default
        print(question, file=self.out)
        for i, (_, label) in enumerate(options, 1):
            print("  %d) %s" % (i, label), file=self.out)
        d = [v for v, _ in options].index(default) + 1
        while True:
            ans = self._ask(t("choose", n=len(options), d=d))
            if not ans:
                return default
            if ans.isdigit() and 1 <= int(ans) <= len(options):
                return options[int(ans) - 1][0]


@dataclass
class RunResult:
    code: Optional[int]  # None: timed out
    timed_out: bool
    server_stopped: bool


class ProtonRunner:
    """Runs a Windows program in the prefix the guide's way: `proton run` with its variables.

    Each run is in a process group of its own. Afterwards the prefix's wineserver is told to
    stop (wineserver -k, with WINEPREFIX set to this prefix only): Wine's SIGINT handler then
    ends the prefix's processes, writes the registry out and exits. Anything left in our own
    process group is then ended; no other process is touched.
    """

    def __init__(self, env: Env, proton: ProtonInfo, layout: PrefixLayout, voices: Optional[Path]):
        self.env = env
        self.proton = proton
        self.layout = layout
        self.voices = voices

    def steam_dir(self) -> Path:
        native = self.env.home / ".local/share/Steam"
        if native.is_dir():
            return native
        roots = steam_roots(self.env)
        return roots[0] if roots else native

    def environ(self) -> Dict[str, str]:
        e = dict(self.env.environ)
        for k in ("WINEPREFIX", "WINESERVER", "WINELOADER", "WINE"):
            e.pop(k, None)
        assert self.layout.compat_data is not None
        e["STEAM_COMPAT_DATA_PATH"] = str(self.layout.compat_data)
        e["STEAM_COMPAT_CLIENT_INSTALL_PATH"] = str(self.steam_dir())
        if self.voices is not None:
            e["PROTON_VOICE_FILES"] = str(self.voices)
        return e

    def wineserver(self) -> Optional[Path]:
        for sub in ("files", "dist"):
            p = self.proton.path / sub / "bin" / "wineserver"
            if p.is_file():
                return p
        return None

    def run(self, win_args: Sequence[str], timeout: int, log_path: Path) -> RunResult:
        cmd = [str(self.proton.path / "proton"), "run"] + list(win_args)
        with open(str(log_path), "ab") as log:
            log.write(("$ %s\n" % " ".join(cmd)).encode("utf-8"))
            log.flush()
            proc = subprocess.Popen(cmd, env=self.environ(), stdin=subprocess.DEVNULL, stdout=log,
                                    stderr=subprocess.STDOUT, start_new_session=True,
                                    cwd=str(self.layout.compat_data))
            try:
                code: Optional[int] = proc.wait(timeout=timeout)
                timed_out = False
            except subprocess.TimeoutExpired:
                code, timed_out = None, True
            except KeyboardInterrupt:
                # Our group is in a session of its own, so Ctrl+C did not reach it: end it here.
                self.stop_prefix(log)
                self._end_group(proc.pid)
                raise
            stopped = self.stop_prefix(log)
            if timed_out:
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            self._end_group(proc.pid)
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        return RunResult(code, timed_out, stopped)

    def stop_prefix(self, log=None) -> bool:
        ws = self.wineserver()
        assert self.layout.wineprefix is not None
        if ws is not None:
            e = self.environ()
            e["WINEPREFIX"] = str(self.layout.wineprefix)
            try:
                subprocess.run([str(ws), "-k"], env=e, stdin=subprocess.DEVNULL, stdout=log or subprocess.DEVNULL,
                               stderr=subprocess.STDOUT, timeout=30)
            except (OSError, subprocess.TimeoutExpired):
                pass
        deadline = time.time() + 20
        while time.time() < deadline:
            if not any(h.name == "wineserver" for h in scan_processes(self.env, self.layout)):
                return True
            time.sleep(0.5)
        return False

    @staticmethod
    def _end_group(pgid: int) -> None:
        for sig, wait in ((signal.SIGTERM, 5.0), (signal.SIGKILL, 2.0)):
            try:
                os.killpg(pgid, sig)
            except (ProcessLookupError, PermissionError):
                return
            deadline = time.time() + wait
            while time.time() < deadline:
                try:
                    os.killpg(pgid, 0)
                except (ProcessLookupError, PermissionError):
                    return
                time.sleep(0.2)


# --------------------------------------------------------------------------- SapiFix package


@dataclass
class SapifixSource:
    version: str  # e.g. "1.4.0" or a tag
    pinned: bool
    url: Optional[str]
    zip_sha256: Optional[str]
    dll_sha256: Optional[str]
    local_zip: Optional[Path]
    notes: List[str] = field(default_factory=list)


def fetch_url(url: str, accept: Optional[str] = None) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "wow-tts-fix/" + VERSION})
    if accept:
        req.add_header("Accept", accept)
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read(MAX_DOWNLOAD + 1)
    if len(data) > MAX_DOWNLOAD:
        raise ValueError("too large")
    return data


def sapifix_cache(env: Env, version: str) -> Path:
    return env.xdg("XDG_CACHE_HOME", ".cache") / "wow-tts-fix" / ("QuestToSpeechVoices-Linux-v%s.zip" % version)


def resolve_sapifix_source(env: Env, version_arg: str, local_zip: Optional[Path], fetch=fetch_url) -> SapifixSource:
    want = (version_arg or SAPIFIX_VERSION).strip().lower().lstrip("v")
    if want == SAPIFIX_VERSION:
        return SapifixSource(SAPIFIX_VERSION, True, SAPIFIX_ZIP_URL, SAPIFIX_ZIP_SHA256, SAPIFIX_DLL_SHA256, local_zip)
    if want != "latest":
        raise ApplyError(t("sapifix.err.version", v=SAPIFIX_VERSION))
    if local_zip is not None:
        src = SapifixSource("latest", False, None, None, None, local_zip)
        src.notes.append(t("sapifix.latest_warn", tag="latest", v=SAPIFIX_VERSION))
        return src
    try:
        info = json.loads(fetch(SAPIFIX_API_LATEST, "application/vnd.github+json").decode("utf-8"))
        tag = str(info["tag_name"])
        assets = info.get("assets", [])
    except (OSError, ValueError, KeyError, urllib.error.URLError) as e:
        raise ApplyError(t("sapifix.err.api", err=e), t("sapifix.err.download.do"))
    if tag.lstrip("v") == SAPIFIX_VERSION:
        src = SapifixSource(SAPIFIX_VERSION, True, SAPIFIX_ZIP_URL, SAPIFIX_ZIP_SHA256, SAPIFIX_DLL_SHA256, None)
        src.notes.append(t("sapifix.latest_is_pinned", v=SAPIFIX_VERSION))
        return src
    asset = next((a for a in assets if a.get("name") == SAPIFIX_ASSET), None)
    if asset is None:
        raise ApplyError(t("sapifix.err.no_asset", tag=tag, a=SAPIFIX_ASSET))
    digest = str(asset.get("digest") or "")
    src = SapifixSource(tag, False, str(asset["browser_download_url"]),
                        digest[len("sha256:"):] if digest.startswith("sha256:") else None, None, None)
    src.notes.append(t("sapifix.latest_warn", tag=tag, v=SAPIFIX_VERSION))
    if src.zip_sha256 is None:
        src.notes.append(t("sapifix.latest_nodigest"))
    return src


def describe_sapifix_source(env: Env, src: SapifixSource) -> str:
    if src.local_zip is not None:
        return t("apply.src.zip", p=env.tilde(src.local_zip))
    cache = sapifix_cache(env, src.version)
    if src.pinned and cache.is_file():
        return t("apply.src.cache", p=env.tilde(cache))
    return t("apply.src.download", url=src.url)


def extract_sapifix_dll(data: bytes) -> bytes:
    """Only sapifix.dll is read from the zip; nothing else in it is unpacked (install.sh is never run)."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            hits = [i for i in z.infolist() if not i.is_dir() and i.filename.replace("\\", "/").rsplit("/", 1)[-1]
                    .lower() == "sapifix.dll"]
            if len(hits) != 1 or hits[0].file_size > (16 << 20):
                raise ApplyError(t("sapifix.err.no_dll"))
            return z.read(hits[0])
    except zipfile.BadZipFile as e:
        raise ApplyError(t("sapifix.err.bad_zip", err=e))


def verify_signature(dll: bytes, work_dir: Path) -> Tuple[Optional[bool], str]:
    """(True/False, message) from `osslsigncode verify`, or (None, "") when it is not installed."""
    tool = shutil.which("osslsigncode")
    if tool is None:
        return None, ""
    path = work_dir / "sapifix-verify.dll"
    path.write_bytes(dll)
    try:
        res = subprocess.run([tool, "verify", "-in", str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, timeout=60)
        text = res.stdout.decode("utf-8", "replace").strip().splitlines()
        return res.returncode == 0, (text[-1] if text else "exit %d" % res.returncode)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    finally:
        try:
            path.unlink()
        except OSError:
            pass


def obtain_sapifix(env: Env, src: SapifixSource, out: "Printer", work_dir: Path, fetch=fetch_url) -> bytes:
    """The DLL's bytes, every check passed (or ApplyError)."""
    cache = sapifix_cache(env, src.version)
    downloaded = False
    if src.local_zip is not None:
        try:
            data = src.local_zip.read_bytes()
        except OSError as e:
            raise ApplyError(t("sapifix.err.read", p=env.tilde(src.local_zip), err=e))
    elif src.pinned and cache.is_file() and sha256_file(cache) == src.zip_sha256:
        data = cache.read_bytes()
    else:
        assert src.url is not None
        out.line(t("sapifix.downloading", url=src.url))
        try:
            data = fetch(src.url)
        except (OSError, ValueError, urllib.error.URLError) as e:
            raise ApplyError(t("sapifix.err.download", url=src.url, err=e), t("sapifix.err.download.do"))
        downloaded = True
    zip_sha = hashlib.sha256(data).hexdigest()
    if src.zip_sha256 is not None and zip_sha != src.zip_sha256:
        raise ApplyError(t("sapifix.err.zip_hash", v=src.version, h=zip_sha))
    dll = extract_sapifix_dll(data)
    dll_sha = hashlib.sha256(dll).hexdigest()
    if src.dll_sha256 is not None and dll_sha != src.dll_sha256:
        raise ApplyError(t("sapifix.err.dll_hash", v=src.version, h=dll_sha))
    if src.pinned:
        out.line("  " + t("sapifix.verified", v=src.version))
    elif src.zip_sha256 is not None:
        out.line("  " + t("sapifix.zip_ok"))
    ok, msg = verify_signature(dll, work_dir)
    if ok is True:
        out.line("  " + t("sapifix.sig_ok"))
    elif ok is False:
        out.line("  " + t("sapifix.sig_bad", msg=msg))
        if not src.pinned:
            raise ApplyError(t("sapifix.sig_bad_latest"))
        out.line("  " + t("sapifix.sig_bad_pinned"))
    else:
        out.line("  " + t("sapifix.sig_none" if src.pinned else "sapifix.sig_none_latest"))
    if downloaded and src.pinned:
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(cache, data)
        except OSError:
            pass
    return dll


# --------------------------------------------------------------------------- apply


@dataclass
class Action:
    kind: str  # voice | tts | dll | register
    path: Path
    token: Optional[str] = None
    replace_sha: Optional[str] = None


@dataclass
class ApplyPlan:
    actions: List[Action] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)  # things the user still has to do

    def has(self, kind: str) -> bool:
        return any(a.kind == kind for a in self.actions)


@dataclass
class Ctx:
    env: Env
    out: "Printer"
    prompter: Prompter
    target: Target
    layout: PrefixLayout
    proton: ProtonInfo
    voices: Optional[Path]
    runner: object

    @property
    def wp(self) -> Path:
        assert self.layout.wineprefix is not None
        return self.layout.wineprefix


def print_target_header(env: Env, target: Target, out: "Printer") -> None:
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


def choose_target(env: Env, args: argparse.Namespace, out: "Printer", prompter: Prompter
                  ) -> Tuple[Optional[Target], List[FaugusInstall]]:
    faugus = discover_faugus(env)
    targets = select_targets(env, faugus, args.prefix)
    if not targets:
        out.step(check_faugus(env, faugus, args.prefix is not None))
        out.step(Step(MISSING, t("targets.none"), [], t("targets.none.do")))
        return None, faugus
    if len(targets) == 1:
        return targets[0], faugus
    if not prompter.interactive:
        out.line(t("apply.many_targets"))
        for tg in targets:
            out.line("  --prefix " + env.tilde(tg.prefix))
        return None, faugus
    options = [(str(i), env.tilde(tg.prefix)) for i, tg in enumerate(targets)]
    return targets[int(prompter.choose(t("apply.pick_target"), options, "0"))], faugus


def blocked_by_processes(env: Env, layout: PrefixLayout, out: "Printer") -> bool:
    step = check_processes(env, layout)
    if step.status == OK:
        return False
    out.line()
    out.step(Step(WARN, t("apply.blocked"), step.details[:-1], t("apply.blocked.do")))
    return True


def plan_apply(ctx: Ctx, reg: Registry, voice: str, sapifix_ok_sha: Optional[str]) -> ApplyPlan:
    plan = ApplyPlan()
    env, wp = ctx.env, ctx.wp
    # 1. default voice
    if voice != "keep":
        token = VOICE_CHOICES[voice]
        if not proton_token_names(reg):
            plan.notes.append(t("apply.note.tokens"))
        elif not has_token(reg, token):
            plan.notes.append(t("apply.note.token_missing", tok=token))
        else:
            current = default_voice_tokens(reg)
            if current and any((tok or "").lower() != token.lower() for _, tok in current):
                plan.actions.append(Action("voice", wp / "system.reg", token=token))
    # 2. winePlatformTTS in every game folder
    roots = find_wow_roots(env, ctx.layout, reg)
    flavors = [f for r in roots for f in flavors_in(r)]
    if not flavors:
        plan.notes.append(t("apply.note.no_wow"))
    for f in flavors:
        state, _, cfg = read_platform_tts(f)
        if state in ("off", "absent"):
            plan.actions.append(Action("tts", cfg))
        elif state == "nofile":
            plan.notes.append(t("apply.note.nofile", f=env.tilde(f)))
    # 3. the DLL, 4. its registration
    dll = sapifix_dll_target(wp)
    current_sha = sha256_or_none(dll)
    if current_sha is None or (sapifix_ok_sha is not None and current_sha != sapifix_ok_sha):
        plan.actions.append(Action("dll", dll, replace_sha=current_sha))
    # Registered = both TreatAs keys point at sapifix.dll; a missing DLL is copied by the step above.
    if not all(r.points_at_sapifix for r in sapifix_registration(reg, wp)):
        plan.actions.append(Action("register", wp / "system.reg"))
    return plan


def print_plan(ctx: Ctx, plan: ApplyPlan, src: Optional[SapifixSource]) -> None:
    out, env = ctx.out, ctx.env
    out.line(t("apply.plan"))
    for i, a in enumerate(plan.actions, 1):
        if a.kind == "voice":
            out.line("  %d. %s" % (i, t("apply.plan.voice", tok=a.token)))
        elif a.kind == "tts":
            out.line("  %d. %s" % (i, t("apply.plan.tts", p=env.tilde(a.path))))
        elif a.kind == "dll":
            out.line("  %d. %s" % (i, t("apply.plan.dll", v=src.version if src else SAPIFIX_VERSION,
                                          p=env.tilde(a.path))))
            if a.replace_sha:
                out.line("   " + t("apply.plan.dll_replace", h=a.replace_sha))
            if src is not None:
                out.line("   " + t("apply.plan.dll_src", src=describe_sapifix_source(env, src)))
        else:
            out.line("  %d. %s" % (i, t("apply.plan.register", s=REGSVR32_TIMEOUT)))
    out.line(t("apply.plan.backup", p=env.tilde(backups_root(env))))


def registry_records(session: BackupSession, wp: Path) -> List[Dict[str, Optional[str]]]:
    return [session.backup(wp / n) for n in REG_FILES if (wp / n).is_file()]


def do_voice(ctx: Ctx, session: BackupSession, action: Action) -> None:
    path = action.path
    rec = session.backup(path)
    reg = Registry.load(path)
    tokens = {k: action.token for k, _ in default_voice_tokens(reg)}
    new, before = set_default_voice_text(read_latin1(path), tokens)
    atomic_write(path, new.encode("latin-1"))
    after = default_voice_tokens(Registry.load(path))
    session.add({"op": "set_default_voice", "token": action.token, "tokens_before": before, "files": [rec]})
    if not after or any((tok or "").lower() != (action.token or "").lower() for _, tok in after):
        raise ApplyError(t("apply.verify_failed", what="DefaultDefaultTokenId"))
    ctx.out.line(t("apply.done.voice", tok=action.token))


def do_tts(ctx: Ctx, session: BackupSession, action: Action) -> None:
    path = action.path
    rec = session.backup(path)
    new, before = set_platform_tts_text(read_latin1(path))
    atomic_write(path, new.encode("latin-1"))
    session.add({"op": "set_platform_tts", "line_before": before, "files": [rec]})
    if read_platform_tts(path.parent.parent)[0] != "on":
        raise ApplyError(t("apply.verify_failed", what=str(path)))
    ctx.out.line(t("apply.done.tts", p=ctx.env.tilde(path)))


def do_dll(ctx: Ctx, session: BackupSession, action: Action, dll: bytes, version: str) -> None:
    path = action.path
    created = []
    for d in (path.parent.parent, path.parent):
        if not d.exists():
            created.append(str(d))
    path.parent.mkdir(parents=True, exist_ok=True)
    rec = session.backup(path)
    atomic_write(path, dll)
    session.add({"op": "install_sapifix_dll", "version": version, "created_dirs": created, "files": [rec]})
    if sha256_file(path) != hashlib.sha256(dll).hexdigest():
        raise ApplyError(t("apply.verify_failed", what=str(path)))
    ctx.out.line(t("apply.done.dll", p=ctx.env.tilde(path)))


def run_regsvr32(ctx: Ctx, session: BackupSession, unregister: bool) -> Tuple[RunResult, bool, str]:
    """regsvr32 [/u] /s sapifix.dll through proton run; (result, registered afterwards, log name)."""
    log = "regsvr32%s.log" % ("-u" if unregister else "")
    args = [REGSVR32_WIN] + (["/u"] if unregister else []) + ["/s", SAPIFIX_DLL_WIN]
    recs = registry_records(session, ctx.wp)
    res = ctx.runner.run(args, REGSVR32_TIMEOUT, session.dir / log)  # type: ignore[attr-defined]
    registered = sapifix_registered(Registry.load(ctx.wp / "system.reg"), ctx.wp)
    session.add({"op": "unregister_sapifix" if unregister else "register_sapifix", "exit_code": res.code,
                 "timed_out": res.timed_out, "log": log, "files": recs})
    if not res.server_stopped:
        ctx.out.line("  " + t("apply.wineserver_left"))
    return res, registered, log


def do_register(ctx: Ctx, session: BackupSession) -> None:
    ctx.out.line(t("apply.registering", s=REGSVR32_TIMEOUT))
    res, registered, log = run_regsvr32(ctx, session, unregister=False)
    if res.code == 0 and registered:
        ctx.out.line(t("apply.done.register"))
    elif res.timed_out and registered:
        ctx.out.line(t("apply.register_timeout_ok", s=REGSVR32_TIMEOUT))
    else:
        raise ApplyError(t("apply.register_failed", code=t("timed_out") if res.timed_out else res.code,
                           keys="ok" if registered else t("none"), log=ctx.env.tilde(session.dir / log)))


def do_voice_test(ctx: Ctx, session: BackupSession) -> None:
    ctx.out.line(t("apply.voice_testing"))
    recs = registry_records(session, ctx.wp)
    vbs = ctx.wp / "drive_c" / VOICE_TEST_FILE
    log = "voice-test.log"
    try:
        vbs.write_bytes(VOICE_TEST_VBS.encode("ascii"))
        res = ctx.runner.run([CSCRIPT_WIN, "//NoLogo", "C:\\" + VOICE_TEST_FILE], VOICE_TEST_TIMEOUT,  # type: ignore
                             session.dir / log)
    finally:
        try:
            vbs.unlink()
        except OSError:
            pass
    session.add({"op": "voice_test", "exit_code": res.code, "timed_out": res.timed_out, "log": log, "files": recs})
    if ctx.prompter.confirm(t("apply.voice_heard_q"), default=True):
        ctx.out.line(t("apply.voice_heard"))
    else:
        ctx.out.line(t("apply.voice_not_heard", log=ctx.env.tilde(session.dir / log)))


def pick_voice(ctx: Ctx, args: argparse.Namespace, reg: Registry) -> Tuple[str, Optional[str]]:
    """The --voice choice, or asked; (choice, note)."""
    if args.voice:
        return args.voice, None
    current = default_voice_tokens(reg)
    cur = ", ".join(sorted({tok or t("default.unset") for _, tok in current})) or t("default.unset")
    if not ctx.prompter.interactive:
        return "keep", t("apply.note.voice_noninteractive")
    if not proton_token_names(reg):
        return "keep", None
    if current and all((tok or "").lower() == TOKEN_FEMALE.lower() for _, tok in current):
        return "keep", None  # already the tested setup: nothing to ask
    options = [("female", t("apply.voice.female")), ("male", t("apply.voice.male")),
               ("keep", t("apply.voice.keep", cur=cur))]
    return ctx.prompter.choose(t("apply.voice_question"), options, "female"), None


def run_apply(env: Env, args: argparse.Namespace, out: "Printer", prompter: Prompter,
              runner_factory=None, fetch=fetch_url, chosen: Optional[Tuple[Target, List[FaugusInstall]]] = None
              ) -> int:
    """apply; `chosen` (from the wizard): the target is already picked and its check already shown."""
    if chosen is None:
        out.line(t("apply.header", v=VERSION))
        out.line()
        target, faugus = choose_target(env, args, out, prompter)
        if target is None:
            return 1
        out.line(t("apply.check_first"))
        print_target_header(env, target, out)
    else:
        target, faugus = chosen
    worst = 0
    for s in check_target(env, target, faugus, args, find_protons(env)):
        if chosen is None:
            out.step(s)
        worst = max(worst, SEVERITY[s.status])
    if chosen is None:
        out.line()
    layout = detect_layout(target.prefix)
    if not layout.is_proton or worst >= 2:
        out.line(t("apply.not_possible"))
        return 2
    if target.source == "manual":
        out.line(t("apply.faugus_only"))
        return 2
    if blocked_by_processes(env, layout, out):
        return 1
    loc = locate_proton(env, target, layout, args.proton)
    proton = inspect_proton(loc.path) if loc.path else None
    if proton is None or not proton.tts_capable:
        out.line(t("apply.not_possible"))
        return 2 if worst >= 2 else 1
    voices = locate_voices(target, faugus, args.voices)
    ctx = Ctx(env, out, prompter, target, layout, proton, voices,
              (runner_factory or ProtonRunner)(env, proton, layout, voices))
    reg = Registry.load(ctx.wp / "system.reg")
    voice, voice_note = pick_voice(ctx, args, reg)
    try:
        src = resolve_sapifix_source(env, args.sapifix_version, args.sapifix_zip, fetch)
    except ApplyError as e:
        out.step(Step(MISSING, str(e), [], e.action))
        return 2
    dll_bytes: Optional[bytes] = None
    ok_sha = src.dll_sha256
    if not src.pinned and sapifix_dll_target(ctx.wp).is_file():
        # No pinned hash: fetch the build now to see whether the installed DLL is that one.
        work = Path(tempfile.mkdtemp(prefix="wow-tts-fix-"))
        try:
            dll_bytes = obtain_sapifix(env, src, out, work, fetch)
        except ApplyError as e:
            out.step(Step(MISSING, str(e), [], e.action))
            return 2
        finally:
            shutil.rmtree(str(work), ignore_errors=True)
        ok_sha = hashlib.sha256(dll_bytes).hexdigest()
    plan = plan_apply(ctx, reg, voice, ok_sha)
    if voice_note:
        plan.notes.insert(0, voice_note)
    if not plan.actions:
        out.line(t("apply.nothing"))
        for n in plan.notes:
            out.line("  " + n)
        return 1 if any(n != voice_note for n in plan.notes) else 0
    for n in src.notes if plan.has("dll") else []:
        out.line(n)
    print_plan(ctx, plan, src if plan.has("dll") else None)
    for n in plan.notes:
        out.line("  " + n)
    if args.dry_run:
        out.line()
        out.line(t("apply.dry_run"))
        return 0
    if not args.yes:
        if not prompter.interactive:
            out.line(t("apply.need_yes"))
            return 1
        if not prompter.confirm(t("apply.confirm"), default=True):
            out.line(t("apply.cancelled"))
            return 1
    out.line()
    if plan.has("dll") and dll_bytes is None:
        work = Path(tempfile.mkdtemp(prefix="wow-tts-fix-"))
        try:
            dll_bytes = obtain_sapifix(env, src, out, work, fetch)
        except ApplyError as e:
            out.step(Step(MISSING, str(e), [], e.action))
            out.line(t("apply.cancelled"))
            return 2
        finally:
            shutil.rmtree(str(work), ignore_errors=True)
    if blocked_by_processes(env, layout, out):  # again, right before writing
        return 1
    session = BackupSession(env, "apply", {
        "prefix": str(target.prefix), "compat_data": str(layout.compat_data), "wineprefix": str(ctx.wp),
        "proton": str(proton.path), "voices": str(voices) if voices else None, "voice": voice,
        "sapifix_version": src.version,
    })
    out.line(t("apply.backup_dir", p=env.tilde(session.dir)))
    try:
        for a in plan.actions:
            if a.kind == "voice":
                do_voice(ctx, session, a)
            elif a.kind == "tts":
                do_tts(ctx, session, a)
            elif a.kind == "dll":
                assert dll_bytes is not None
                do_dll(ctx, session, a, dll_bytes, src.version)
            else:
                do_register(ctx, session)
        test = args.voice_test
        if test is None:
            test = prompter.confirm(t("apply.voice_test_q"), default=False)
        if test:
            do_voice_test(ctx, session)
    except (ApplyError, OSError) as e:
        out.step(Step(MISSING, t("apply.failed", err=e), [], t("apply.failed.do")))
        return 1
    out.line(t("apply.undo_hint"))
    out.line()
    out.line(t("apply.after"))
    worst = 0
    for s in check_target(env, target, faugus, args, find_protons(env)):
        out.step(s)
        worst = max(worst, SEVERITY[s.status])
    out.line()
    out.line(t("apply.ingame"))
    for n in plan.notes:
        out.line(n)
    return worst


# --------------------------------------------------------------------------- undo


def load_sessions(env: Env) -> List[Tuple[Path, dict]]:
    root = backups_root(env)
    out = []
    try:
        names = sorted(os.listdir(str(root)))
    except OSError:
        return out
    for n in names:
        m = root / n / "manifest.json"
        if m.is_file():
            try:
                out.append((root / n, json.loads(read_text(m))))
            except (OSError, ValueError):
                continue
    return out


def final_hashes(manifest: dict) -> Dict[str, Optional[str]]:
    """Each file's hash when the apply ended: its last step's sha256_after."""
    final: Dict[str, Optional[str]] = {}
    for step in manifest.get("steps", []):
        for rec in step.get("files", []):
            final[rec["path"]] = rec.get("sha256_after")
    return final


def first_backups(manifest: dict) -> Dict[str, dict]:
    """Each file's earliest record: its backup is the state before the apply."""
    first: Dict[str, dict] = {}
    for step in manifest.get("steps", []):
        for rec in step.get("files", []):
            first.setdefault(rec["path"], rec)
    return first


def restore_record(session_dir: Path, rec: dict, undo: BackupSession) -> None:
    path = Path(rec["path"])
    if path.exists():
        undo.backup(path)
    if rec.get("backup"):
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(path, (session_dir / rec["backup"]).read_bytes())
    elif path.exists():
        path.unlink()


def run_undo(env: Env, args: argparse.Namespace, out: "Printer", prompter: Prompter, runner_factory=None) -> int:
    out.line(t("undo.header", v=VERSION))
    out.line()
    sessions = [(d, m) for d, m in load_sessions(env) if m.get("kind") == "apply"]
    if args.session:
        chosen = [(d, m) for d, m in sessions if d.name == args.session]
        if not chosen:
            out.line(t("undo.no_session", s=args.session))
            return 1
        sdir, manifest = chosen[0]
        if manifest.get("undone"):
            out.line(t("undo.already", when=manifest["undone"].get("at", "?")))
            return 0
    else:
        open_sessions = [(d, m) for d, m in sessions if not m.get("undone") and m.get("steps")]
        if not open_sessions:
            out.line(t("undo.none", p=env.tilde(backups_root(env))))
            return 0
        sdir, manifest = open_sessions[-1]
    out.line(t("undo.session", when=manifest.get("created", "?"), p=env.tilde(sdir)))
    out.line(t("undo.prefix", p=env.tilde(manifest.get("prefix", "?"))))
    layout = PrefixLayout(Path(manifest["prefix"]), "umu", Path(manifest["compat_data"]),
                          Path(manifest["wineprefix"]))
    if blocked_by_processes(env, layout, out):
        return 1

    final = final_hashes(manifest)
    allowed: Dict[str, bool] = {}
    for path, sha in final.items():
        now = sha256_or_none(Path(path))
        if now == sha:
            allowed[path] = True
            continue
        if now is None and sha is not None:
            out.line(t("undo.changed_missing", p=env.tilde(path)))
        allowed[path] = prompter.confirm(t("undo.changed_q", p=env.tilde(path)), default=False)

    steps = list(reversed(manifest.get("steps", [])))
    plan: List[Tuple[str, dict]] = []  # (how, step)
    sysreg = str(Path(manifest["wineprefix"]) / "system.reg")
    for st in steps:
        op = st["op"]
        paths = [r["path"] for r in st.get("files", [])]
        if op in ("register_sapifix", "voice_test"):
            if allowed.get(sysreg, True):
                plan.append(("restore", st))
            elif op == "register_sapifix":
                plan.append(("unregister", st))
            # a kept registry after a voice test needs nothing: the test changed no setting
        elif op == "install_sapifix_dll":
            plan.append(("restore" if allowed.get(paths[0], True) else "keep", st))
        elif op in ("set_platform_tts", "set_default_voice"):
            plan.append(("restore" if allowed.get(paths[0], True) else "surgical", st))
    # Restoring a registry file from a later step's backup and then the earlier one leaves the earliest: fine.
    out.line(t("apply.plan"))
    shown = set()
    for how, st in plan:
        for rec in st.get("files", []):
            key = (how if how != "unregister" else "reg", rec["path"])
            if key in shown or (how == "unregister" and rec["path"] != sysreg):
                continue
            shown.add(key)
            p = env.tilde(rec["path"])
            if how == "restore" and not allowed.get(rec["path"], True):
                out.line("  - " + t("undo.plan.keep", p=p))
            elif how == "restore":
                first = first_backups(manifest)[rec["path"]]
                out.line("  - " + (t("undo.plan.restore", p=p) if first.get("backup") else t("undo.plan.delete", p=p)))
            elif how == "unregister":
                out.line("  - " + t("undo.plan.unregister"))
            elif how == "surgical":
                msg = "undo.plan.voice" if st["op"] == "set_default_voice" else "undo.plan.line"
                out.line("  - " + t(msg, p=p))
            else:
                out.line("  - " + t("undo.plan.keep", p=p))
    if args.dry_run:
        out.line()
        out.line(t("apply.dry_run"))
        return 0
    if not args.yes:
        if not prompter.interactive:
            out.line(t("apply.need_yes"))
            return 1
        if not prompter.confirm(t("undo.confirm"), default=True):
            out.line(t("apply.cancelled"))
            return 1

    undo = BackupSession(env, "undo", {"undoes": sdir.name, "prefix": manifest["prefix"],
                                        "wineprefix": manifest["wineprefix"]})
    problems = False
    done_restore: set = set()
    kept: set = set()
    for how, st in plan:
        try:
            if how == "restore":
                for rec in st.get("files", []):
                    if not allowed.get(rec["path"], True):
                        if rec["path"] not in kept:
                            kept.add(rec["path"])
                            out.line(t("undo.kept", p=env.tilde(rec["path"])))
                        continue
                    restore_record(sdir, rec, undo)
                    done_restore.add(rec["path"])
                if st["op"] == "install_sapifix_dll":
                    for d in reversed(st.get("created_dirs", [])):
                        try:
                            os.rmdir(d)  # only if empty
                        except OSError:
                            pass
            elif how == "surgical":
                rec = st["files"][0]
                path = Path(rec["path"])
                undo.backup(path)
                if st["op"] == "set_platform_tts":
                    new, _ = set_platform_tts_text(read_latin1(path), restore=(True, st.get("line_before")))
                else:
                    new, _ = set_default_voice_text(read_latin1(path), dict(st.get("tokens_before", {})))
                atomic_write(path, new.encode("latin-1"))
                out.line(t("undo.reverted", p=env.tilde(path)))
            elif how == "unregister":
                problems |= not undo_unregister(env, out, prompter, manifest, layout, undo, runner_factory)
            else:
                for rec in st.get("files", []):
                    out.line(t("undo.kept", p=env.tilde(rec["path"])))
                problems = True
        except (ApplyError, OSError) as e:
            out.step(Step(MISSING, t("apply.failed", err=e), []))
            problems = True
    for p in sorted(done_restore):
        rec = first_backups(manifest)[p]
        out.line((t("undo.restored", p=env.tilde(p)) if rec.get("backup") else t("undo.deleted", p=env.tilde(p))))
    manifest["undone"] = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "by": undo.dir.name, "complete": not problems}
    atomic_write(sdir / "manifest.json", (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    out.line()
    out.line(t("undo.partial") if problems else t("undo.done", p=env.tilde(undo.dir)))
    return 1 if problems else 0


def undo_unregister(env: Env, out: "Printer", prompter: Prompter, manifest: dict, layout: PrefixLayout,
                    undo: BackupSession, runner_factory) -> bool:
    proton = inspect_proton(Path(manifest["proton"]))
    if proton is None:
        out.line(t("undo.no_proton", p=env.tilde(manifest["proton"])))
        return False
    wp = Path(manifest["wineprefix"])
    if not sapifix_any_registration(Registry.load(wp / "system.reg"), wp):
        out.line(t("undo.plan.nothing_registered"))
        return True
    if not sapifix_dll_target(wp).is_file():
        out.line(t("undo.dll_needed"))
        return False
    voices = Path(manifest["voices"]) if manifest.get("voices") else None
    runner = (runner_factory or ProtonRunner)(env, proton, layout, voices)
    ctx = Ctx(env, out, prompter, Target(layout.given, "manual"), layout, proton, voices, runner)
    out.line(t("undo.unregistering", s=REGSVR32_TIMEOUT))
    res, registered, log = run_regsvr32(ctx, undo, unregister=True)
    if registered or (res.code != 0 and not res.timed_out):
        out.line(t("undo.unreg_failed", code=res.code, log=env.tilde(undo.dir / log)))
        return False
    out.line(t("undo.unregistered"))
    return True


# --------------------------------------------------------------------------- report


def os_release(env: Env) -> str:
    for path in ("/etc/os-release", "/usr/lib/os-release"):
        try:
            text = read_text(env.sys_path(path), 65536)
        except OSError:
            continue
        values = dict(re.findall(r'^([A-Z_]+)="?([^"\n]*)"?$', text, re.MULTILINE))
        name = values.get("PRETTY_NAME") or " ".join(x for x in (values.get("NAME"), values.get("VERSION_ID")) if x)
        if name:
            return name
    return "unknown"


def identity(env: Env) -> Tuple[Optional[str], Optional[str]]:
    """The user name and host name, only so that report can take them out."""
    user = env.environ.get("USER") or env.environ.get("LOGNAME")
    if not user:
        try:
            import pwd
            user = pwd.getpwuid(os.getuid()).pw_name
        except (ImportError, KeyError):
            user = None
    try:
        host: Optional[str] = socket.gethostname()
    except OSError:
        host = None
    return user, host


def scrub(env: Env, text: str) -> str:
    """No personal data: home -> ~, user name -> <user>, host name -> <host>, no PIDs."""
    for home in sorted({str(env.home), realpath(env.home)}, key=len, reverse=True):
        text = re.sub(r"%s(?=$|[/\s\"')])" % re.escape(home), "~", text, flags=re.MULTILINE)
    user, host = identity(env)
    if user and len(user) >= 2:
        # As a path component (/run/media/<user>/..., C:\users\<user>\...) or a word on its own.
        text = re.sub(r"(?<=[/\\])%s(?=$|[/\\\s\"')])" % re.escape(user), "<user>", text, flags=re.MULTILINE)
    if host and len(host) >= 3:
        text = re.sub(r"(?<![\w.-])%s(?![\w-])" % re.escape(host), "<host>", text)
    text = re.sub(r" \(PIDs? [0-9, ]+\)", "", text)
    text = re.sub(r"\bPID \d+", "PID <n>", text)
    return text


def run_report(env: Env, args: argparse.Namespace, out: "Printer") -> int:
    """A read-only diagnostic report to paste into a bug report."""
    faugus = discover_faugus(env)
    all_protons = find_protons(env)
    lines = ["wow-tts-fix report", "",
             "wow-tts-fix:   %s" % VERSION,
             "Python:        %s (%s)" % (platform.python_version(), platform.python_implementation()),
             "Distribution:  %s" % os_release(env),
             "Kernel:        %s" % platform.release(),
             "Locale:        %s" % ", ".join("%s=%s" % (k, env.environ[k]) for k in ("LC_ALL", "LC_MESSAGES", "LANG")
                                             if env.environ.get(k)) or "-"]
    if faugus:
        for fi in faugus:
            lines.append("Faugus:        %s (%s)" % (fi.version or "unknown version", fi.kind))
    else:
        lines.append("Faugus:        not found")
    for target in select_targets(env, faugus, args.prefix):
        layout = detect_layout(target.prefix)
        if not layout.is_proton:
            continue
        loc = locate_proton(env, target, layout, args.proton)
        info = inspect_proton(loc.path) if loc.path else None
        if info is None:
            lines.append("Proton:        not found (%s)" % (loc.problem or "?"))
        else:
            lines.append("Proton:        %s (%s), protontts: %s" % (info.name, info.version or "?",
                                                                   "yes" if info.tts_capable else "no"))
    capable = ["%s (%s)" % (p.name, p.version or "?") for p in all_protons if p.tts_capable]
    lines.append("TTS Protons:   %s" % (", ".join(capable) or "none"))
    lines.append("SapiFix:       pinned v%s, SHA256 %s" % (SAPIFIX_VERSION, SAPIFIX_DLL_SHA256))
    lines.append("")
    buf = io.StringIO()
    run_check(env, args, Printer(buf, color=False))
    lines.extend(buf.getvalue().splitlines()[2:])  # without the check's own header
    out.line(scrub(env, "\n".join(lines)).rstrip())
    return 0


# --------------------------------------------------------------------------- wizard


def print_summary(env: Env, steps: List[Step], out: "Printer") -> None:
    """One line per step, and what to do for the ones that are not OK."""
    for s in steps:
        out.step(Step(s.status, s.title, [], s.action if s.status != OK else None))


def run_wizard(env: Env, args: argparse.Namespace, out: "Printer", prompter: Prompter,
               runner_factory=None, fetch=fetch_url) -> int:
    out.line(t("wizard.header", v=VERSION))
    out.line(t("wizard.intro"))
    out.line()
    faugus = discover_faugus(env)
    if not faugus and args.prefix is None:
        out.line(t("wizard.no_faugus"))
        out.line(t("wizard.issues", url=ISSUES_URL))
        return 1
    target, faugus = choose_target(env, args, out, prompter)
    if target is None:
        out.line(t("wizard.issues", url=ISSUES_URL))
        return 1
    if target.source == "manual":
        out.line(t("wizard.not_faugus", p=env.tilde(target.prefix)))
        out.line(t("wizard.issues", url=ISSUES_URL))
        return 2
    print_target_header(env, target, out)
    proc_title = t("proc.title")
    while True:
        steps = check_target(env, target, faugus, args, find_protons(env))
        # Running programs only matter if there is something to do: they block apply, not the check.
        proc = next((s for s in steps if s.title == proc_title and s.status != OK), None)
        others = [s for s in steps if s.title != proc_title]
        todo = [s for s in others if s.status != OK]
        out.line()
        print_summary(env, others, out)
        if any(s.status == IMPOSSIBLE for s in steps):
            out.line()
            out.line(t("wizard.impossible"))
            out.line(t("wizard.details"))
            return 2
        if not todo:
            out.line()
            out.line(t("summary.ok"))
            if proc is not None:
                out.line(t("wizard.running_note"))
            out.line(t("apply.ingame"))
            return 0
        if proc is None:
            out.line()
            break
        out.step(Step(proc.status, proc.title, proc.details[:-1]))  # the programs, without the apply note
        out.line()
        out.line(t("wizard.close_first"))
        if not prompter.interactive or not prompter.pause(t("wizard.press_enter")):
            return 1
    if not prompter.interactive:
        out.line(t("wizard.no_terminal"))
        return 1
    out.line(t("wizard.will_apply"))
    out.line()
    code = run_apply(env, args, out, prompter, runner_factory, fetch, chosen=(target, faugus))
    if code == 0:
        out.line(t("summary.ok"))
    return code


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
    p.add_argument("--lang", choices=("hu", "en"), help="message language (default: from LC_ALL, LC_MESSAGES, "
                                                         "LANG)", **d)
    return p


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wow-tts-fix",
        description="Good-quality World of Warcraft text-to-speech on Linux (Proton Voice + winePlatformTTS + "
                    "SapiFix). Without a command it runs a wizard: check, summary, then apply after asking.",
        epilog="Supports Faugus Launcher only in this version. Help and bug reports: " + ISSUES_URL,
        parents=[_common_options(False)],
    )
    common = _common_options(True)
    parser.add_argument("--version", action="version", version="%(prog)s " + VERSION)
    sub = parser.add_subparsers(dest="command")
    parser.set_defaults(voice=None, sapifix_version=SAPIFIX_VERSION, sapifix_zip=None, yes=False,
                        voice_test=None, session=None)
    for name, text in (("check", "read-only: show what is set up and what is missing"),
                       ("apply", "set up what is missing (with backups)"),
                       ("undo", "undo the last apply"),
                       ("report", "read-only: a diagnostic report to paste into a bug report (English, no "
                                  "personal data)")):
        sp = sub.add_parser(name, help=text, parents=[common])
        if name == "apply":
            sp.add_argument("--voice", choices=("female", "male", "keep"),
                            help="default SAPI voice: female (libritts-r 14), male (libritts-r 3) or keep")
            sp.add_argument("--sapifix-version", metavar="VERSION",
                            help="%s (tested, default) or latest (not tested)" % SAPIFIX_VERSION)
            sp.add_argument("--sapifix-zip", type=Path, metavar="FILE",
                            help="use this downloaded QuestToSpeechVoices-Linux.zip (offline)")
            sp.add_argument("--voice-test", dest="voice_test", action="store_const", const=True,
                            help="play the voice test at the end without asking")
            sp.add_argument("--no-voice-test", dest="voice_test", action="store_const", const=False,
                            help="no voice test")
        if name == "undo":
            sp.add_argument("--session", metavar="NAME", help="the backup to undo (default: the last apply)")
        if name in ("apply", "undo"):
            sp.add_argument("-y", "--yes", action="store_true", help="do not ask before changing files")
    return parser


def main(argv: Optional[Sequence[str]] = None, env: Optional[Env] = None) -> int:
    global LANG
    env = env or Env.from_os()
    args = build_parser().parse_args(argv)
    LANG = detect_lang(env.environ, args.lang)
    if not getattr(args, "sapifix_version", None):
        args.sapifix_version = SAPIFIX_VERSION
    for opt in ("prefix", "proton", "voices", "sapifix_zip"):
        value = getattr(args, opt)
        if value is not None:
            setattr(args, opt, Path(expand(env, str(value))))
    out = Printer(environ=env.environ)
    command = args.command
    if args.dry_run and command not in ("apply", "undo"):
        print(t("dry_run_only_apply"), file=sys.stderr)
        return 2
    if command == "report" and args.lang is None:
        LANG = "en"  # anyone reading the bug report can read it
    prompter = Prompter(interactive=sys.stdin.isatty(), assume_yes=args.yes, out=out.stream)
    try:
        if command == "apply":
            return run_apply(env, args, out, prompter)
        if command == "undo":
            return run_undo(env, args, out, prompter)
        if command == "report":
            return run_report(env, args, Printer(out.stream, color=False))
        if command is None:
            return run_wizard(env, args, out, prompter)
        return run_check(env, args, out)
    except KeyboardInterrupt:
        print(t("apply.cancelled"), file=sys.stderr)
        return 130
    except Exception as e:  # noqa: BLE001 - a beginner should see a clear line, not a traceback
        if env.environ.get("WOW_TTS_FIX_DEBUG"):
            raise
        print(t("error.internal", err="%s: %s" % (type(e).__name__, e)), file=sys.stderr)
        return EXIT_INTERNAL


if __name__ == "__main__":
    sys.exit(main())

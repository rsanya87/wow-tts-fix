# wow-tts-fix

**English** · [Magyar](README.hu.md)

Good-quality text-to-speech for World of Warcraft on Linux. In-game, the combat audio alerts, the chat
and the screen narrator speak with a natural Proton Voice instead of the robotic built-in voice.

wow-tts-fix automates a tested manual guide ([English](docs/wow-tts-proton-setup-en.pdf),
[Hungarian](docs/wow-tts-proton-setup-hu.pdf)). It checks what is already set up, backs up every file it
changes, asks before it changes anything, and can undo everything.

> **This version supports only [Faugus Launcher](https://github.com/Faugus/faugus-launcher).**
> Steam, Lutris and Heroic are planned for 0.4. See [Launchers](#launchers).

## What it does

In the Wine prefix where Battle.net and WoW are installed:

1. **Default voice:** sets the default speech voice to the Proton Voice *libritts-r 14* (female) or
   *libritts-r 3* (male), or leaves it as it is. Only the `DefaultDefaultTokenId` lines in `system.reg`
   change.
2. **winePlatformTTS:** writes `SET winePlatformTTS "1"` into the `WTF/Config.wtf` of every WoW flavor
   (`_retail_`, `_classic_`, ...). Without it, WoW uses its own robotic voices.
3. **SapiFix:** downloads [SapiFix](https://github.com/androosio/quest-to-speech-engine) v1.4.0 (the
   tested version, checked by SHA256), takes only `sapifix.dll` out of the zip and copies it to
   `C:\Program Files\SapiFix`. Without it the Proton voices show up in WoW but stay silent, or only say
   "start" … "end". The QuestToSpeech `install.sh` is never run.
4. **Registration:** registers `sapifix.dll` with `regsvr32`, run through `proton run` with the same
   Proton and voice files that Faugus uses.

## Requirements

- Linux with Python 3.8 or newer (`python3`). Most distributions have it preinstalled.
- [Faugus Launcher](https://github.com/Faugus/faugus-launcher), with Battle.net and WoW installed in a
  Faugus prefix. Start WoW once from Faugus and close it, so that its `Config.wtf` exists.
- A Proton build with Proton Voice support (protontts), selected for that game in Faugus:
  - [Proton-CachyOS](https://github.com/CachyOS/proton-cachyos): tested;
  - Valve's Proton Experimental / Proton Hotfix: protontts is detected, not tested. Valve's Proton has
    it since 10.0.
- The Proton Voice Files. Faugus downloads them by itself the first time it starts a game with Proton
  ("Downloading Proton Voice Files..."), into `~/.local/share/faugus-launcher/voices`.
- An internet connection for the SapiFix download. Offline, use `--sapifix-zip` (see below).

## Download and run

Close WoW and Battle.net completely first (Battle.net also from the system tray).

Download the script from the latest release:

```
curl -LO https://github.com/rsanya87/wow-tts-fix/releases/latest/download/wow-tts-fix.py
```

Run it:

```
python3 wow-tts-fix.py
```

Without parameters it runs as a wizard:

1. It checks everything; this changes nothing.
2. It shows a short summary.
3. If something is missing, it shows what it would do and asks before doing it.

If you want to check the file you downloaded, compare this checksum with the one shown for
`wow-tts-fix.py` on the release page:

```
sha256sum wow-tts-fix.py
```

After setting it up, in WoW go to **Options → Accessibility → Audio Assist**. Choose
*Proton Voice - English (United States) - libritts-r 14* (female) or *... libritts-r 3* (male) in:

1. **Combat Audio Alerts → Combat Speaker Voice**: what most players use;
2. **Chat Text to Speech** (*Configure Text to Speech*): reads the chat aloud;
3. **Screen Narrator → Screen Narrator Voice**.

### Commands

| Command | What it does |
|---|---|
| `python3 wow-tts-fix.py` | Wizard: check, summary, then set up what is missing (asks first). |
| `python3 wow-tts-fix.py check` | Shows what is set up and what to do. Only reads. |
| `python3 wow-tts-fix.py apply` | Sets up what is missing (shows the plan and asks first). |
| `python3 wow-tts-fix.py undo` | Undoes the last `apply`. |
| `python3 wow-tts-fix.py report` | Diagnostic report for a bug report. Only reads. |

Useful options:

- `--dry-run` (`apply`, `undo`): shows what would be done and changes nothing.
- `--voice female|male|keep` and `--yes` (`apply`): no questions, for scripts.
- `--voice-test` (`apply`): reads a sentence aloud after the setup.
- `--sapifix-zip FILE` (`apply`): uses an already downloaded `QuestToSpeechVoices-Linux.zip` (its SHA256
  is still checked).
- `--prefix`, `--proton`, `--voices`: give the paths by hand if they are not found.
- `--lang hu|en`: the language of the messages. Without it, the system language decides.

`python3 wow-tts-fix.py --help` and `python3 wow-tts-fix.py apply --help` list all options.

## What it changes, and how to undo it

It changes only these files, all inside the game's prefix:

- `system.reg`: the default voice lines, and the SapiFix registration that `regsvr32` writes;
- `WTF/Config.wtf` in each WoW flavor: the `winePlatformTTS` line;
- `drive_c/Program Files/SapiFix/sapifix.dll`: a new file.

Before changing anything it saves a copy of each file under `~/.local/state/wow-tts-fix/backups/`, in a
folder named after the date and time. That folder also gets a `manifest.json` (which file, the SHA256
before and after, which step) and the logs of `regsvr32`. The downloaded zip is kept in
`~/.cache/wow-tts-fix/`.

To undo the last `apply`:

```
python3 wow-tts-fix.py undo
```

If one of the files changed since `apply` (for example because you played in the meantime), `undo` asks
first. If you keep the newer file, it takes back only its own changes in it.

While WoW, Battle.net or the prefix's wineserver is running, `apply` and `undo` change nothing. The tool
only ever stops processes that it started itself.

## Troubleshooting

Start with the check. It tells you for each step what is wrong and what to do:

```
python3 wow-tts-fix.py check
```

| Symptom | Cause and fix |
|---|---|
| Only "US male / US female" can be chosen, the voice is robotic | `winePlatformTTS` is off in that WoW flavor. Run `apply` with the game closed (or type `/console winePlatformTTS 1` in the chat), then restart the game. |
| The Proton voices are listed, but nothing is heard | SapiFix is missing or not registered in this prefix. Run `apply`. |
| The voice only says "start" … "end" | SapiFix does not sit between WoW and SAPI (missing or failed registration). This is the symptom of a Proton bug that SapiFix works around. Run `apply` to register it again. |
| A registry change came back undone | WoW or Battle.net was running during the change and the wineserver wrote the registry back. Close both and run `apply` again (it refuses while they run). |
| There is no ProtonTTS token in `system.reg` | The Proton Voice Files are not downloaded, or the prefix has not run from Faugus yet. Start the game once from Faugus, close it, and run the tool again. |

The SapiFix log, for digging deeper: `drive_c/users/steamuser/AppData/Local/SapiFix/sapifix.log` inside
the prefix.

Still stuck? [Open an issue](https://github.com/rsanya87/wow-tts-fix/issues/new/choose) and paste the
output of this command into it:

```
python3 wow-tts-fix.py report
```

The report is in English and leaves out personal data: your home folder shows as `~`, and it contains no
user name, host name or process IDs. Please still read it before you post it.

## Launchers

| Launcher | Status |
|---|---|
| Faugus Launcher | Supported, tested |
| Steam | Not supported yet (planned for 0.4) |
| Lutris | Not supported yet (planned for 0.4) |
| Heroic | Not supported yet (planned for 0.4) |
| Plain Wine (without Proton) | Not possible: plain Wine has no Proton Voice (protontts) |

The read-only `check` can also look at another Proton prefix (`--prefix`), but `apply` changes only Faugus
prefixes.

## Tested environment

- Tested by hand on CachyOS with Faugus Launcher 2.6.5, Proton-CachyOS and SapiFix v1.4.0 (December 2026):
  in an existing Faugus prefix, the earlier manual setup was undone first, then `apply` ran. After it,
  in `_forever_` the chat reading and every Combat Audio Alerts option speak with the Proton Voice, and
  `_retail_` speaks with it too. The classic flavors were not tried. This is the only tested setup.
- The automated tests run on Python 3.8, Ubuntu 22.04, Debian 12, Fedora, openSUSE Tumbleweed and Arch.
  They use test prefixes only, never a real game.

## Acknowledgements

- [Quest To Speech](https://github.com/androosio/quest-to-speech-engine) by androosio, for
  **SapiFix**, which makes the Proton voices actually speak in WoW. wow-tts-fix does not ship SapiFix: it
  downloads the original release from that project.
- [Faugus Launcher](https://github.com/Faugus/faugus-launcher), which runs the game and provides the
  Proton Voice Files.
- [Proton-CachyOS](https://github.com/CachyOS/proton-cachyos) and Proton's Proton Voice (protontts).
- The [Piper](https://huggingface.co/rhasspy/piper-voices) voices (`en_US-libritts_r-medium`).

## License

[MIT](LICENSE). SapiFix is not part of wow-tts-fix: it is downloaded from its own project, under that
project's license (GPL-3.0).

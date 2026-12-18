# Changelog

## Unreleased

## 0.3.0 - 2026-12-18

The first release. It supports Faugus Launcher only; Steam, Lutris and Heroic are planned for 0.4.

### Added
- Running without parameters starts a wizard: it checks everything, shows a short summary and, if
  something is missing, asks and then runs `apply`. If the prefix is not a Faugus prefix, it says so and
  points to the issue tracker.
- `report`: a read-only diagnostic report for bug reports, with the program, Python, distribution,
  Faugus and Proton versions and every check step. English by default (`--lang` overrides). The home
  folder is shown as `~`, and the user name, host name and process IDs are left out.
- `README.md` (English) and `README.hu.md` (Hungarian).
- A bug report issue form that asks for the `report` output.
- The MIT license (`LICENSE`, and a license header in `wow-tts-fix.py`, which is released on its own).
- `--lang hu|en`, before or after the command; it overrides the environment.
- `ci/run-containers.sh`: the tests and a check on a fixture prefix in Podman containers (python:3.8,
  Ubuntu 22.04, Debian 12, Fedora, openSUSE Tumbleweed, Arch), with no network while they run.
- `ci/check_on_fixture.py`: builds a fixture prefix and runs the real `check` command on it.
- GitHub Actions CI on the same matrix.
- The tests refuse any network access, so every SapiFix download is mocked.

### Changed
- The Proton step is called "Proton with Proton Voice support (protontts)". When it is not possible, it
  names the builds: Proton-CachyOS (tested), or Valve's Proton Experimental / Proton Hotfix (protontts
  detected, not tested; Valve's Proton has it since 10.0). The READMEs list them as prerequisites.
- The undo hints say `python3 wow-tts-fix.py undo`, the way the README runs the tool.
- The message language follows the POSIX order: the first non-empty of `LC_ALL`, `LC_MESSAGES`, `LANG`;
  Hungarian for `hu`/`hu_*`, English otherwise (also for `C` and `POSIX`).

### Fixed
- The in-game hint after `apply` (and in the READMEs) points to Options → Accessibility → Audio Assist:
  first Combat Audio Alerts → Combat Speaker Voice, then Chat Text to Speech and Screen Narrator.
- The wizard no longer asks to close WoW and Battle.net when there is nothing to do: it says everything
  is set up and only notes that system.reg may be up to ~30 s behind while the wineserver runs.
- English messages with a count use the singular for one ("1 game entry", "PID 77" but "PIDs 77, 78").
- A registration that failed by timing out says "exit code: timed out" ("kilépési kód: időtúllépés")
  instead of "exit code timeout".
- A test's fake `proton` script used `echo`, which dash (Debian's `/bin/sh`) mangles on backslashes.

## 0.2.0 - 2026-12-18

### Added
- `apply` (Faugus prefixes only for now): runs the check first; changes nothing while WoW, Battle.net, its
  Agent or the prefix's wineserver runs; backs every file up under `~/.local/state/wow-tts-fix/backups/`
  with a `manifest.json` (path, SHA256 before/after, operation), written after each step.
  - Default SAPI voice: asks (female 14 / male 3 / keep) or `--voice female|male|keep`; only the
    `DefaultDefaultTokenId` lines change, checked afterwards.
  - `SET winePlatformTTS "1"` in every game folder found, keeping the file's line ends; without a
    `Config.wtf` it asks to start the game once.
  - SapiFix v1.4.0 from its pinned URL with zip and DLL SHA256 checks, only `sapifix.dll` read from the zip;
    `--sapifix-zip FILE` for offline use, `--sapifix-version latest` with a warning; `osslsigncode verify`
    when it is installed.
  - `regsvr32 /s` through `proton run` with the guide's variables, a timeout and a process group of its own;
    success = exit code 0 and the TreatAs keys in `system.reg` after `wineserver -k` for this prefix only.
  - Optional voice test with the guide's VBS (asked, or `--voice-test` / `--no-voice-test`); the script is
    deleted afterwards.
  - Idempotent: a second run says everything is set up. `--dry-run` writes nothing. `--yes` for no
    questions.
- `undo`: replays the last (or `--session NAME`) apply backwards; files changed since the apply are asked
  about, and if kept, only our own changes are reverted (the winePlatformTTS line, the
  `DefaultDefaultTokenId` lines, `regsvr32 /u`). The state before the undo is backed up too.
- Tests for apply, undo, dry-run, idempotency and the Proton runner (with a fake `proton` script).

### Changed
- The check's Proton, voices and registry logic is shared with apply/undo.

## 0.1.0 - 2026-12-18

### Added
- `PLAN.md`: the plan for the whole tool (check/apply/undo/report, launcher phases, test strategy), with the
  Faugus 2.6.5, umu-launcher 1.4.4, Proton and SapiFix v1.4.0 facts it is built on and where they come from.
- `wow-tts-fix.py check`: read-only check, step by step OK / MISSING / NOT POSSIBLE / WARNING, with what to do
  for each problem. Hungarian when `LANG` is `hu_*`, English otherwise.
  - Faugus Launcher discovery (native and Flatpak): `games.json`, `config.json`, runner resolution, voices folder.
  - Prefix layout and `STEAM_COMPAT_DATA_PATH` (umu `pfx -> .` vs Steam `compatdata/<id>/pfx`); plain Wine
    prefixes are reported as not possible (no protontts).
  - Proton search (Steam `compatibilitytools.d` native/Flatpak/snap, system `compatibilitytools.d`,
    `steamapps/common/Proton*` in every Steam library); TTS capability = `protontts.*` files.
  - Proton Voice Files, ProtonTTS voice tokens and `DefaultDefaultTokenId` in `system.reg`.
  - WoW install folders from the registry `InstallPath`, the default place and the prefix's `dosdevices`
    drives; every game folder (`_retail_`, `_classic_`, ...) and its `winePlatformTTS`.
  - SapiFix: DLL in `C:\Program Files\SapiFix`, SHA256 against the pinned v1.4.0, and its registration
    (SpVoice/SpStream `TreatAs` -> `InprocServer32` = `sapifix.dll`).
  - Running wineserver (matched by its server folder), Battle.net, Agent and WoW processes of the prefix.
  - Overrides: `--prefix`, `--proton`, `--voices`.
- pytest suite on fixture prefixes only, including a test that the check writes nothing.

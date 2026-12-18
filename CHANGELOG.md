# Changelog

## Unreleased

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

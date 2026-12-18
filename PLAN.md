# wow-tts-fix – terv

Egyfájlos Python 3.8+ eszköz (`wow-tts-fix.py`, csak standard library), ami a
`docs/wow-tts-proton-setup-hu.pdf` kézi útmutató lépéseit automatizálja:
Proton Voice Files + alapértelmezett SAPI-hang + `winePlatformTTS 1` + SapiFix.

## Parancsok

| Parancs | Mit csinál | Ír? |
|---|---|---|
| (nincs) | Interaktív varázsló: felderít → összefoglal → rákérdez → `apply` → ellenőriz | igen, jóváhagyás után |
| `check` | Lépésenként OK / HIÁNYZIK / NEM LEHETSÉGES (+ FIGYELEM), minden hiánynál teendővel | **nem** |
| `apply` | Elvégzi a hiányzó lépéseket, mentés és manifest után | igen |
| `undo` | Az utolsó (vagy megadott) `apply` visszaállítása a manifest alapján | igen |
| `report` | Másolható diagnosztikai jelentés hibabejelentéshez (útvonalak, verziók, állapotok; a felhasználónév kitakarva) | **nem** |

Kézi felülírások minden parancshoz: `--prefix DIR`, `--proton DIR`, `--voices DIR`;
`apply`/`undo`-hoz `--dry-run` (csak kiírja, mit tenne). Nyelv: magyar, ha a `LANG`
`hu_*`, egyébként angol.

## Felderítés (a check alapja, minden más mód is ezt használja)

### Faugus (1. fázis) – a 2.6.5-ös forrásból kiderítve
Tesztelt verzió: **Faugus Launcher 2.6.5** (CachyOS csomag, natív). A Flatpak-út a
forrásból van levezetve, de nincs kipróbálva.

- Natív: adat `$XDG_DATA_HOME/faugus-launcher` (alap `~/.local/share/faugus-launcher`),
  konfig `$XDG_CONFIG_HOME/faugus-launcher` (alap `~/.config/faugus-launcher`).
- Flatpak (`io.github.Faugus.faugus-launcher`): ugyanez a
  `~/.var/app/io.github.Faugus.faugus-launcher/{data,config}/faugus-launcher` alatt
  (a Flatpak az `XDG_*_HOME`-ot oda irányítja; `path_manager.py`).
- Játékbejegyzések: `games.json` (JSON-lista), mezők: `gameid`, `title`, `path`
  (exe), `prefix`, `runner`, `launch_arguments`. A `prefix` és `path` értékében lehet
  `~` és `$VAR` (`core.expand_path`).
- Runner feloldása (`core.resolve_game_runner`, `core.resolve_protonpath`,
  `path_manager.find_compatibilitytool`):
  - `"Default"` → `config.json` `default-runner` (gyári alap: `Proton-CachyOS Latest`);
  - `"Proton-CachyOS (System)"` → `<XDG_DATA_DIRS>/steam/compatibilitytools.d/proton-cachyos-slr`;
  - minden más név → `~/.local/share/Steam/compatibilitytools.d/<név>`, majd a Flatpak
    Steam `~/.var/app/com.valvesoftware.Steam/.local/share/Steam/compatibilitytools.d/<név>`;
  - `umu-*`, `Linux-Native`, `Steam`: nem Proton-runner → NEM LEHETSÉGES.
- Alapprefix: `config.json` `default-prefix` (gyári alap `~/Faugus`).
- Proton Voice Files: `<adatmappa>/voices/en_US-libritts_r-medium.onnx` és `.onnx.json`
  (`components.py`). A Faugus indításkor `PROTON_VOICE_FILES=<adatmappa>/voices`-t
  állít (`runner.py`), ezt a `protontts.so` olvassa (`getenv("PROTON_VOICE_FILES")`).
- Indítás: `umu-run` a `WINEPREFIX=<prefix>` és `PROTONPATH=<proton>` változókkal.
- Hibatűrés: ha a `config.json` nem olvasható, a gyári alapokkal megyünk tovább; ha a
  `games.json` hiányzik vagy más formátumú, a `default-prefix` mappáit pásztázzuk.
  Mindig felülírható: `--prefix`, `--proton`, `--voices`.

### Prefix és STEAM_COMPAT_DATA_PATH – az umu-launcher 1.4.4 forrásából
Az `umu_run.setup_pfx` a `WINEPREFIX` mappába egy `pfx -> .` symlinket tesz, és
`STEAM_COMPAT_DATA_PATH = WINEPREFIX`-et ad a Protonnak. Ebből:

| Elrendezés | Felismerés | `STEAM_COMPAT_DATA_PATH` | Wine-prefix (system.reg helye) |
|---|---|---|---|
| umu/Faugus | `P/pfx` symlink, ami `P`-re mutat | `P` | `P` |
| Steam compatdata | `P/pfx/` valódi mappa | `P` | `P/pfx` |
| Steam, pfx-et adtak meg | `P` neve `pfx`, a szülőben `version` | `P/..` | `P` |
| Sima Wine | `system.reg` van, de se `pfx`, se `version` | – | NEM LEHETSÉGES |

### Proton
Keresési helyek: `compatibilitytools.d` a `~/.steam/root`, `~/.steam/steam`,
`~/.local/share/Steam`, Flatpak Steam (`~/.var/app/com.valvesoftware.Steam/{.local/share,data}/Steam`)
alatt, `/usr/share/steam/compatibilitytools.d`, `/usr/local/share/steam/compatibilitytools.d`,
valamint minden Steam-könyvtár `steamapps/common/Proton*` mappája (`libraryfolders.vdf`).
Proton = van `proton` szkript. TTS-képes = van `protontts.*` a `files/` vagy `dist/` alatt
(Proton-CachyOS-ben: `files/lib/wine/x86_64-{unix,windows}/protontts.{so,dll}`).

### WoW a prefixben
Telepítési gyökerek forrásai (unióként): a registry `InstallPath` értékei
(`HKLM\Software\Wow6432Node\Blizzard Entertainment\World of Warcraft`), az alap
`C:\Program Files (x86)\World of Warcraft`, és a `dosdevices` meghajtók (a `x::` alakú
nyers eszközök kivételével) legfeljebb 2 mélységig keresve egy `World of Warcraft`
nevű vagy `.build.info`-t tartalmazó mappát. Változatmappa: minden `_név_` alakú
almappa, amiben `Wow*.exe` vagy `WTF` van. Mindegyikben a `WTF/Config.wtf`
`SET winePlatformTTS "1"` sora (kis-nagybetű és CRLF tűrő).

### SapiFix – a regisztrált prefix registry-diffjéből és az install.sh-ból kiderítve
A `regsvr32 sapifix.dll` (v1.4.0) a SAPI saját osztályait irányítja át `TreatAs`-szal:
- `CLSID\{96749377-3391-11D2-9EE3-00C04F797396}` (SpVoice) `\TreatAs` →
  `{FE430F78-ED03-4645-8FF9-11E560BC9D08}` („SapiFix Voice”),
- `CLSID\{715D9C59-4442-11D2-9605-00C04F8EE628}` (SpStream) `\TreatAs` →
  `{F8BB12F6-862E-4F04-AB0C-CBF79AE522E2}` („SapiFix Stream”),
- mindkét SapiFix-CLSID `InprocServer32` = `C:\Program Files\SapiFix\sapifix.dll`.

A check verzió-függetlenül nézi: a SpVoice és SpStream `TreatAs` olyan CLSID-re
mutat-e, aminek az `InprocServer32`-je `sapifix.dll`. A DLL SHA256-ja összevetve a
rögzített v1.4.0-val: `7987a9e8714a7b7e73c09eb2efce6e99b0ac2127c2556fef2957dc4939364db5`
(a kiadás `QuestToSpeechVoices-Linux.zip` SHA256-ja:
`02fcf8d522c181cfbe05897ee96b4171e8246b116a3a3acb8ac76510e2edb28d`, a GitHub API
`digest` mezőjéből, és letöltve ellenőrizve).

### Futó folyamatok
- wineserver: a Wine a szervermappát `/tmp/.wine-<uid>/server-<st_dev hex>-<st_ino hex>`
  névvel hozza létre a prefixmappa `stat`-jából, és a wineserver ebbe `chdir`-el. Ezért
  egy wineserver akkor tartozik a prefixhez, ha a `/proc/<pid>/cwd` neve egyezik
  (pontos, symlink- és Flatpak-független). Tartalék: a `WINEPREFIX` /
  `STEAM_COMPAT_DATA_PATH` a `/proc/<pid>/environ`-ból.
- `Battle.net*.exe`, `Agent.exe` (Blizzard-útvonalon), `Wow*.exe`: a `/proc` alapján, a
  prefixhez a környezeti változókkal rendelve.
- Futó wineserver mellett a `system.reg` legfeljebb ~30 mp-es késéssel frissül, ezért a
  check FIGYELMEZTET, az apply pedig semmit nem módosít.

## Ellenőrzött lépések (check)

1. Faugus felderítése (natív/Flatpak, verzió, bejegyzések)
2. WoW/Battle.net prefix kiválasztása, elrendezés, `STEAM_COMPAT_DATA_PATH`
3. Proton runner + TTS-képesség (`protontts.*`)
4. Proton Voice Files (`en_US-libritts_r-medium.onnx` + `.json`)
5. ProtonTTS-tokenek a `system.reg`-ben (`ProtonTTS_libritts-r_3`, `_14`)
6. Alapértelmezett hang (`DefaultDefaultTokenId` a `Speech\Voices` és `Speech_OneCore\Voices` alatt)
7. WoW-változatok és `winePlatformTTS` mindegyikben
8. SapiFix DLL (hely, SHA256) és regisztráció
9. Futó folyamatok

Állapotok: **OK**, **HIÁNYZIK** (teendővel), **NEM LEHETSÉGES** (miért, mi kellene),
**FIGYELEM** (nem hiba, de az apply-t blokkolja vagy bizonytalanná teszi az eredményt).
A 2. lépésben az alapértelmezett hang nem 14 → FIGYELEM, nem hiba (a PDF szerint
kihagyható, ha a férfi hang kell).

Kilépési kód: 0 = minden OK, 1 = van HIÁNYZIK, 2 = van NEM LEHETSÉGES, 3 = belső hiba.

## apply (következő kör)
- Előfeltétel: semmi nem fut a prefixben; minden módosítás előtt mentés a
  `~/.local/state/wow-tts-fix/backups/<időbélyeg>/` alá, `manifest.json`-nal
  (eredeti útvonal, SHA256 előtte/utána, művelet).
- `system.reg`: csak a két `DefaultDefaultTokenId` sor cseréje (a PDF `sed`-jének megfelelően).
- `Config.wtf`: a sor beállítása vagy hozzáadása, az eredeti sorvégekkel.
- SapiFix: letöltés a rögzített v1.4.0 URL-ről, zip- és DLL-SHA256 ellenőrzés,
  kicsomagolás csak a `sapifix.dll`-re (az `install.sh` soha nem fut), másolás, majd
  `regsvr32 /s` a `proton run` úton `timeout`-tal, a saját folyamatcsoportunkban; a végén
  csak a saját indítású folyamatokat állítjuk le. Siker = 0-s kód és a `TreatAs` kulcsok
  megjelenése a `system.reg`-ben (a wineserver leállása után).
- `--dry-run`: mindent kiír, semmit nem ír.

## undo (következő kör)
A manifest fordított sorrendű visszajátszása; a SapiFix-regisztrációt `regsvr32 /u`-val
bontjuk, majd a mentett `system.reg`-et csak akkor állítjuk vissza, ha a jelenlegi hash
még az apply utáni (különben rákérdezünk / figyelmeztetünk).

## Launcher-támogatás fázisokban
1. **Faugus** (natív – tesztelt 2.6.5; Flatpak – nem tesztelt).
2. **Steam** (compatdata/<appid>/pfx, nem Steam-játékként felvett Battle.net), **Lutris**,
   **Heroic**: a konfigformátumokat a saját forrásukból derítjük ki; addig `--prefix`
   és `--proton` kézi megadással működik a check, „nem tesztelt” jelöléssel.
- Sima Wine (Lutris wine-runner, Bottles Wine, `~/.wine`): NEM LEHETSÉGES, mert nincs `protontts`.

## Tesztelési stratégia
- pytest, kizárólag `tmp_path`-ben felépített fixture-prefixekkel (umu-, Steam- és
  sima Wine-elrendezés, minimál `system.reg`, `Config.wtf`, hamis Proton-fa
  `protontts.*`-szal). Valódi prefixhez teszt nem nyúl: a `HOME`, `XDG_*` és a
  `/proc` gyökér a tesztben fixture-re van irányítva.
- Egységtesztek: reg-parser, prefix-elrendezés, runner-feloldás, Config.wtf-olvasó,
  wineserver-szervermappa névképzés, nyelvválasztás.
- A check „csak olvas” garanciája: a teszt a futás előtt és után összeveti a fixture fa
  összes fájljának mtime/hash-ét.
- Kézi elfogadási teszt a tesztelt környezetben (CachyOS, Faugus 2.6.5, Proton-CachyOS),
  valódi prefixen, csak `check` és `report`.

## Állapot
- [x] Projekt alapfájlok, kézi útmutatók a `docs/` alatt
- [x] PLAN.md
- [x] `check` mód (41 pytest-teszt, fixture-prefixeken; Python 3.14-en futtatva, a 3.8-as
  kompatibilitás csak nyelvtani elemzéssel és API-kereséssel ellenőrizve)
  - Elfogadási futás valódi prefixen a tesztelt környezetben (2026-12-18, Faugus 2.6.5,
    Proton-CachyOS cachyos-11.0-20261204-slr): a kézzel beállított lépéseket OK-nak, a
    hiányzót HIÁNYZIK-nak, a futó Battle.netet FIGYELEM-nek jelezte; a futás előtti és utáni
    fájl-pillanatkép egyezett.
- [ ] `report` mód
- [ ] `apply` + mentés/manifest
- [ ] `undo`
- [ ] interaktív varázsló
- [ ] README (magyar + angol)
- [ ] 2. fázis: Steam / Lutris / Heroic

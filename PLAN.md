# wow-tts-fix – terv

Egyfájlos Python 3.8+ eszköz (`wow-tts-fix.py`, csak standard library), ami a
`docs/wow-tts-proton-setup-hu.pdf` kézi útmutató lépéseit automatizálja:
Proton Voice Files + alapértelmezett SAPI-hang + `winePlatformTTS 1` + SapiFix.

## Parancsok

| Parancs | Mit csinál | Ír? |
|---|---|---|
| (nincs) | Varázsló: felderít → rövid összefoglaló → rákérdez → `apply` → ellenőriz (csak Faugus) | igen, jóváhagyás után |
| `check` | Lépésenként OK / HIÁNYZIK / NEM LEHETSÉGES (+ FIGYELEM), minden hiánynál teendővel | **nem** |
| `apply` | Elvégzi a hiányzó lépéseket, mentés és manifest után (egyelőre csak Faugus) | igen |
| `undo` | Az utolsó (vagy megadott) `apply` visszaállítása a manifest alapján | igen |
| `report` | Másolható diagnosztika hibajegyhez: verziók + a check minden lépése; alapból angolul, személyes adat nélkül | **nem** |

Kézi felülírások minden parancshoz: `--prefix DIR`, `--proton DIR`, `--voices DIR`;
`apply`/`undo`-hoz `--dry-run` (csak kiírja, mit tenne) és `--yes`; `apply`-hoz
`--voice female|male|keep`, `--sapifix-version 1.4.0|latest`, `--sapifix-zip FÁJL`,
`--voice-test`/`--no-voice-test`; `undo`-hoz `--session NÉV`. Nyelv: `--lang hu|en`, ha meg van adva (mindent felülír); különben a POSIX-sorrend: az
`LC_ALL`, `LC_MESSAGES`, `LANG` közül az első nem üres dönt: `hu` vagy `hu_*` esetén
magyar, minden más esetben (a `C` és a `POSIX` is) angol.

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

### Valve Proton és protontts – a ValveSoftware/Proton és /wine forrásból, release notes
- A `dlls/protontts` a Valve Wine-fájában 2024-03-06 óta van („protontts: Implement basic
  TTS functionality using Piper”); a `proton_10.0` ágon megvan, a `proton_9.0`-n nincs. A
  Proton repóban a `piper` submodule 2023-11-29 óta épül.
- Release notes: Proton 10.0-1 (2025-04-29) „Included initial work on speech synthesis -
  requires manual installation of Proton Voice Files (steam://install/3086180)”; 10.0-3:
  Diablo 4 képernyőolvasó; 11.0-1: további TTS-javítások.
- Így a Valve Proton 10.0+, a Proton Experimental és a Proton Hotfix is protontts-képes:
  a check ezeket felismeri (OK, „nem tesztelt” megjegyzéssel); csak a Proton-CachyOS
  tesztelt. A Steamen a Proton Voice Files a 3086180-as Steam-alkalmazás (0.4-hez).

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

## apply (kész, 0.2.0; egyelőre csak Faugus-prefixen)
Sorrend: célprefix kiválasztása → teljes check kiírása → kizáró feltételek → terv →
(`--dry-run`: itt vége) → jóváhagyás (`--yes` nélkül, terminálban) → SapiFix beszerzése és
ellenőrzése → futó programok újraellenőrzése → lépések mentéssel → opcionális hangteszt →
check újra.

- **Kizárók:** sima Wine / nem Proton / protontts nélküli Proton (2-es kód); nem
  Faugus-prefix (2); futó wineserver, Battle.net, Agent vagy WoW a prefixben, vagy
  bizonytalan hovatartozású WoW-folyamat (1, semmi nem változik).
- **Mentés:** `$XDG_STATE_HOME/wow-tts-fix/backups/<ÉÉÉÉHHNN-ÓÓPPMM>/` (alap
  `~/.local/state/...`, 0700), `files/NN-<név>` másolatok és `manifest.json`, ami minden
  lépés után kiíródik (összeomlás után is visszavonható). Lépésenként: `op`, és fájlonként
  `path`, `backup`, `sha256_before`, `sha256_after`; plusz a visszavonáshoz kellő adatok
  (`tokens_before`, `line_before`, `created_dirs`, `exit_code`, `log`).
- **Alapértelmezett hang** (`--voice female|male|keep`; terminálban rákérdez, alap: női;
  ha már a női az alapértelmezett, nem kérdez; terminál és `--voice` nélkül: marad):
  csak a `Speech\Voices` és `Speech_OneCore\Voices` `DefaultDefaultTokenId` sora változik,
  a PDF `sed`-jéhez hasonlóan csak az érték végén lévő token; bájtpontos írás
  (latin-1 oda-vissza), atomikus csere, utána újraolvasás. Csak akkor, ha a token létezik.
- **winePlatformTTS:** minden megtalált játékmappában; az első sor átírva, a további
  duplikátumok törölve, vagy a sor a végére kerül, a fájl saját sorvégével. Ha nincs
  `Config.wtf`, nem hozzuk létre: a játék egyszeri indítását kérjük (1-es kód).
- **SapiFix:** alapból a rögzített v1.4.0 (URL, zip- és DLL-SHA256), gyorsítótár:
  `$XDG_CACHE_HOME/wow-tts-fix/` (csak ellenőrzött, rögzített zip). `--sapifix-zip FÁJL`:
  offline, ugyanazokkal az ellenőrzésekkel. `--sapifix-version latest`: a GitHub API-ból,
  „nem tesztelt” figyelmeztetéssel, a zipet az API `digest` mezőjével ellenőrizzük; ha a
  legújabb a v1.4.0, a rögzített hashek érvényesek. A zipből csak a `sapifix.dll` kerül
  olvasásra. `osslsigncode verify`, ha telepítve van: rögzített verziónál a hibája csak
  figyelmeztetés (a hash a döntő), `latest`-nél leállít. Más hashű meglévő DLL-t mentés
  után lecserélünk.
- **Regisztráció:** `proton run C:\windows\system32\regsvr32.exe /s "C:\Program Files\SapiFix\sapifix.dll"`
  a PDF változóival (`STEAM_COMPAT_DATA_PATH`, `STEAM_COMPAT_CLIENT_INSTALL_PATH`,
  `PROTON_VOICE_FILES`; az örökölt `WINEPREFIX` törölve), 60 mp-es timeouttal, saját
  munkamenetben/folyamatcsoportban, a kimenet a mentésmappa naplójába megy. Utána
  `wineserver -k` csak erre a prefixre (`WINEPREFIX`): a Wine forrása szerint (server/
  signal.c, process.c, request.c) ez SIGINT-et küld, a szerver leállítja a klienseit,
  kiírja a registryt (`flush_registry`) és kilép; majd megvárjuk, hogy eltűnjön, és csak
  ezután állítjuk le a saját folyamatcsoportunk maradékát. Előtte a három `.reg` fájlról
  mentés készül. Siker = 0-s kód és a `TreatAs` kulcsok a `system.reg`-ben. Eltérés: ha
  a `proton run` időtúllépéssel ért véget, de a kulcsok megvannak, sikernek vesszük
  figyelmeztetéssel (a PDF szerint a terminál a sikeres regisztráció után beragadhat).
- **Hangteszt** (`--voice-test` / `--no-voice-test`, egyébként rákérdez): a PDF VBS-e
  `C:\wow-tts-fix-voice-test.vbs` néven, `cscript //NoLogo` a `proton run` úton, 30 mp,
  utána a fájl törölve; a `.reg` fájlokról előtte mentés.
- **Idempotens:** ha nincs teendő, „Minden be van már állítva” és nem készül mentés.

## undo (kész, 0.2.0)
Az utolsó (vagy `--session NÉV`) vissza nem vont apply manifestje, fordított sorrendben.
Előbb minden érintett fájl jelenlegi hashét összevetjük az apply végén rögzítettel; ami
megváltozott, arra rákérdezünk („visszaállítsam mégis?”, alap: nem). Minden írás előtt a
jelenlegi állapot is mentésre kerül egy `<…>-undo` mappába.
- Változatlan fájl: visszaállítás a mentésből (a legkorábbi mentés marad a végén, vagyis
  az apply előtti állapot; az apply által létrehozott fájl törlődik, az általa létrehozott
  üres mappa is).
- Megváltozott, és a felhasználó nem kéri a visszaállítást: csak a saját módosításunkat
  bontjuk vissza: a `winePlatformTTS` sort az eredetire (vagy törli), a
  `DefaultDefaultTokenId` sorokat az eredeti tokenre, a SapiFixet `regsvr32 /u`-val (a
  proton run úton, mint az apply).
- Eltérés a kérésben leírt sorrendtől: ha a `system.reg` változatlan, a `regsvr32 /u`
  felesleges, mert a mentés visszaállítása pontosan az apply előtti registryt adja
  vissza; ezért ilyenkor nem futtatunk Protont. A `regsvr32 /u` akkor fut, ha a
  felhasználó megtartja a megváltozott registryt.
- A végén a manifest `undone` mezőt kap; a második undo azt mondja, nincs mit visszavonni.

## report (kész, 0.3.0)
- Fejléc: program-, Python- (verzió és implementáció), disztró- (`/etc/os-release`
  PRETTY_NAME), kernel-, locale-, Faugus- (verzió, natív/Flatpak) és Proton-verzió (a
  célprefix Protonja és az összes protontts-képes Proton), a rögzített SapiFix-verzió és
  -hash; utána a check minden lépése, színek nélkül.
- Alapból angolul, hogy a hibajegyet bárki el tudja olvasni; a `--lang` felülírja.
- Személyes adat nélkül (`scrub`): a home (és a valódi útvonala) helyén `~`, a
  felhasználónév útvonal-elemként `<user>`, a hostnév `<host>`, PID-ek nélkül. Csak olvas.

## Varázsló (kész, 0.3.0; paraméter nélküli futtatás)
- Ha nincs Faugus, vagy a kiválasztott prefix nem Faugus-prefix: kimondja, hogy ez a
  verzió még csak a Faugust támogatja, és a GitHub issue-kra mutat; semmit nem módosít.
- Check, majd rövid összefoglaló: lépésenként egy sor, a nem OK lépéseknél a teendővel.
- NEM LEHETSÉGES lépésnél megáll. Ha nincs teendő, kiírja, hogy minden be van állítva; a
  futó WoW/Battle.net ekkor nem blokkol, csak megjegyzést kap (futó wineserver mellett a
  system.reg ~30 mp-et késhet). Ha van teendő, és a WoW, a Battle.net vagy a prefix
  wineservere fut, megkéri a felhasználót, hogy zárja be őket, és Enterre újra ellenőriz
  (q: kilépés).
- Ha van teendő: elmagyarázza, hogy rákérdezés nélkül semmi nem változik, és minden
  visszavonható, majd az `apply` folyamatát futtatja (hangválasztás, terv, jóváhagyás,
  hangteszt-kérdés) a teljes check újbóli kiírása nélkül. Terminál nélkül csak
  tájékoztat (`apply --yes`). A varázsló nem kap apply-kapcsolókat; azokhoz ott az `apply`.

## Kiadás
- Az első kiadás (0.3.0) csak Faugusszal. A Steam/Lutris/Heroic a 0.4-ben jön.
- A kiadás egyetlen fájl: `wow-tts-fix.py` a GitHub-release eszközeként; a README a
  `releases/latest/download/wow-tts-fix.py` címről töltet le (`curl | bash` nélkül).
- Kiadás csak piszkozatként (draft) készül; a publikálás a karbantartó dolga.
- Ha a `wow-tts-fix.py` a piszkozat elkészülte után változik: a piszkozat célcommitját
  átállítjuk, az eszközt (asset) lecseréljük, és a jegyzetben az SHA256-ot is frissítjük;
  a jegyzet, a GitHub digest és a letöltött fájl hash-ének egyeznie kell.
- README.md (angol) és README.hu.md (magyar), egymásra hivatkozva; hibajelentő
  issue-sablon (`.github/ISSUE_TEMPLATE/bug_report.yml`), ami kéri a report kimenetét.

## Launcher-támogatás fázisokban
1. **Faugus** (natív – tesztelt 2.6.5; Flatpak – nem tesztelt). Első kiadás: 0.3.0.
2. **Steam** (0.4) (compatdata/<appid>/pfx, nem Steam-játékként felvett Battle.net), **Lutris**,
   **Heroic**: a konfigformátumokat a saját forrásukból derítjük ki; addig `--prefix`
   és `--proton` kézi megadással működik a check, „nem tesztelt” jelöléssel.
- Sima Wine (Lutris wine-runner, Bottles Wine, `~/.wine`): NEM LEHETSÉGES, mert nincs `protontts`.

## 0.4: Steam-támogatás (első lépés)

Cél: a Steam-en nem-Steam játékként felvett Battle.net/WoW támogatása (`check`, `apply`,
`undo`), utána Lutris és Heroic. A Steam-út éles tesztje a karbantartó gépén lesz.

### Mit mond a forrás a Proton Voice Files-ról Steam alatt (2026-12-18)
- A protontts a hangmodellt kizárólag a `PROTON_VOICE_FILES` környezeti változó mappájából
  tölti be (`$PROTON_VOICE_FILES/<modell>`); ha a változó nincs beállítva, a naplóba
  „Proton voice files not found.” kerül, és nincs hang (ValveSoftware/wine,
  `experimental_11.0`, `dlls/protontts/unixlib.c`, `tts_voice_load`).
- A Valve `proton` szkriptje (`experimental_11.0`, `proton_11.0`, `proton_10.0`) a
  `PROTON_VOICE_FILES`-t nem állítja be, és a `toolmanifest_x86_64.vdf` sem hivatkozik a
  3086180-ra (csak a futtatókörnyezetre: `require_tool_appid 4183110`). Steam alatt tehát a
  zárt forrású Steam-kliensnek kell átadnia; ez forrásból nem ellenőrizhető.
- Első használatkor a protontts egy `tts-used` jelzőfájlt hoz létre a
  `$STEAM_COMPAT_TRANSCODED_MEDIA_PATH` mappában. Valószínűleg ebből tudja a Steam, hogy a
  játéknak hangfájl kell; ez következtetés, nincs dokumentálva.
- Valve: a Proton 10.0-1 kiadási jegyzete szerint a Proton Voice Files-t kézzel kell
  telepíteni (`steam://install/3086180`). A ValveSoftware/Proton #9735-ben a Valve
  munkatársa is ezt tanácsolta: a Steam-könyvtárban keressük meg a „Proton Voice Files”-t,
  és telepítsük.
- Ugyanott (#9735; nem-Steam parancsikon; Proton Experimental, 10 és 11): a hangfájlok
  telepítve voltak, a `PROTON_VOICE_FILES` mégsem volt beállítva. Egy indítási opció
  segített: `PROTON_VOICE_FILES="<a Proton Voice Files mappája>" %command%`. Ez egyetlen
  felhasználói jelentés, a Valve nem erősítette meg.
- A 3086180 telepítési mappájáról nincs nyilvános metaadat; a karbantartó gépén nincs
  telepítve. A mappát az éles teszten az `appmanifest_3086180.acf` `installdir` mezőjéből
  olvassuk ki.
- Következtetés: nem-Steam Battle.netnél valószínűleg kell az indítási opció. Ezt az
  éles teszt dönti el.

### Éles teszt a karbantartó gépén (a lépéseket ő végzi; tőlünk csak olvasó parancsok)
1. A Steam-könyvtárból a Proton Voice Files (3086180) telepítése; az
   `appmanifest_3086180.acf`-ból a mappa és benne az `.onnx` megkeresése.
2. A Battle.net felvétele nem-Steam játékként, Proton Experimentallal (kényszerített
   kompatibilitási eszközként). Új prefix jön létre: `compatdata/<parancsikon-appid>/pfx`.
3. A Battle.net telepítése, a meglévő WoW-mappa megkeresése a Battle.netben
   („Locate the game”); a WoW egyszeri elindítása, majd bezárása.
4. Futó WoW mellett csak olvasva megnézzük, hogy a `Wow.exe` környezetében
   (`/proc/<pid>/environ`) van-e `PROTON_VOICE_FILES`. Ha nincs, a Steamben beállítjuk az
   indítási opciót (`PROTON_VOICE_FILES="…" %command%`), és megismételjük.
5. `check` → `apply` → játékbeli próba (`_retail_` és `_forever_`) → `undo` → `check`.

### Teendők a programban
- Felderítés: a nem-Steam parancsikonok (`userdata/<id>/config/shortcuts.vdf`, bináris
  VDF) → appid → `compatdata/<appid>`; a kompatibilitási eszköz a `config.vdf`
  `CompatToolMapping`-jéből; natív és Flatpak Steam. A formátumokat dokumentációból vagy
  forrásból derítjük ki, nem találgatjuk.
- Hangfájlok: az `appmanifest_3086180.acf` minden Steam-könyvtárban; ha a játék
  környezetéből hiányzik a `PROTON_VOICE_FILES`, a check pontosan kiírja a bemásolandó
  indítási opciót. A Steam konfigurációját (`localconfig.vdf`) nem írjuk: futó Steam
  mellett felülírná, és nincs rá dokumentált út.
- `apply`: a `proton run` a Steam-prefix `STEAM_COMPAT_DATA_PATH`-jával és a megtalált
  `PROTON_VOICE_FILES`-szal fut; a folyamatellenőrzés a Steam saját folyamatait nem állítja
  le, és nem is vár rájuk.
- A README-kben a Steam ezután „tesztelt” lesz, a Lutris és a Heroic továbbra is „még nem
  támogatott”.

## Tesztelési stratégia
- pytest, kizárólag `tmp_path`-ben felépített fixture-prefixekkel (umu-, Steam- és
  sima Wine-elrendezés, minimál `system.reg`, `Config.wtf`, hamis Proton-fa
  `protontts.*`-szal). Valódi prefixhez teszt nem nyúl: a `HOME`, `XDG_*` és a
  `/proc` gyökér a tesztben fixture-re van irányítva.
- Egységtesztek: reg-parser, prefix-elrendezés, runner-feloldás, Config.wtf-olvasó,
  wineserver-szervermappa névképzés, nyelvválasztás.
- A check „csak olvas” garanciája: a teszt a futás előtt és után összeveti a fixture fa
  összes fájljának mtime/hash-ét.
- Hálózat nélkül: a `tests/conftest.py` minden tesztben letiltja a hálózatot (a
  `fetch_url` és az `urllib.request.urlopen` hibát dob), így minden SapiFix-letöltés
  mockolt; a `proton run` helyett hamis runner vagy hamis `proton` szkript fut.
- `ci/check_on_fixture.py`: fixture-prefixet épít egy ideiglenes mappában, és azon a
  valódi parancssorból futtatja a `check`-et (`--lang en` és `--lang hu`), a várt
  állapotot ellenőrizve.
- Konténerek (`ci/run-containers.sh`, Podman): python:3.8 (a minimális verzió), Ubuntu
  22.04, Debian 12, Fedora, openSUSE Tumbleweed, Arch. A függőségek hálózattal egy helyi
  image-be kerülnek, a tesztek és a fixture-check `--network=none` mellett, csak olvasható
  repó-csatolással futnak.
- GitHub Actions (`.github/workflows/ci.yml`): ugyanez a mátrix konténer-jobokként, pushra
  (main), pull requestre és kézi indításra.
- Kézi elfogadási teszt a tesztelt környezetben (CachyOS, Faugus 2.6.5, Proton-CachyOS),
  valódi prefixen: `check` és `report` a fejlesztő gépén bármikor; `apply`/`undo` csak a
  karbantartó kézi futtatásával.

## Állapot
- [x] Projekt alapfájlok, kézi útmutatók a `docs/` alatt
- [x] PLAN.md
- [x] `check` mód
  - Elfogadási futás valódi prefixen a tesztelt környezetben (2026-12-18, Faugus 2.6.5,
    Proton-CachyOS cachyos-11.0-20261204-slr): a kézzel beállított lépéseket OK-nak, a
    hiányzót HIÁNYZIK-nak, a futó Battle.netet FIGYELEM-nek jelezte; a futás előtti és utáni
    fájl-pillanatkép egyezett.
- [x] `apply` + mentés/manifest, `undo` (0.2.0): 84 pytest-teszt fixture-prefixeken, a
  `proton run` mockolva, a `ProtonRunner` egy hamis `proton` szkripttel valódi
  folyamatként tesztelve. Python 3.14-en futtatva; a 3.8-as kompatibilitás csak
  nyelvtani elemzéssel és API-kereséssel ellenőrizve.
  - [x] Éles teszt valódi prefixen a tesztelt környezetben (2026-12-18, Faugus 2.6.5,
    Proton-CachyOS): egy meglévő Faugus-prefixben a korábbi kézi beállítás visszaállítása
    után (férfi alapértelmezett hang, SapiFix és a `_forever_` `winePlatformTTS` sora
    nélkül) futott az `apply`; utána a `_retail_`-ban és a `_forever_`-ben is a Proton Voice
    szól.
- [x] Nyelvválasztás a POSIX-sorrend szerint, `--lang hu|en` (0.3.0)
- [x] Konténeres tesztek (python:3.8, Ubuntu 22.04, Debian 12, Fedora, openSUSE Tumbleweed,
  Arch: mind zöld, 99 teszt + fixture-check) és GitHub Actions CI ugyanerre a mátrixra (0.3.0)
- [x] `report` mód (0.3.0)
- [x] Varázsló paraméter nélküli futtatásra (0.3.0)
- [x] README.md + README.hu.md, hibajelentő issue-sablon (0.3.0)
- [x] A karbantartó valódi gépi próbája után (varázsló, report): a varázsló nem blokkol, ha
  nincs teendő; Valve Proton Experimental/Hotfix megnevezése; egyes/többes számú angol
  üzenetek (0.3.0); 124 pytest-teszt
- [x] A játékbeli útmutató az Audio Assist menüre mutat (Combat Audio Alerts, Chat Text to
  Speech, Screen Narrator), a READMEkben és az apply záróüzenetében is (0.3.0); 127 pytest-teszt
- [x] LICENSE: MIT (a karbantartó döntése); a `wow-tts-fix.py` fejlécében is, mert a
  kiadásban egyedül terjed
- [x] A repó nyilvános; a v0.3.0 kiadás publikálva (2026-12-18, a karbantartó; tag a
  `86dd3e5`-ön). Letöltési próba: a `releases/latest/download` és a
  `releases/download/v0.3.0` link is működik, az SHA256 egyezik a jegyzetben lévővel; a
  letöltött fájl varázslója a valódi prefixen mindent OK-nak mutatott.
- [ ] 0.4: első lépésként Steam (lásd fent, éles teszttel), utána Lutris és Heroic

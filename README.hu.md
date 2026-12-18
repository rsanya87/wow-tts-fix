# wow-tts-fix

[English](README.md) · **Magyar**

Jó minőségű felolvasás (TTS) a World of Warcrafthoz Linuxon. A játékban a harci hangjelzések (Combat
Audio Alerts), a chat és a képernyőolvasó a robotos beépített hang helyett egy természetes Proton
Voice-hanggal szól.

A wow-tts-fix egy kipróbált kézi útmutatót automatizál ([magyar](docs/wow-tts-proton-setup-hu.pdf),
[angol](docs/wow-tts-proton-setup-en.pdf)). Megnézi, mi van már beállítva. Minden fájlról mentést
készít, mielőtt módosítaná, és bármit csak rákérdezés után módosít. Minden módosítása visszavonható.

> **Ez a verzió csak a [Faugus Launchert](https://github.com/Faugus/faugus-launcher) támogatja.**
> A Steam, a Lutris és a Heroic a 0.4-ben jön. Lásd: [Launcherek](#launcherek).

## Mit csinál?

Abban a Wine-prefixben, ahová a Battle.net és a WoW telepítve van:

1. **Alapértelmezett hang:** az alapértelmezett felolvasóhangot a *libritts-r 14* (női) vagy a
   *libritts-r 3* (férfi) Proton Voice-hangra állítja, vagy úgy hagyja, ahogy van. A `system.reg`-ben
   csak a `DefaultDefaultTokenId` sorok változnak.
2. **winePlatformTTS:** minden WoW-változat (`_retail_`, `_classic_`, ...) `WTF/Config.wtf` fájljába
   beírja a `SET winePlatformTTS "1"` sort. Enélkül a WoW a saját robotos hangjait használja.
3. **SapiFix:** letölti a [SapiFix](https://github.com/androosio/quest-to-speech-engine) v1.4.0-t (a
   kipróbált verziót, SHA256-ellenőrzéssel). A zipből csak a `sapifix.dll`-t veszi ki, és bemásolja a
   `C:\Program Files\SapiFix` mappába. Enélkül a Proton-hangok látszanak a WoW-ban, de némák, vagy csak
   annyit mondanak: „start” … „end”. A QuestToSpeech `install.sh`-ját soha nem futtatja.
4. **Regisztrálás:** a `sapifix.dll`-t `regsvr32`-vel regisztrálja, a `proton run` úton, ugyanazzal a
   Protonnal és hangfájlokkal, amelyeket a Faugus is használ.

## Előfeltételek

- Linux, Python 3.8 vagy újabb (`python3`). A legtöbb disztribúción alapból telepítve van.
- [Faugus Launcher](https://github.com/Faugus/faugus-launcher), egy Faugus-prefixbe telepített
  Battle.nettel és WoW-val. A WoW-ot egyszer indítsd el a Faugusból, majd zárd be, hogy létrejöjjön a
  `Config.wtf`.
- Proton Voice-képes (protontts-t tartalmazó) Proton, a Faugusban ehhez a játékhoz kiválasztva:
  - [Proton-CachyOS](https://github.com/CachyOS/proton-cachyos): tesztelt;
  - a Valve Proton Experimental / Proton Hotfix: a protontts-t felismeri, nem tesztelt. A Valve
    Protonjában a 10.0 óta van benne.
- A Proton Voice Files. Ezt a Faugus magától letölti, amikor először indít játékot Protonnal
  („Downloading Proton Voice Files...”), a `~/.local/share/faugus-launcher/voices` mappába.
- Internetkapcsolat a SapiFix letöltéséhez. Internet nélkül lásd a `--sapifix-zip` kapcsolót lent.

## Letöltés és futtatás

Előbb zárd be teljesen a WoW-ot és a Battle.netet (a Battle.netet a tálcáról is).

Töltsd le a programot a legújabb kiadásból:

```
curl -LO https://github.com/rsanya87/wow-tts-fix/releases/latest/download/wow-tts-fix.py
```

Futtasd:

```
python3 wow-tts-fix.py
```

Paraméter nélkül varázslóként fut:

1. Mindent ellenőriz; ez semmit nem módosít.
2. Rövid összefoglalót mutat.
3. Ha valami hiányzik, megmutatja, mit tenne, és rákérdez, mielőtt megcsinálja.

Ha ellenőriznéd a letöltött fájlt, vesd össze ezt az ellenőrzőösszeget a kiadás oldalán a
`wow-tts-fix.py` mellett láthatóval:

```
sha256sum wow-tts-fix.py
```

A beállítás után a WoW-ban: **Options → Accessibility → Audio Assist**. A
*Proton Voice - English (United States) - libritts-r 14* (női) vagy a *... libritts-r 3* (férfi) hangot
itt választhatod:

1. **Combat Audio Alerts → Combat Speaker Voice**: a legtöbb játékos ezt használja;
2. **Chat Text to Speech** (*Configure Text to Speech*): a chat felolvasása;
3. **Screen Narrator → Screen Narrator Voice**.

### Parancsok

| Parancs | Mit csinál? |
|---|---|
| `python3 wow-tts-fix.py` | Varázsló: ellenőrzés, összefoglaló, majd a hiányzók beállítása (előbb rákérdez). |
| `python3 wow-tts-fix.py check` | Megmutatja, mi van beállítva, és mi a teendő. Csak olvas. |
| `python3 wow-tts-fix.py apply` | Beállítja, ami hiányzik (előbb megmutatja a tervet, és rákérdez). |
| `python3 wow-tts-fix.py undo` | Visszavonja az utolsó `apply`-t. |
| `python3 wow-tts-fix.py report` | Diagnosztika hibajegyhez. Csak olvas. |

Hasznos kapcsolók:

- `--dry-run` (`apply`, `undo`): kiírja, mit tenne, és semmit nem módosít.
- `--voice female|male|keep` és `--yes` (`apply`): kérdések nélkül, szkriptekhez.
- `--voice-test` (`apply`): a beállítás után felolvas egy mondatot.
- `--sapifix-zip FÁJL` (`apply`): egy már letöltött `QuestToSpeechVoices-Linux.zip`-et használ (az
  SHA256-ját ekkor is ellenőrzi).
- `--prefix`, `--proton`, `--voices`: kézzel megadott útvonalak, ha a program nem találja őket.
- `--lang hu|en`: az üzenetek nyelve. Enélkül a rendszer nyelve dönt.

A `python3 wow-tts-fix.py --help` és a `python3 wow-tts-fix.py apply --help` minden kapcsolót felsorol.

## Mit módosít, és hogyan vonható vissza?

Csak ezeket a fájlokat módosítja, mind a játék prefixén belül vannak:

- `system.reg`: az alapértelmezett hang sorai, és a SapiFix-regisztráció, amit a `regsvr32` ír bele;
- az egyes WoW-változatok `WTF/Config.wtf` fájlja: a `winePlatformTTS` sor;
- `drive_c/Program Files/SapiFix/sapifix.dll`: új fájl.

Módosítás előtt minden fájlról másolatot ment a `~/.local/state/wow-tts-fix/backups/` alá, egy
dátummal és időponttal elnevezett mappába. Ebbe a mappába kerül egy `manifest.json` is (melyik fájl, az
SHA256 előtte és utána, melyik lépés), valamint a `regsvr32` naplói. A letöltött zip a
`~/.cache/wow-tts-fix/` mappában marad.

Az utolsó `apply` visszavonása:

```
python3 wow-tts-fix.py undo
```

Ha valamelyik fájl az `apply` óta megváltozott (például mert közben játszottál), az `undo` előbb
rákérdez. Ha az újabb fájlt megtartod, abban csak a saját módosításait vonja vissza.

Amíg a WoW, a Battle.net vagy a prefix wineservere fut, az `apply` és az `undo` semmit nem módosít. A
program csak azokat a folyamatokat állítja le, amelyeket maga indított.

## Hibakeresés

Kezdd az ellenőrzéssel. Minden lépésnél megmondja, mi a baj, és mi a teendő:

```
python3 wow-tts-fix.py check
```

| Tünet | Ok és teendő |
|---|---|
| Csak „US male / US female” választható, robotos hang szól | A `winePlatformTTS` nincs bekapcsolva az adott WoW-változatban. Futtasd az `apply`-t bezárt játék mellett (vagy írd a chatbe: `/console winePlatformTTS 1`), majd indítsd újra a játékot. |
| A Proton-hangok látszanak, de semmi nem szólal meg | Hiányzik a SapiFix, vagy nem ebben a prefixben van regisztrálva. Futtasd az `apply`-t. |
| A hang csak annyit mond: „start” … „end” | A SapiFix nem ül a WoW és a SAPI közé (hiányzó vagy sikertelen regisztráció). Ez egy Proton-hiba tünete, amit a SapiFix elfed. Az `apply` újra regisztrálja. |
| A registry-módosítás visszaállt | A WoW vagy a Battle.net futott a módosításkor, és a wineserver visszaírta a registryt. Zárd be mindkettőt, és futtasd újra az `apply`-t (amíg futnak, nem is módosít). |
| Nincs ProtonTTS-token a `system.reg`-ben | A Proton Voice Files nincs letöltve, vagy a prefix még nem futott a Faugusból. Indítsd el egyszer a játékot a Faugusból, zárd be, és futtasd újra a programot. |

A SapiFix naplója, ha mélyebbre kell ásni: a prefixen belül
`drive_c/users/steamuser/AppData/Local/SapiFix/sapifix.log`.

Nem jutottál tovább? [Nyiss egy hibajegyet](https://github.com/rsanya87/wow-tts-fix/issues/new/choose),
és másold bele ennek a parancsnak a kimenetét:

```
python3 wow-tts-fix.py report
```

A report angolul íródik, hogy bárki el tudja olvasni, és nincs benne személyes adat: a home mappád helyén
`~` áll, és nincs benne felhasználónév, hostnév vagy folyamatazonosító. Beküldés előtt azért nézd át.

## Launcherek

| Launcher | Állapot |
|---|---|
| Faugus Launcher | Támogatott, kipróbált |
| Steam | Még nem támogatott (a 0.4-ben jön) |
| Lutris | Még nem támogatott (a 0.4-ben jön) |
| Heroic | Még nem támogatott (a 0.4-ben jön) |
| Sima Wine (Proton nélkül) | Nem lehetséges: a sima Wine-ban nincs Proton Voice (protontts) |

A csak olvasó `check` más Proton-prefixet is meg tud nézni (`--prefix`), de az `apply` csak
Faugus-prefixet módosít.

## Tesztelt környezet

- Kézzel tesztelve CachyOS-en, Faugus Launcher 2.6.5-tel, Proton-CachyOS-szel és SapiFix v1.4.0-val (2026
  december): egy meglévő Faugus-prefixben előbb visszavontuk a korábbi kézi beállítást, majd lefutott
  az `apply`. Utána a `_forever_`-ben a chat felolvasása és a Combat Audio Alerts összes opciója a
  Proton Voice-szal szól, és a `_retail_`-ban is ezzel szól. A classic változatokat nem próbáltuk. Ez
  az egyetlen kipróbált összeállítás.
- Az automatikus tesztek Python 3.8-on, Ubuntu 22.04-en, Debian 12-n, Fedorán, openSUSE Tumbleweeden és
  Archon futnak, kizárólag tesztprefixeken, valódi játék nélkül.

## Köszönet

- [Quest To Speech](https://github.com/androosio/quest-to-speech-engine), androosio projektje, a
  **SapiFixért**, amitől a Proton-hangok ténylegesen megszólalnak a WoW-ban. A wow-tts-fix nem tartalmazza
  a SapiFixet: az eredeti kiadást tölti le a projekt oldaláról.
- [Faugus Launcher](https://github.com/Faugus/faugus-launcher), ami a játékot futtatja, és a Proton Voice
  Files-t biztosítja.
- [Proton-CachyOS](https://github.com/CachyOS/proton-cachyos) és a Proton Voice (protontts).
- A [Piper](https://huggingface.co/rhasspy/piper-voices) hangjai (`en_US-libritts_r-medium`).

## Licenc

[MIT](LICENSE). A SapiFix nem része a wow-tts-fixnek: a saját projektjéből töltődik le, annak
licencével (GPL-3.0).

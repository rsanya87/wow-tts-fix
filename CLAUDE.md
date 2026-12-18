# wow-tts-fix

## Cél
Disztrófüggetlen eszköz, ami Linuxon automatikusan beállítja a jó minőségű WoW TTS-t (Proton Voice + winePlatformTTS + SapiFix), minimális felhasználói beavatkozással, kezdő Linux-felhasználóknak is.

## Forrás
A docs/wow-tts-proton-setup-hu.pdf a kipróbált, működő kézi útmutató. Ez az igazság forrása: ha a kód eltér tőle, indokold meg. A docs/ alatti angol változat ennek fordítása; eltérés esetén a magyar a mérvadó. A teljes tervet a PLAN.md tartalmazza; tartsd naprakészen.

## Technika
- Python 3.8+, csak standard library, egyetlen futtatható fájl: wow-tts-fix.py
- Felhasználói üzenetek: magyar vagy angol; a --lang hu|en mindent felülír, különben az LC_ALL, LC_MESSAGES, LANG közül az első nem üres dönt (hu/hu_* = magyar, minden más, a C/POSIX is = angol). Kód, kommentek, commit üzenetek: angol.
- Tesztek: pytest, csak fixture-prefixekkel. Teszt soha nem nyúlhat valódi prefixhez.

## Kemény szabályok
- A QuestToSpeech install.sh-t SOHA ne futtasd, és a program se futtassa. Csak a sapifix.dll kell.
- A SapiFix alapból a kipróbált, rögzített verzió legyen (v1.4.0), SHA256-ellenőrzéssel.
- A felhasználó fájljait csak mentés után módosítjuk (~/.local/state/wow-tts-fix/backups/, manifesttel), és minden módosításnak legyen undo-ja.
- Ha a WoW, a Battle.net vagy a prefix wineservere fut, semmit nem módosítunk.
- A check és a report mód csak olvas.
- Csak a saját magunk indította folyamatokat állítjuk le.
- A Faugus belső felépítése (konfigformátum, voices mappa, PROTON_VOICE_FILES átadása) bármikor változhat, ezért a felderítés legyen hibatűrő, kézi felülírással (--prefix, --proton, --voices), és jegyezzük fel, melyik Faugus-verzióval teszteltünk.
- Sima Wine-nal a módszer nem működik (nincs protontts): ezt mondjuk ki, ne próbálkozzunk.
- A launcherek és Proton-buildek viselkedését forrásból vagy dokumentációból derítsd ki, ne találgass.
- Push, GitHub-repó létrehozása vagy módosítása és kiadás előtt mindig kérj engedélyt. Kiadás csak piszkozatként (draft) készülhet; a publikálás a karbantartó dolga.
- A repóba nem kerülhet személyes adat (felhasználónév, valódi home-útvonal, hostnév, PID-ek, valódi gépről másolt kimenet); a példákban ~ vagy általános útvonal szerepeljen.

## Tesztelt környezet
CachyOS, Faugus Launcher 2.6.5, Proton-CachyOS. Ez az egyetlen kipróbált út; minden más launcher „nem tesztelt” jelölést kap.

## Dokumentáció
Minden lezárt munkaszakasz után frissítsd a PLAN.md-t (mi kész, mi következik) és a CHANGELOG.md-t.
Munkamenet elején, ha van HANDOFF.md (helyi, nincs a repóban), olvasd el; munkamenet végén frissítsd.

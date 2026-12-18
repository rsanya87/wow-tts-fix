import argparse
import io
import os
from pathlib import Path

import pytest

from conftest import FAKE_DLL_SHA256, system_reg, wtf


def run(world, *argv):
    """main() against the fake world; returns (exit code, output)."""
    buf = io.StringIO()
    args = wtf.build_parser().parse_args(list(argv) or ["check"])
    for opt in ("prefix", "proton", "voices"):
        if getattr(args, opt) is not None:
            setattr(args, opt, Path(wtf.expand(world.env, str(getattr(args, opt)))))
    code = wtf.run_check(world.env, args, wtf.Printer(buf, color=False))
    return code, buf.getvalue()


def statuses(world, *argv):
    code, out = run(world, *argv)
    lines = [ln for ln in out.splitlines() if ln.startswith("[")]
    return code, lines, out


# --------------------------------------------------------------------------- language


@pytest.mark.parametrize("lang,want", [("hu_HU.UTF-8", "hu"), ("hu", "hu"), ("hu_HU@euro", "hu"),
                                       ("en_US.UTF-8", "en"), ("", "en"), ("de_DE.UTF-8", "en"), ("C", "en"),
                                       ("POSIX", "en"), ("C.UTF-8", "en"), ("hungarian", "en")])
def test_detect_lang_from_lang(lang, want):
    assert wtf.detect_lang({"LANG": lang}) == want


@pytest.mark.parametrize("environ,want", [
    ({"LC_ALL": "en_US.UTF-8", "LC_MESSAGES": "hu_HU.UTF-8", "LANG": "hu_HU.UTF-8"}, "en"),
    ({"LC_ALL": "C", "LANG": "hu_HU.UTF-8"}, "en"),
    ({"LC_ALL": "", "LC_MESSAGES": "hu_HU.UTF-8", "LANG": "en_US.UTF-8"}, "hu"),
    ({"LC_MESSAGES": "", "LANG": "hu_HU.UTF-8"}, "hu"),
    ({"LC_MESSAGES": "POSIX", "LANG": "hu_HU.UTF-8"}, "en"),
    ({}, "en"),
])
def test_detect_lang_posix_order(environ, want):
    assert wtf.detect_lang(environ) == want


@pytest.mark.parametrize("override,environ,want", [
    ("en", {"LC_ALL": "hu_HU.UTF-8"}, "en"),
    ("hu", {"LC_ALL": "C"}, "hu"),
    (None, {"LC_ALL": "hu_HU.UTF-8"}, "hu"),
])
def test_detect_lang_override(override, environ, want):
    assert wtf.detect_lang(environ, override) == want


def test_lang_option_overrides_the_environment(world, capsys, monkeypatch):
    world.env.environ.update({"LC_ALL": "hu_HU.UTF-8", "LANG": "hu_HU.UTF-8"})
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    wtf.main(["--lang", "en", "check"], env=world.env)
    assert "check (read only" in capsys.readouterr().out
    wtf.main(["check"], env=world.env)
    assert "ellenőrzés (csak olvas" in capsys.readouterr().out
    world.env.environ["LC_ALL"] = "C"
    wtf.main(["--lang", "hu", "check"], env=world.env)
    assert "ellenőrzés (csak olvas" in capsys.readouterr().out
    wtf.main(["check", "--lang", "hu"], env=world.env)
    assert "ellenőrzés (csak olvas" in capsys.readouterr().out


def test_every_message_has_both_languages():
    for key, (en, hu) in wtf.MSG.items():
        assert en and hu, key


# --------------------------------------------------------------------------- registry


def test_registry_parse_values_escapes_and_case():
    text = (
        "WINE REGISTRY Version 2\n\n"
        "[Software\\\\Foo\\\\Bar] 123\n#time=1\n"
        '@="C:\\\\Program Files\\\\x.dll"\n'
        '"Name"="say \\"hi\\""\n'
        '"Hex"=hex:01,02,\\\n  03,04\n'
        '"After"="still parsed"\n'
        '"Dw"=dword:00000001\n'
        '"Exp"=str(2):"%SystemRoot%"\n'
        '"Uni"="caf\\x00e9"\n'
        "\n[Software\\\\Foo\\\\Bar\\\\Child] 1\n"
    )
    reg = wtf.Registry.parse(text)
    assert reg.value(r"software\foo\bar") == r"C:\Program Files\x.dll"
    assert reg.value(r"SOFTWARE\FOO\BAR", "name") == 'say "hi"'
    assert reg.value(r"Software\Foo\Bar", "After") == "still parsed"
    assert reg.value(r"Software\Foo\Bar", "Dw") == "dword:00000001"
    assert reg.value(r"Software\Foo\Bar", "Exp") == "%SystemRoot%"
    assert reg.value(r"Software\Foo\Bar", "Uni") == "caf\u00e9"
    assert reg.subkey_names(r"Software\Foo\Bar") == ["Child"]
    assert list(reg.keys_under(r"software\foo")) == [r"Software\Foo\Bar", r"Software\Foo\Bar\Child"]
    assert reg.value(r"Software\Nope") is None


# --------------------------------------------------------------------------- prefix layout


def test_layout_umu(world):
    world.add_prefix()
    lay = wtf.detect_layout(world.prefix)
    assert (lay.kind, lay.compat_data, lay.wineprefix) == ("umu", world.prefix, world.prefix)


def test_layout_steam_given_compatdata_and_given_pfx(world):
    c = world.home / ".local/share/Steam/steamapps/compatdata/123"
    world.add_prefix(prefix=c, layout="steam")
    lay = wtf.detect_layout(c)
    assert (lay.kind, lay.compat_data, lay.wineprefix) == ("steam", c, c / "pfx")
    lay = wtf.detect_layout(c / "pfx")
    assert (lay.kind, lay.compat_data, lay.wineprefix) == ("steam", c, c / "pfx")


def test_layout_wine_uninit_missing_unknown(world):
    w = world.home / ".wine"
    world.add_prefix(prefix=w, layout="wine")
    assert wtf.detect_layout(w).kind == "wine"
    u = world.home / "Faugus/new"
    u.mkdir(parents=True)
    os.symlink(".", str(u / "pfx"))
    assert wtf.detect_layout(u).kind == "uninit"
    assert wtf.detect_layout(world.home / "nope").kind == "missing"
    e = world.home / "empty"
    e.mkdir()
    assert wtf.detect_layout(e).kind == "unknown"


def test_wineserver_dir_name(world):
    world.prefix.mkdir(parents=True)
    st = os.stat(str(world.prefix))
    assert wtf.wineserver_dir_name(world.prefix) == "server-%x-%x" % (st.st_dev, st.st_ino)
    assert wtf.wineserver_dir_name(world.home / "nope") is None


def test_win_to_linux_case_insensitive(world):
    wp = world.add_prefix()
    p = wtf.win_to_linux(wp, r"c:\PROGRAM FILES\sapifix\SAPIFIX.DLL")
    assert p == wp / "drive_c/Program Files/SapiFix/sapifix.dll"
    assert wtf.win_to_linux(wp, r"Q:\x") is None
    assert wtf.win_to_linux(wp, "not a path") is None


# --------------------------------------------------------------------------- Faugus & Proton


def test_discover_faugus_native_and_flatpak(world):
    world.add_faugus()
    world.add_faugus(flatpak=True, version="2.7.0")
    found = wtf.discover_faugus(world.env)
    assert [(f.kind, f.version, len(f.games)) for f in found] == [("native", "2.6.5", 1), ("flatpak", "2.7.0", 1)]
    assert found[1].voices_dir == world.home / ".var/app" / wtf.FAUGUS_FLATPAK_ID / "data/faugus-launcher/voices"


def test_discover_faugus_xdg_and_broken_files(world):
    world.env.environ["XDG_DATA_HOME"] = str(world.home / "xdata")
    world.write(world.home / "xdata/faugus-launcher/games.json", "{broken")
    (fi,) = wtf.discover_faugus(world.env)
    assert fi.data_dir == world.home / "xdata/faugus-launcher"
    assert fi.games == [] and fi.problems


def test_resolve_runner_variants(world):
    world.add_faugus()
    fi = wtf.discover_faugus(world.env)[0]
    world.add_proton()
    assert wtf.resolve_faugus_runner(world.env, fi, "Proton-CachyOS Latest").path == world.proton
    assert wtf.resolve_faugus_runner(world.env, fi, "Default").path == world.proton
    system = world.root / "usr/share/steam/compatibilitytools.d/proton-cachyos-slr"
    system.mkdir(parents=True)
    assert wtf.resolve_faugus_runner(world.env, fi, "Proton-CachyOS (System)").path == system
    assert wtf.resolve_faugus_runner(world.env, fi, "Linux-Native").not_proton
    assert wtf.resolve_faugus_runner(world.env, fi, "GE-Proton10-1").path is None
    umu = world.home / ".local/share/Steam/compatibilitytools.d" / wtf.UMU_DEFAULT_PROTON
    umu.mkdir(parents=True)
    assert wtf.resolve_faugus_runner(world.env, fi, "").path == umu


def test_inspect_proton_ignores_default_pfx(world):
    p = world.add_proton(tts=False)
    info = wtf.inspect_proton(p)
    assert info is not None and not info.tts_capable
    assert wtf.inspect_proton(world.home) is None


def test_find_protons_steam_library(world):
    world.add_proton()
    lib = world.base / "games"
    world.add_proton(path=lib / "steamapps/common/Proton 10.0", tts=False)
    world.write(world.home / ".local/share/Steam/steamapps/libraryfolders.vdf",
                '"libraryfolders"\n{\n "1"\n {\n  "path"  "%s"\n }\n}\n' % lib)
    names = sorted(p.name for p in wtf.find_protons(world.env))
    assert names == ["Proton 10.0", "Proton-CachyOS Latest"]


# --------------------------------------------------------------------------- WoW


@pytest.mark.parametrize("content,state,value", [
    ('SET winePlatformTTS "1"\r\n', "on", "1"),
    ('set wineplatformtts "1"\n', "on", "1"),
    ('SET winePlatformTTS "0"\n', "off", "0"),
    ('SET winePlatformTTS "1"\nSET winePlatformTTS "0"\n', "off", "0"),
    ('SET other "1"\n', "absent", None),
])
def test_read_platform_tts(world, content, state, value):
    flavor = world.base / "_retail_"
    world.write(flavor / "WTF/Config.wtf", content)
    got_state, got_value, _ = wtf.read_platform_tts(flavor)
    assert (got_state, got_value) == (state, value)


def test_read_platform_tts_nofile(world):
    flavor = world.base / "_classic_"
    flavor.mkdir()
    assert wtf.read_platform_tts(flavor)[0] == "nofile"


def test_wow_on_other_drive_from_registry_and_scan(world):
    games = world.base / "disk2"
    for flavor in ("_classic_era_", "_ptr_"):
        world.write(games / "Games/World of Warcraft" / flavor / "WowClassic.exe", b"x")
    world.write(games / "Games/World of Warcraft/.build.info", "x")
    reg = system_reg(wow_install="D:\\Games\\World of Warcraft\\_classic_era_\\")
    wp = world.add_prefix(wow=False, reg=reg)
    os.symlink(str(games), str(wp / "dosdevices/d:"))
    lay = wtf.detect_layout(world.prefix)
    roots = wtf.find_wow_roots(world.env, lay, wtf.Registry.parse(reg))
    assert [os.path.realpath(str(r)) for r in roots] == [os.path.realpath(str(games / "Games/World of Warcraft"))]
    assert [f.name for f in wtf.flavors_in(roots[0])] == ["_classic_era_", "_ptr_"]
    # Without the registry, the drive scan still finds it.
    roots = wtf.find_wow_roots(world.env, lay, wtf.Registry())
    assert len(roots) == 1


# --------------------------------------------------------------------------- processes


def test_processes_by_server_dir_and_environ(world):
    wp = world.standard()
    server = wtf.wineserver_dir_name(wp)
    world.add_process(10, "wineserver", ["/x/files/bin/wineserver"], cwd="/tmp/.wine-1000/" + server)
    world.add_process(11, "wineserver", ["/x/files/bin/wineserver"], cwd="/tmp/.wine-1000/server-1-2")
    world.add_process(12, "Battle.net.exe", [r"C:\Program Files (x86)\Battle.net\Battle.net.exe"],
                      environ={"WINEPREFIX": str(wp) + "/pfx/"})
    world.add_process(13, "Wow.exe", [r"C:\WoW\_retail_\Wow.exe"], environ={"WINEPREFIX": str(world.home / "other")})
    world.add_process(14, "Wow.exe", [r"C:\WoW\_retail_\Wow.exe"])  # environ unreadable
    world.add_process(15, "bash", ["/bin/bash", "wow-helper.sh"], environ={"WINEPREFIX": str(wp)})
    world.add_process(16, "Agent.exe", [r"C:\ProgramData\Battle.net\Agent\Agent.exe"],
                      environ={"STEAM_COMPAT_DATA_PATH": str(wp)})
    hits = wtf.scan_processes(world.env, wtf.detect_layout(world.prefix))
    assert [(h.pid, h.name, h.belongs) for h in hits] == [
        (10, "wineserver", True), (12, "Battle.net.exe", True), (14, "Wow.exe", None), (16, "Agent.exe", True)]


# --------------------------------------------------------------------------- whole check


def test_check_all_ok(world):
    world.standard()
    code, lines, out = statuses(world)
    assert code == 0, out
    assert all(ln.startswith("[OK]") for ln in lines), out
    assert "STEAM_COMPAT_DATA_PATH = ~/Faugus/battlenet" in out
    assert "Everything is set up." in out


def test_check_is_read_only(world):
    world.standard()
    world.add_prefix(prefix=world.home / "Faugus/second", platform_tts=None, dll=None,
                     reg=system_reg(tokens=False, default=None, sapifix=False))
    before = world.snapshot()
    run(world)
    run(world, "--prefix", str(world.home / "Faugus/second"), "check")
    assert world.snapshot() == before


def test_check_nothing_set_up(world):
    world.add_faugus()
    world.add_proton()
    world.add_prefix(platform_tts=None, dll=None, reg=system_reg(tokens=False, default=None, sapifix=False))
    code, lines, out = statuses(world)
    assert code == 1
    missing = [ln for ln in lines if ln.startswith("[MISSING]")]
    assert len(missing) == 5, out  # tokens, default voice, winePlatformTTS, DLL, registration
    assert out.count("-> What to do:") == 5


def test_check_male_default_is_warning(world):
    world.add_faugus()
    world.add_proton()
    world.add_prefix(reg=system_reg(default="ProtonTTS_libritts-r_3"))
    code, lines, out = statuses(world)
    assert code == 0
    assert any(ln.startswith("[WARNING]") and "Default voice" in ln for ln in lines)


def test_check_other_sapifix_version_is_warning(world):
    world.add_faugus()
    world.add_proton()
    world.add_prefix(dll=b"another build")
    code, lines, out = statuses(world)
    assert code == 0
    assert "not the tested v1.4.0" in out


def test_check_registered_but_dll_gone(world):
    world.add_faugus()
    world.add_proton()
    world.add_prefix(dll=None)
    code, lines, out = statuses(world)
    assert code == 1
    assert "the registered DLL is missing" in out


def test_check_plain_wine_is_impossible(world):
    world.add_faugus(games=[{"title": "Battle.net", "prefix": str(world.home / ".wine"),
                             "path": "C:/Battle.net/Battle.net.exe", "runner": "Proton-CachyOS Latest"}])
    world.add_prefix(prefix=world.home / ".wine", layout="wine")
    code, lines, out = statuses(world)
    assert code == 2
    assert "plain Wine prefix" in out and "protontts" in out


def test_check_proton_without_tts_is_impossible(world):
    world.add_faugus()
    world.add_proton(tts=False)
    world.add_prefix()
    code, lines, out = statuses(world)
    assert code == 2
    assert "has no protontts" in out and "Proton-CachyOS Latest" in out
    assert "[NOT POSSIBLE] Proton with Proton Voice support (protontts)" in " ".join(out.split())
    assert "Proton-CachyOS (tested" in out and "Proton Experimental or Proton Hotfix" in out
    assert "not tested" in out and "since 10.0" in out


def test_check_proton_without_tts_names_the_builds_in_hungarian(world, monkeypatch):
    monkeypatch.setattr(wtf, "LANG", "hu")
    world.add_faugus()
    world.add_proton(tts=False)
    world.add_prefix()
    out = statuses(world)[2]
    assert "Proton Voice-képes Proton (protontts)" in out
    assert "Proton-CachyOS (tesztelt" in out and "Proton Experimental vagy Proton Hotfix" in out


def test_check_valve_proton_with_tts_is_ok_but_untested(world):
    world.add_faugus(games=None)
    world.add_proton(version="1794497090 experimental-11.0-20261112-x86_64")
    world.add_prefix()
    code, lines, out = statuses(world)
    assert "protontts is there, but this Proton build is not tested" in out
    assert not any("NOT POSSIBLE" in ln for ln in lines)


@pytest.mark.parametrize("lang,n,want", [
    ("en", 1, "1 game entry, of them Battle.net/WoW: 1"),
    ("en", 2, "2 game entries, of them Battle.net/WoW: 1"),
    ("en", 0, "0 game entries, of them Battle.net/WoW: 0"),
    ("hu", 1, "1 játékbejegyzés, ebből Battle.net/WoW: 1"),
    ("hu", 2, "2 játékbejegyzés, ebből Battle.net/WoW: 1"),
])
def test_counted_messages(monkeypatch, lang, n, want):
    monkeypatch.setattr(wtf, "LANG", lang)
    assert wtf.tn("faugus.entries", n, n=n, w=min(n, 1)) == want


@pytest.mark.parametrize("lang,pids,want", [
    ("en", [77], "wineserver (PID 77)"),
    ("en", [77, 78], "wineserver (PIDs 77, 78)"),
    ("hu", [77, 78], "wineserver (PID 77, 78)"),
])
def test_process_lines_count_pids(world, monkeypatch, lang, pids, want):
    monkeypatch.setattr(wtf, "LANG", lang)
    wp = world.standard()
    for pid in pids:
        world.add_process(pid, "wineserver", ["wineserver"], cwd="/tmp/.wine-1000/" + wtf.wineserver_dir_name(wp))
    step = wtf.check_processes(world.env, wtf.detect_layout(world.prefix))
    assert step.details[0] == want


def test_every_one_variant_has_a_plural():
    for key in wtf.MSG:
        if key.endswith(".one"):
            assert key[:-4] in wtf.MSG, key


def test_check_runner_not_installed(world):
    world.add_faugus()
    world.add_prefix()
    code, lines, out = statuses(world)
    assert code == 1
    assert "is not installed" in out


def test_check_running_programs_warn(world):
    wp = world.standard()
    world.add_process(10, "wineserver", ["wineserver"], cwd="/tmp/.wine-1000/" + wtf.wineserver_dir_name(wp))
    code, lines, out = statuses(world)
    assert code == 0
    assert "wineserver (PID 10)" in out and "[WARNING]" in out


def test_check_no_faugus_no_prefix(world):
    code, lines, out = statuses(world)
    assert code == 1
    assert "Faugus Launcher was not found" in out and "--prefix" in out


def test_check_manual_steam_prefix_with_overrides(world):
    world.add_proton()
    c = world.home / ".local/share/Steam/steamapps/compatdata/999"
    world.add_prefix(prefix=c, layout="steam")
    voices = world.base / "voices"
    for f in wtf.VOICE_FILES:
        world.write(voices / f, b"m")
    code, lines, out = statuses(world, "--prefix", str(c), "--voices", str(voices), "check")
    assert code == 0, out
    assert "not tested" in out and "PROTON_VOICE_FILES" in out
    assert "config_info" in out  # Proton found from the prefix itself


def test_check_hungarian_output(world, monkeypatch):
    world.standard()
    monkeypatch.setattr(wtf, "LANG", "hu")
    code, out = run(world)
    assert code == 0 and "Minden be van állítva." in out


def test_options_before_subcommand_are_kept():
    args = wtf.build_parser().parse_args(["--prefix", "/x", "check"])
    assert args.prefix == Path("/x") and args.command == "check"
    args = wtf.build_parser().parse_args(["check", "--prefix", "/y"])
    assert args.prefix == Path("/y")


def test_main_dry_run_needs_apply_or_undo(world, capsys):
    assert wtf.main(["check", "--dry-run"], env=world.env) == 2
    assert wtf.main(["report", "--dry-run"], env=world.env) == 2


# --------------------------------------------------------------------------- report


def test_report_is_english_read_only_and_complete(world, capsys):
    world.standard()
    world.write(world.root / "etc/os-release", 'NAME="Fixture"\nPRETTY_NAME="Fixture Linux 1"\n')
    world.env.environ.update({"LC_ALL": "hu_HU.UTF-8", "LANG": "hu_HU.UTF-8"})
    before = world.snapshot()
    assert wtf.main(["report"], env=world.env) == 0
    out = capsys.readouterr().out
    assert world.snapshot() == before
    assert out.startswith("wow-tts-fix report\n")
    for want in ("wow-tts-fix:   " + wtf.VERSION, "Python:        3.", "Distribution:  Fixture Linux 1",
                 "Faugus:        2.6.5 (native)", "Proton:        Proton-CachyOS", "protontts: yes",
                 "[OK]           Faugus Launcher", "[OK]           SapiFix registration", "Everything is set up."):
        assert want in out, want
    assert "\x1b[" not in out  # no colours: it is pasted into a bug report
    assert str(world.home) not in out and "~/Faugus/battlenet" in out


def test_report_lang_option(world, capsys):
    world.standard()
    wtf.main(["report", "--lang", "hu"], env=world.env)
    assert "Minden be van állítva." in capsys.readouterr().out


def test_report_hides_user_host_and_pids(world, capsys, monkeypatch):
    wp = world.standard()
    monkeypatch.setattr(wtf, "identity", lambda env: ("tester", "box-07"))
    world.add_process(4242, "wineserver", ["wineserver"], cwd="/tmp/.wine-1000/" + wtf.wineserver_dir_name(wp))
    wtf.main(["report"], env=world.env)
    out = capsys.readouterr().out
    assert "wineserver" in out and "4242" not in out and str(world.home) not in out


def test_scrub(world, monkeypatch):
    monkeypatch.setattr(wtf, "identity", lambda env: ("tester", "box-07"))
    home = str(world.home)
    text = "\n".join([home, home + "/Faugus/battlenet", "x=" + home + "-other", r"C:\users\tester\AppData",
                      "/run/media/tester/games", "/home/testers/x", "Host box-07 up, box-070 not",
                      "wineserver (PID 77, 78)", "PID 1234 ended"])
    assert wtf.scrub(world.env, text).split("\n") == [
        "~", "~/Faugus/battlenet", "x=" + home + "-other", r"C:\users\<user>\AppData", "/run/media/<user>/games",
        "/home/testers/x", "Host <host> up, box-070 not", "wineserver", "PID <n> ended"]


def test_pinned_sapifix_hash_is_the_real_one():
    # The world fixture swaps the pin for the fake DLL's hash; the source keeps the real one.
    text = Path(wtf.__file__).read_text(encoding="utf-8")
    assert 'SAPIFIX_DLL_SHA256 = "7987a9e8714a7b7e73c09eb2efce6e99b0ac2127c2556fef2957dc4939364db5"' in text
    assert wtf.SAPIFIX_DLL_SHA256 != FAKE_DLL_SHA256

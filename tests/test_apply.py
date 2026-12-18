"""apply / undo on fixture prefixes. proton run is never really called, except by
test_proton_runner_*, which runs a fake `proton` script of the fixture's own."""

import hashlib
import io
import json
import os
import stat
import zipfile
from pathlib import Path

import pytest

from conftest import FAKE_DLL, remove_sapifix_keys, sapifix_reg_block, system_reg, wtf


# --------------------------------------------------------------------------- helpers


def make_zip(dll=FAKE_DLL, extra=True):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("QuestToSpeechVoices-Linux/sapifix.dll", dll)
        if extra:
            z.writestr("QuestToSpeechVoices-Linux/install.sh", "#!/bin/bash\necho never run\n")
            z.writestr("QuestToSpeechVoices-Linux/README.md", "readme")
    return buf.getvalue()


class FakeRunner:
    """Stands in for ProtonRunner: regsvr32 writes or removes the SapiFix keys, as the real one does."""

    calls = []
    code = 0
    registers = True

    def __init__(self, env, proton, layout, voices):
        self.layout = layout
        self.voices = voices

    def run(self, args, timeout, log_path):
        FakeRunner.calls.append(list(args))
        log_path.write_text("fake proton run\n")
        sysreg = self.layout.wineprefix / "system.reg"
        text = sysreg.read_text()
        if args[0] == wtf.REGSVR32_WIN and FakeRunner.registers:
            if "/u" in args:
                sysreg.write_text(remove_sapifix_keys(text))
            elif wtf.CLSID_SPVOICE + "}\\\\TreatAs" not in text:
                sysreg.write_text(text + sapifix_reg_block())
        if args[0] == wtf.CSCRIPT_WIN:
            assert (self.layout.wineprefix / "drive_c" / wtf.VOICE_TEST_FILE).is_file()
        return wtf.RunResult(FakeRunner.code, False, True)


@pytest.fixture(autouse=True)
def isolate(monkeypatch, world):
    FakeRunner.calls = []
    FakeRunner.code = 0
    FakeRunner.registers = True
    zip_bytes = make_zip()
    monkeypatch.setattr(wtf, "SAPIFIX_ZIP_SHA256", hashlib.sha256(zip_bytes).hexdigest())
    monkeypatch.setattr(wtf, "verify_signature", lambda dll, work: (None, ""))
    world.zip_path = world.write(world.base / "dl" / "QuestToSpeechVoices-Linux.zip", zip_bytes)
    world.env.environ["XDG_STATE_HOME"] = str(world.home / ".local/state")


def no_fetch(url, accept=None):
    raise AssertionError("no download expected: " + url)


def fresh_world(world, **prefix_kw):
    """A Faugus prefix as it is before the guide: male default voice, nothing else set up."""
    world.add_faugus()
    world.add_proton()
    kw = dict(platform_tts=None, dll=None, reg=system_reg(default=wtf.TOKEN_MALE, sapifix=False))
    kw.update(prefix_kw)
    wp = world.add_prefix(**kw)
    (wp / "drive_c/Program Files").mkdir(exist_ok=True)  # always there in a real prefix
    cfg = wp / "drive_c/Program Files (x86)/World of Warcraft/_retail_/WTF/Config.wtf"
    world.write(cfg, 'SET Sound_MasterVolume "0.3"\r\nSET winePlatformTTS "0"\r\nSET gxApi "D3D12"\r\n')
    return wp, cfg


def apply(world, *argv, answers=None, fetch=no_fetch, runner=FakeRunner):
    return _run(world, "apply", argv, answers, lambda env, args, out, pr: wtf.run_apply(
        env, args, out, pr, runner_factory=runner, fetch=fetch))


def wizard(world, *argv, answers=None, fetch=no_fetch, runner=FakeRunner, zip_path=None):
    """The wizard takes no apply options; a test's local zip is set after parsing, as no download is allowed."""

    def run(env, args, out, pr):
        args.sapifix_zip = zip_path
        return wtf.run_wizard(env, args, out, pr, runner_factory=runner, fetch=fetch)

    return _run(world, None, argv, answers, run)


def undo(world, *argv, answers=None, runner=FakeRunner):
    return _run(world, "undo", argv, answers, lambda env, args, out, pr: wtf.run_undo(
        env, args, out, pr, runner_factory=runner))


def _run(world, cmd, argv, answers, fn):
    buf = io.StringIO()
    args = wtf.build_parser().parse_args(([cmd] if cmd else []) + list(argv))
    if not args.sapifix_version:
        args.sapifix_version = wtf.SAPIFIX_VERSION
    for opt in ("prefix", "proton", "voices", "sapifix_zip"):
        if getattr(args, opt) is not None:
            setattr(args, opt, Path(wtf.expand(world.env, str(getattr(args, opt)))))
    if answers is None:
        prompter = wtf.Prompter(interactive=False, assume_yes=args.yes, out=buf)
    else:
        it = iter(answers)
        prompter = wtf.Prompter(interactive=True, assume_yes=args.yes, out=buf, input_fn=lambda q: next(it))
    code = fn(world.env, args, wtf.Printer(buf, color=False), prompter)
    return code, buf.getvalue()


def sessions(world):
    root = world.home / ".local/state/wow-tts-fix/backups"
    return sorted(p for p in root.iterdir()) if root.is_dir() else []


def manifest(session_dir):
    return json.loads((session_dir / "manifest.json").read_text())


FULL = ("--yes", "--voice", "female", "--no-voice-test")


# --------------------------------------------------------------------------- text edits


def test_set_default_voice_text_only_touches_the_two_lines():
    text = system_reg(default=wtf.TOKEN_MALE)
    new, before = wtf.set_default_voice_text(text, {k: wtf.TOKEN_FEMALE for k in wtf.VOICES_KEYS})
    old_lines, new_lines = text.splitlines(), new.splitlines()
    diff = [(a, b) for a, b in zip(old_lines, new_lines) if a != b]
    assert len(old_lines) == len(new_lines) and len(diff) == 2
    assert all(a.replace("_3", "_14") == b for a, b in diff)
    assert before == {k: wtf.TOKEN_MALE for k in wtf.VOICES_KEYS}
    reg = wtf.Registry.parse(new)
    assert [tok for _, tok in wtf.default_voice_tokens(reg)] == [wtf.TOKEN_FEMALE] * 2


def test_set_default_voice_text_inserts_and_removes():
    text = system_reg(default=None)
    new, before = wtf.set_default_voice_text(text, {wtf.VOICES_KEYS[0]: wtf.TOKEN_FEMALE})
    assert before == {wtf.VOICES_KEYS[0]: None}
    assert wtf.default_voice_tokens(wtf.Registry.parse(new))[0][1] == wtf.TOKEN_FEMALE
    back, _ = wtf.set_default_voice_text(new, before)
    assert back == text


def test_set_default_voice_text_keeps_crlf():
    text = system_reg(default=wtf.TOKEN_MALE).replace("\n", "\r\n")
    new, _ = wtf.set_default_voice_text(text, {k: wtf.TOKEN_FEMALE for k in wtf.VOICES_KEYS})
    assert new.count("\r\n") == text.count("\r\n") and "\n" not in new.replace("\r\n", "")


@pytest.mark.parametrize("text,want,before", [
    ('SET a "1"\r\nSET winePlatformTTS "0"\r\nSET b "2"\r\n', 'SET a "1"\r\nSET winePlatformTTS "1"\r\nSET b "2"\r\n',
     'SET winePlatformTTS "0"'),
    ('SET a "1"\n', 'SET a "1"\nSET winePlatformTTS "1"\n', None),
    ('SET a "1"', 'SET a "1"\nSET winePlatformTTS "1"\n', None),
    ('SET a "1"\r\n', 'SET a "1"\r\nSET winePlatformTTS "1"\r\n', None),
    ('set wineplatformtts "0"\nSET winePlatformTTS "0"\n', 'SET winePlatformTTS "1"\n', 'set wineplatformtts "0"'),
    ('', 'SET winePlatformTTS "1"\n', None),
])
def test_set_platform_tts_text(text, want, before):
    new, found = wtf.set_platform_tts_text(text)
    assert (new, found) == (want, before)


def test_set_platform_tts_text_restore():
    new, _ = wtf.set_platform_tts_text('SET a "1"\r\nSET winePlatformTTS "1"\r\n', restore=(True, None))
    assert new == 'SET a "1"\r\n'
    new, _ = wtf.set_platform_tts_text('SET winePlatformTTS "1"\r\nSET b "1"\r\n',
                                       restore=(True, 'SET winePlatformTTS "0"'))
    assert new == 'SET winePlatformTTS "0"\r\nSET b "1"\r\n'


# --------------------------------------------------------------------------- SapiFix package


def test_extract_only_the_dll():
    assert wtf.extract_sapifix_dll(make_zip()) == FAKE_DLL
    with pytest.raises(wtf.ApplyError):
        wtf.extract_sapifix_dll(b"not a zip")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("a/sapifix.dll", b"1")
        z.writestr("b/SapiFix.dll", b"2")
    with pytest.raises(wtf.ApplyError):
        wtf.extract_sapifix_dll(buf.getvalue())


def test_obtain_downloads_verifies_and_caches(world):
    got = []

    def fetch(url, accept=None):
        got.append(url)
        return world.zip_path.read_bytes()

    src = wtf.resolve_sapifix_source(world.env, "1.4.0", None)
    out = wtf.Printer(io.StringIO(), color=False)
    assert wtf.obtain_sapifix(world.env, src, out, world.base, fetch) == FAKE_DLL
    assert got == [wtf.SAPIFIX_ZIP_URL]
    assert wtf.sapifix_cache(world.env, "1.4.0").is_file()
    assert wtf.obtain_sapifix(world.env, src, out, world.base, no_fetch) == FAKE_DLL  # from the cache


def test_obtain_rejects_wrong_zip_and_wrong_dll(world, monkeypatch):
    out = wtf.Printer(io.StringIO(), color=False)
    bad = world.write(world.base / "bad.zip", make_zip(dll=b"other"))
    src = wtf.resolve_sapifix_source(world.env, "1.4.0", bad)
    with pytest.raises(wtf.ApplyError, match="not the SapiFix v1.4.0"):
        wtf.obtain_sapifix(world.env, src, out, world.base)
    monkeypatch.setattr(wtf, "SAPIFIX_ZIP_SHA256", hashlib.sha256(bad.read_bytes()).hexdigest())
    src = wtf.resolve_sapifix_source(world.env, "1.4.0", bad)
    with pytest.raises(wtf.ApplyError, match="not the tested v1.4.0"):
        wtf.obtain_sapifix(world.env, src, out, world.base)


def test_latest_uses_github_digest_and_needs_a_signature(world, monkeypatch):
    zip_bytes = make_zip(dll=b"newer build")
    api = json.dumps({"tag_name": "v1.5.0", "assets": [{
        "name": wtf.SAPIFIX_ASSET, "browser_download_url": "https://example.invalid/new.zip",
        "digest": "sha256:" + hashlib.sha256(zip_bytes).hexdigest()}]}).encode()

    def fetch(url, accept=None):
        return api if url == wtf.SAPIFIX_API_LATEST else zip_bytes

    src = wtf.resolve_sapifix_source(world.env, "latest", None, fetch)
    assert (src.version, src.pinned, src.dll_sha256) == ("v1.5.0", False, None)
    assert any("not tested" in n for n in src.notes)
    out = wtf.Printer(io.StringIO(), color=False)
    monkeypatch.setattr(wtf, "verify_signature", lambda dll, work: (False, "bad"))
    with pytest.raises(wtf.ApplyError):
        wtf.obtain_sapifix(world.env, src, out, world.base, fetch)
    monkeypatch.setattr(wtf, "verify_signature", lambda dll, work: (True, "ok"))
    assert wtf.obtain_sapifix(world.env, src, out, world.base, fetch) == b"newer build"
    assert not wtf.sapifix_cache(world.env, "v1.5.0").exists()  # only the pinned release is cached


def test_latest_that_is_the_pinned_release_is_pinned(world):
    api = json.dumps({"tag_name": "v1.4.0", "assets": []}).encode()
    src = wtf.resolve_sapifix_source(world.env, "latest", None, lambda url, accept=None: api)
    assert src.pinned and src.dll_sha256 == wtf.SAPIFIX_DLL_SHA256


def test_unknown_sapifix_version_is_refused(world):
    with pytest.raises(wtf.ApplyError):
        wtf.resolve_sapifix_source(world.env, "1.3.1", None)


def test_pinned_signature_failure_is_only_a_warning(world, monkeypatch):
    monkeypatch.setattr(wtf, "verify_signature", lambda dll, work: (False, "unable to get local issuer"))
    buf = io.StringIO()
    src = wtf.resolve_sapifix_source(world.env, "1.4.0", world.zip_path)
    assert wtf.obtain_sapifix(world.env, src, wtf.Printer(buf, color=False), world.base) == FAKE_DLL
    assert "used anyway" in buf.getvalue()


# --------------------------------------------------------------------------- apply


def test_apply_full_from_scratch(world):
    wp, cfg = fresh_world(world)
    sysreg_before = (wp / "system.reg").read_text()
    code, out = apply(world, *FULL, "--sapifix-zip", str(world.zip_path))
    assert code == 0, out
    # The check afterwards: everything OK (no running programs in the fixture /proc).
    assert "[MISSING]" not in out.split("The check after apply:")[1]
    assert cfg.read_bytes() == b'SET Sound_MasterVolume "0.3"\r\nSET winePlatformTTS "1"\r\nSET gxApi "D3D12"\r\n'
    assert (wp / "drive_c/Program Files/SapiFix/sapifix.dll").read_bytes() == FAKE_DLL
    reg = wtf.Registry.load(wp / "system.reg")
    assert wtf.sapifix_registered(reg, wp)
    assert [tok for _, tok in wtf.default_voice_tokens(reg)] == [wtf.TOKEN_FEMALE] * 2
    assert FakeRunner.calls == [[wtf.REGSVR32_WIN, "/s", wtf.SAPIFIX_DLL_WIN]]
    (s,) = sessions(world)
    m = manifest(s)
    assert [st["op"] for st in m["steps"]] == ["set_default_voice", "set_platform_tts", "install_sapifix_dll",
                                              "register_sapifix"]
    voice = m["steps"][0]
    rec = voice["files"][0]
    assert rec["path"] == str(wp / "system.reg")
    assert (s / rec["backup"]).read_text() == sysreg_before
    assert rec["sha256_before"] == hashlib.sha256(sysreg_before.encode()).hexdigest() != rec["sha256_after"]
    assert voice["tokens_before"] == {k: wtf.TOKEN_MALE for k in wtf.VOICES_KEYS}
    dll_step = m["steps"][2]
    assert dll_step["files"][0]["backup"] is None and dll_step["files"][0]["sha256_before"] is None
    assert len(dll_step["created_dirs"]) == 1  # Program Files existed, SapiFix did not
    assert m["steps"][3]["exit_code"] == 0 and (s / "regsvr32.log").is_file()
    assert m["prefix"] == str(world.prefix) and m["sapifix_version"] == "1.4.0"


def test_apply_twice_says_everything_is_done(world):
    fresh_world(world)
    assert apply(world, *FULL, "--sapifix-zip", str(world.zip_path))[0] == 0
    before = world.snapshot()
    code, out = apply(world, "--yes", "--sapifix-zip", str(world.zip_path))
    assert code == 0 and "Everything is already set up" in out
    assert world.snapshot() == before
    assert len(sessions(world)) == 1


def test_apply_dry_run_writes_nothing(world):
    fresh_world(world)
    before = world.snapshot()
    code, out = apply(world, "--dry-run", "--voice", "female", "--sapifix-zip", str(world.zip_path))
    assert code == 0
    assert "--dry-run: nothing was written." in out
    assert "default voice -> ProtonTTS_libritts-r_14" in out and "regsvr32 /s" in out
    assert world.snapshot() == before and FakeRunner.calls == []


def test_apply_refuses_while_wineserver_runs(world):
    wp, _ = fresh_world(world)
    world.add_process(77, "wineserver", ["wineserver"], cwd="/tmp/.wine-1000/" + wtf.wineserver_dir_name(wp))
    before = world.snapshot()
    code, out = apply(world, *FULL, "--sapifix-zip", str(world.zip_path))
    assert code == 1 and "nothing was changed" in out and "wineserver (PID 77)" in out
    assert world.snapshot() == before


def test_apply_refuses_while_battlenet_runs(world):
    wp, _ = fresh_world(world)
    world.add_process(78, "Battle.net.exe", [r"C:\Program Files (x86)\Battle.net\Battle.net.exe"],
                      environ={"WINEPREFIX": str(wp)})
    before = world.snapshot()
    assert apply(world, *FULL, "--sapifix-zip", str(world.zip_path))[0] == 1
    assert world.snapshot() == before


def test_apply_without_terminal_needs_yes(world):
    fresh_world(world)
    before = world.snapshot()
    code, out = apply(world, "--voice", "female", "--sapifix-zip", str(world.zip_path))
    assert code == 1 and "--yes" in out
    assert world.snapshot() == before


def test_apply_interactive_choices(world):
    wp, _ = fresh_world(world)
    # voice: 2 = male (already the default, so no voice step); confirm: yes; voice test: no
    code, out = apply(world, "--sapifix-zip", str(world.zip_path), answers=["2", "i", "n"])
    assert code == 0, out
    reg = wtf.Registry.load(wp / "system.reg")
    assert [tok for _, tok in wtf.default_voice_tokens(reg)] == [wtf.TOKEN_MALE] * 2
    assert "set_default_voice" not in [st["op"] for st in manifest(sessions(world)[0])["steps"]]


def test_apply_interactive_cancel(world):
    fresh_world(world)
    before = world.snapshot()
    code, out = apply(world, "--sapifix-zip", str(world.zip_path), answers=["1", "n"])
    assert code == 1 and "Cancelled" in out
    assert world.snapshot() == before


def test_apply_only_the_missing_flavor(world):
    """The quick live test: only one game folder lacks winePlatformTTS."""
    world.add_faugus()
    world.add_proton()
    wp = world.add_prefix()  # everything set up in _retail_
    classic = wp / "drive_c/Program Files (x86)/World of Warcraft/_classic_"
    cfg = world.write(classic / "WTF/Config.wtf", 'SET a "1"\r\n')
    world.write(classic / "WowClassic.exe", b"x")
    code, out = apply(world, "--yes", "--no-voice-test")
    assert code == 0, out
    assert cfg.read_bytes() == b'SET a "1"\r\nSET winePlatformTTS "1"\r\n'
    assert FakeRunner.calls == []
    assert [st["op"] for st in manifest(sessions(world)[0])["steps"]] == ["set_platform_tts"]


def test_apply_without_config_wtf_asks_to_start_the_game(world):
    wp, cfg = fresh_world(world)
    cfg.unlink()
    code, out = apply(world, *FULL, "--sapifix-zip", str(world.zip_path))
    assert code == 1
    assert "there is no WTF/Config.wtf yet" in out
    assert not cfg.exists()
    assert wtf.sapifix_registered(wtf.Registry.load(wp / "system.reg"), wp)  # the rest was done


def test_apply_without_tokens_leaves_the_voice(world):
    wp, _ = fresh_world(world, reg=system_reg(tokens=False, default=None, sapifix=False))
    code, out = apply(world, *FULL, "--sapifix-zip", str(world.zip_path))
    assert "no ProtonTTS voices" in out
    assert "set_default_voice" not in [st["op"] for st in manifest(sessions(world)[0])["steps"]]


def test_apply_rejects_a_wrong_zip_before_changing_anything(world):
    fresh_world(world)
    bad = world.write(world.base / "bad.zip", make_zip(dll=b"tampered"))
    before = world.snapshot()
    code, out = apply(world, *FULL, "--sapifix-zip", str(bad))
    assert code == 2 and "not the SapiFix v1.4.0" in out
    assert world.snapshot() == before


def test_apply_downloads_when_no_zip_given(world):
    fresh_world(world)
    urls = []

    def fetch(url, accept=None):
        urls.append(url)
        return world.zip_path.read_bytes()

    assert apply(world, *FULL, fetch=fetch)[0] == 0
    assert urls == [wtf.SAPIFIX_ZIP_URL]


def test_apply_registration_failure_is_reported_and_undoable(world):
    wp, cfg = fresh_world(world)
    originals = {p: p.read_bytes() for p in (wp / "system.reg", cfg)}
    FakeRunner.code, FakeRunner.registers = 1, False
    code, out = apply(world, *FULL, "--sapifix-zip", str(world.zip_path))
    assert code == 1 and "Registering SapiFix failed" in out and "python3 wow-tts-fix.py undo" in out
    assert manifest(sessions(world)[0])["steps"][-1]["op"] == "register_sapifix"
    code, out = undo(world, "--yes")
    assert code == 0, out
    for p, data in originals.items():
        assert p.read_bytes() == data
    assert not (wp / "drive_c/Program Files/SapiFix").exists()


def test_apply_voice_test_creates_and_removes_the_script(world):
    wp, _ = fresh_world(world)
    code, out = apply(world, "--yes", "--voice", "female", "--voice-test", "--sapifix-zip", str(world.zip_path),
                      answers=["i"])
    assert code == 0, out
    assert FakeRunner.calls[-1] == [wtf.CSCRIPT_WIN, "//NoLogo", "C:\\" + wtf.VOICE_TEST_FILE]
    assert not (wp / "drive_c" / wtf.VOICE_TEST_FILE).exists()
    assert manifest(sessions(world)[0])["steps"][-1]["op"] == "voice_test"


def test_apply_replaces_an_untested_dll_with_backup(world):
    wp, _ = fresh_world(world, dll=b"some other build")
    assert apply(world, *FULL, "--sapifix-zip", str(world.zip_path))[0] == 0
    dll_step = [st for st in manifest(sessions(world)[0])["steps"] if st["op"] == "install_sapifix_dll"][0]
    assert (sessions(world)[0] / dll_step["files"][0]["backup"]).read_bytes() == b"some other build"
    assert (wp / "drive_c/Program Files/SapiFix/sapifix.dll").read_bytes() == FAKE_DLL


# --------------------------------------------------------------------------- undo


def test_undo_restores_everything_exactly(world):
    wp, cfg = fresh_world(world)
    before = world.snapshot()
    files_before = {p: v for p, v in before.items() if v[0] == "file"}
    assert apply(world, *FULL, "--sapifix-zip", str(world.zip_path))[0] == 0
    FakeRunner.calls = []
    code, out = undo(world, "--yes")
    assert code == 0, out
    assert FakeRunner.calls == []  # unchanged registry: restored from the backup, no regsvr32 /u needed
    after = world.snapshot()
    for p, v in files_before.items():
        assert after[p][:2] == v[:2], p
    assert not (wp / "drive_c/Program Files/SapiFix").exists()
    apply_session = [s for s in sessions(world) if not s.name.endswith("-undo")][0]
    assert manifest(apply_session)["undone"]["complete"] is True
    code, out = undo(world, "--yes")
    assert code == 0 and "nothing to undo" in out


def test_undo_dry_run_writes_nothing(world):
    fresh_world(world)
    apply(world, *FULL, "--sapifix-zip", str(world.zip_path))
    before = world.snapshot()
    code, out = undo(world, "--dry-run")
    assert code == 0 and "restore" in out and "--dry-run" in out
    assert world.snapshot() == before


def test_undo_changed_files_kept_on_no(world):
    """Files changed since apply, user says no: only our own lines are put back, regsvr32 /u for SapiFix."""
    wp, cfg = fresh_world(world)
    assert apply(world, *FULL, "--sapifix-zip", str(world.zip_path))[0] == 0
    # The game and Wine change both files after apply.
    with open(str(cfg), "ab") as f:
        f.write(b'SET newSetting "5"\r\n')
    with open(str(wp / "system.reg"), "a") as f:
        f.write('[Software\\\\Later] 1\n"x"="y"\n\n')
    FakeRunner.calls = []
    # Only the two changed files are asked about: Config.wtf? no; system.reg? no; then confirm: yes.
    code, out = undo(world, answers=["n", "n", "i"])
    assert code == 0, out
    assert cfg.read_bytes() == (b'SET Sound_MasterVolume "0.3"\r\nSET winePlatformTTS "0"\r\nSET gxApi "D3D12"\r\n'
                                b'SET newSetting "5"\r\n')
    reg = wtf.Registry.load(wp / "system.reg")
    assert reg.value(r"Software\Later", "x") == "y"
    assert not wtf.sapifix_any_registration(reg, wp)
    assert [tok for _, tok in wtf.default_voice_tokens(reg)] == [wtf.TOKEN_MALE] * 2
    assert FakeRunner.calls == [[wtf.REGSVR32_WIN, "/u", "/s", wtf.SAPIFIX_DLL_WIN]]
    assert not (wp / "drive_c/Program Files/SapiFix/sapifix.dll").exists()
    undo_session = [s for s in sessions(world) if s.name.endswith("-undo")][0]
    saved = {p.name.split("-", 1)[1] for p in (undo_session / "files").iterdir()}
    assert {"Config.wtf", "system.reg"} <= saved  # the state before the undo was saved


def test_undo_changed_files_restored_on_yes(world):
    wp, cfg = fresh_world(world)
    original = cfg.read_bytes()
    apply(world, *FULL, "--sapifix-zip", str(world.zip_path))
    with open(str(cfg), "ab") as f:
        f.write(b'SET newSetting "5"\r\n')
    answers = ["i"] + ["i"]  # restore Config.wtf anyway: yes; confirm: yes
    code, out = undo(world, answers=answers)
    assert code == 0, out
    assert cfg.read_bytes() == original


def test_undo_refuses_while_wow_runs(world):
    wp, _ = fresh_world(world)
    apply(world, *FULL, "--sapifix-zip", str(world.zip_path))
    world.add_process(90, "Wow.exe", [r"C:\WoW\_retail_\Wow.exe"], environ={"WINEPREFIX": str(wp)})
    before = world.snapshot()
    code, out = undo(world, "--yes")
    assert code == 1 and "Wow.exe (PID 90)" in out
    assert world.snapshot() == before


def test_undo_named_session_and_unknown_session(world):
    fresh_world(world)
    apply(world, *FULL, "--sapifix-zip", str(world.zip_path))
    name = sessions(world)[0].name
    assert undo(world, "--yes", "--session", "nope")[0] == 1
    assert undo(world, "--yes", "--session", name)[0] == 0
    code, out = undo(world, "--yes", "--session", name)
    assert code == 0 and "already undone" in out


# --------------------------------------------------------------------------- the real ProtonRunner, fake proton


def fake_proton(world, body):
    p = world.base / "fakeproton"
    world.write(p / "proton", "#!/bin/sh\n" + body)
    world.write(p / "files/bin/wineserver", '#!/bin/sh\nprintf "%s\\n" "wineserver $* WINEPREFIX=$WINEPREFIX"\n')
    world.write(p / "files/lib/wine/x86_64-unix/protontts.so", b"x")
    for f in (p / "proton", p / "files/bin/wineserver"):
        f.chmod(f.stat().st_mode | stat.S_IXUSR)
    return wtf.inspect_proton(p)


def test_proton_runner_passes_the_guides_variables(world):
    wp = world.standard()
    # printf, not echo: dash's echo (Debian's /bin/sh) turns the \r of C:\...\regsvr32 into a carriage return.
    proton = fake_proton(world, 'printf "%s\\n" "DATA=$STEAM_COMPAT_DATA_PATH '
                                'CLIENT=$STEAM_COMPAT_CLIENT_INSTALL_PATH VOICES=$PROTON_VOICE_FILES '
                                'WP=${WINEPREFIX-unset} ARGS=$*"\nexit 3\n')
    world.env.environ["WINEPREFIX"] = "/somewhere/else"
    layout = wtf.detect_layout(world.prefix)
    runner = wtf.ProtonRunner(world.env, proton, layout, world.faugus_data / "voices")
    log = world.base / "run.log"
    res = runner.run([wtf.REGSVR32_WIN, "/s", wtf.SAPIFIX_DLL_WIN], 20, log)
    assert (res.code, res.timed_out, res.server_stopped) == (3, False, True)
    text = log.read_text()
    assert "DATA=%s " % world.prefix in text
    assert "CLIENT=%s " % (world.home / ".local/share/Steam") in text
    assert "VOICES=%s " % (world.faugus_data / "voices") in text
    assert "WP=unset" in text
    assert "ARGS=run %s /s %s" % (wtf.REGSVR32_WIN, wtf.SAPIFIX_DLL_WIN) in text
    assert "wineserver -k WINEPREFIX=%s" % wp in text


def test_proton_runner_timeout_ends_only_its_own_group(world):
    world.standard()
    proton = fake_proton(world, "sleep 30 &\nsleep 30\n")
    runner = wtf.ProtonRunner(world.env, proton, wtf.detect_layout(world.prefix), None)
    res = runner.run(["x.exe"], 1, world.base / "run.log")
    assert res.timed_out and res.code is None


def test_apply_refuses_a_non_faugus_prefix(world):
    world.add_proton()
    c = world.home / ".local/share/Steam/steamapps/compatdata/999"
    world.add_prefix(prefix=c, layout="steam", platform_tts=None, dll=None)
    before = world.snapshot()
    code, out = apply(world, *FULL, "--prefix", str(c), "--sapifix-zip", str(world.zip_path))
    assert code == 2 and "only on Faugus prefixes" in out
    assert world.snapshot() == before


def test_apply_latest_replaces_an_older_dll(world, monkeypatch):
    fresh_world(world, dll=FAKE_DLL)
    new_zip = make_zip(dll=b"v1.5.0 build")
    api = json.dumps({"tag_name": "v1.5.0", "assets": [{
        "name": wtf.SAPIFIX_ASSET, "browser_download_url": "https://example.invalid/new.zip",
        "digest": "sha256:" + hashlib.sha256(new_zip).hexdigest()}]}).encode()
    monkeypatch.setattr(wtf, "verify_signature", lambda dll, work: (True, "ok"))
    code, out = apply(world, *FULL, "--sapifix-version", "latest",
                      fetch=lambda url, accept=None: api if url == wtf.SAPIFIX_API_LATEST else new_zip)
    assert code == 0, out
    assert (world.prefix / "drive_c/Program Files/SapiFix/sapifix.dll").read_bytes() == b"v1.5.0 build"
    assert "not tested" in out


# --------------------------------------------------------------------------- wizard


def test_wizard_sets_everything_up(world):
    wp, cfg = fresh_world(world)
    code, out = wizard(world, zip_path=world.zip_path, answers=["1", "i", "n"])
    assert code == 0, out
    assert "[MISSING]" in out and "Some of it is still missing" in out
    assert out.count("[OK]") >= 10 and "Everything is set up." in out, out
    assert 'SET winePlatformTTS "1"' in cfg.read_text()
    assert wtf.sapifix_registered(wtf.Registry.load(wp / "system.reg"), wp)
    assert len(sessions(world)) == 1


def test_wizard_with_nothing_to_do_changes_nothing(world):
    world.standard()
    before = world.snapshot()
    code, out = wizard(world, answers=[])
    assert code == 0 and "Everything is set up." in out and "[MISSING]" not in out
    assert world.snapshot() == before


def test_wizard_cancelled_changes_nothing(world):
    fresh_world(world)
    before = world.snapshot()
    code, out = wizard(world, zip_path=world.zip_path, answers=["1", "n"])
    assert code == 1 and world.snapshot() == before


def test_wizard_without_terminal_only_explains(world):
    fresh_world(world)
    before = world.snapshot()
    code, out = wizard(world)
    assert code == 1 and "apply --yes" in out and world.snapshot() == before


def test_wizard_waits_until_the_game_is_closed(world):
    wp, cfg = fresh_world(world)
    world.add_process(90, "Wow.exe", [r"C:\WoW\_retail_\Wow.exe"], environ={"WINEPREFIX": str(wp)})
    answers = iter(["", "1", "i", "n"])

    def answer(question):
        a = next(answers)
        if question == wtf.t("wizard.press_enter"):
            import shutil
            shutil.rmtree(str(world.proc / "90"))  # the user closed the game
        return a

    args = wtf.build_parser().parse_args([])
    args.sapifix_zip = world.zip_path
    buf = io.StringIO()
    prompter = wtf.Prompter(interactive=True, assume_yes=False, out=buf, input_fn=answer)
    code = wtf.run_wizard(world.env, args, wtf.Printer(buf, color=False), prompter, runner_factory=FakeRunner,
                          fetch=no_fetch)
    out = buf.getvalue()
    assert code == 0, out
    assert "Close both completely" in out and 'SET winePlatformTTS "1"' in cfg.read_text()


def test_wizard_quit_while_the_game_runs(world):
    wp, _ = fresh_world(world)
    world.add_process(90, "Wow.exe", [r"C:\WoW\_retail_\Wow.exe"], environ={"WINEPREFIX": str(wp)})
    before = world.snapshot()
    code, out = wizard(world, answers=["q"])
    assert code == 1 and world.snapshot() == before


def test_wizard_non_faugus_prefix_points_to_the_issues(world):
    world.add_proton()
    other = world.home / "Games/other-launcher/pfx"
    world.add_prefix(prefix=other, layout="umu")
    before = world.snapshot()
    code, out = wizard(world, "--prefix", str(other))
    assert code == 2 and "not a Faugus prefix" in out and "only Faugus Launcher" in out
    assert wtf.ISSUES_URL in out and world.snapshot() == before


def test_wizard_without_faugus(world):
    code, out = wizard(world)
    assert code == 1 and "Faugus Launcher was not found" in out and wtf.ISSUES_URL in out


def test_wizard_with_nothing_to_do_ignores_the_running_game(world):
    wp = world.standard()
    world.add_process(90, "Wow.exe", [r"C:\WoW\_retail_\Wow.exe"], environ={"WINEPREFIX": str(wp)})
    world.add_process(91, "wineserver", ["wineserver"], cwd="/tmp/.wine-1000/" + wtf.wineserver_dir_name(wp))
    before = world.snapshot()
    code, out = wizard(world, answers=[])  # any question would fail: there are no answers
    assert code == 0, out
    assert "Everything is set up." in out and "up to ~30 s behind" in out
    assert "Close both completely" not in out and "Running programs" not in out
    assert world.snapshot() == before


def test_wizard_asks_to_close_the_game_only_when_there_is_something_to_do(world):
    wp, _ = fresh_world(world)
    world.add_process(90, "Wow.exe", [r"C:\WoW\_retail_\Wow.exe"], environ={"WINEPREFIX": str(wp)})
    before = world.snapshot()
    code, out = wizard(world, answers=["q"])
    assert code == 1 and "Close both completely" in out and "Wow.exe (PID 90)" in out
    assert "Everything is set up." not in out and world.snapshot() == before


@pytest.mark.parametrize("lang,most", [("en", "what most players use"), ("hu", "a legtöbb játékos ezt használja")])
def test_the_in_game_hint_names_audio_assist_in_order(monkeypatch, lang, most):
    monkeypatch.setattr(wtf, "LANG", lang)
    text = wtf.t("apply.ingame")
    assert "Options -> Accessibility -> Audio Assist" in text and "Text to Speech," not in text
    order = [text.index(x) for x in ("Combat Audio Alerts -> Combat Speaker Voice", "Chat Text to Speech (Configure "
                                     "Text to Speech)", "Screen Narrator -> Screen Narrator Voice")]
    assert order == sorted(order) and most in text
    assert "libritts-r 14" in text and "libritts-r 3" in text and "Voice Chat" not in text


def test_apply_ends_with_the_in_game_hint(world):
    fresh_world(world)
    code, out = apply(world, *FULL, "--sapifix-zip", str(world.zip_path))
    assert code == 0 and out.rstrip().endswith("Screen Narrator -> Screen Narrator Voice")


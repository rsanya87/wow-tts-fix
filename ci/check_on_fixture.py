#!/usr/bin/env python3
"""Build a fixture Faugus prefix in a temporary folder and run `wow-tts-fix.py check` on it
as a real process (HOME pointed at the fixture). Used by the container runs and CI.

It never touches a real prefix: the fixture's home, Faugus data, Proton and prefix all
live under a fresh temporary folder, and its z: drive points into that folder too.
Exits non-zero if the check does not report the expected state.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from conftest import World, wtf  # noqa: E402


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="wow-tts-fix-fixture-") as tmp:
        world = World(Path(tmp))
        world.standard()
        env = {"HOME": str(world.home), "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LC_ALL": "C"}
        for lang, marker in (("en", "check (read only"), ("hu", "ellenőrzés (csak olvas")):
            res = subprocess.run([sys.executable, str(ROOT / "wow-tts-fix.py"), "--lang", lang, "check"],
                                 env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
            out = res.stdout.decode("utf-8", "replace").replace(tmp, "<fixture>")
            print(out)
            lines = [ln for ln in out.splitlines() if ln.startswith("[")]
            problems = []
            if res.returncode != 0:
                problems.append("exit code %d, expected 0" % res.returncode)
            if marker not in out:
                problems.append("no %r in the output" % marker)
            # The fixture DLL is not the pinned v1.4.0, so that one step is a warning; all else is OK.
            not_ok = [ln for ln in lines if not ln.startswith("[OK]")]
            if len(not_ok) != 1 or "SapiFix" not in not_ok[0]:
                problems.append("unexpected steps: %r" % not_ok)
            if problems:
                print("FAILED (%s): %s" % (lang, "; ".join(problems)))
                return 1
    print("check on the fixture prefix: OK (Python %s)" % sys.version.split()[0])
    return 0


if __name__ == "__main__":
    sys.exit(main())

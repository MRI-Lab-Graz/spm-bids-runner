"""The image build must survive upstream MACS moving past the commit bidspm pins (detached HEAD)."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

DOCKERFILE = Path(__file__).resolve().parents[1] / "containers" / "dockerfile" / "dockerfile"
TARGET = "/opt/spm/toolbox/MACS"


@unittest.skipUnless(shutil.which("git"), "needs git")
class TestMacsPull(unittest.TestCase):
    def test_pull_works_when_pinned_commit_is_behind_upstream(self):
        text = DOCKERFILE.read_text().replace("\\\n", " ")
        step = next(l for l in text.splitlines() if l.startswith("RUN") and f"git -C {TARGET} pull" in l)
        commands = [c.strip() for c in step.split("&&") if f"git -C {TARGET}" in c]
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        with tempfile.TemporaryDirectory() as tmp:
            def sh(cmd):
                return subprocess.run(cmd, shell=True, cwd=tmp, env=env, capture_output=True, text=True)

            setup = ("git init -q sub && git -C sub commit -q --allow-empty -m pinned && "
                     "git -C sub commit -q --allow-empty -m newer && git -C sub checkout -q HEAD~1 && "
                     "git clone -q sub toolbox")
            self.assertEqual(sh(setup).returncode, 0)
            pinned = sh("git -C toolbox rev-parse HEAD").stdout
            script = " && ".join(commands).replace(TARGET, str(Path(tmp, "toolbox")))
            # the build step, then bidspm's own start-up pull
            for cmd in (script, "git -C toolbox pull"):
                result = sh(cmd)
                self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(sh("git -C toolbox rev-parse HEAD").stdout, pinned)


if __name__ == "__main__":
    unittest.main()

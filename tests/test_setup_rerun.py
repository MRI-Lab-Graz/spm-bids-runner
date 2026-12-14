"""After `git pull`, running setup.sh again must install what the new version needs, not exit at the install lock."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SETUP = Path(__file__).resolve().parent.parent / "scripts" / "setup.sh"


def _installed(tmp_path, uv_exit=0):
    """A repo that was set up before: lock, .venv, chosen container file, and a uv that only records its calls."""
    for d in ("scripts", "build", ".venv", "containers"):
        (tmp_path / d).mkdir()
    shutil.copy(SETUP, tmp_path / "scripts" / "setup.sh")
    (tmp_path / ".install.lock").touch()
    (tmp_path / ".venv" / "marker").touch()
    (tmp_path / "containers" / "container.json").write_text("default")
    (tmp_path / "containers" / "container_active.json").write_text("mine")
    uv = tmp_path / "build" / "uv"
    uv.write_text(f'#!/bin/sh\necho "$@" >> uv_calls\n[ "$1" = sync ] && exit {uv_exit}\nexit 0\n')
    uv.chmod(0o755)
    return subprocess.run(["bash", "scripts/setup.sh"], cwd=tmp_path, capture_output=True, text=True, timeout=60)


@pytest.mark.skipif(os.name != "posix", reason="bash script")
def test_a_second_run_updates_the_packages_and_keeps_the_rest(tmp_path):
    done = _installed(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "sync --managed-python --frozen --inexact" in (tmp_path / "uv_calls").read_text().splitlines()
    assert (tmp_path / ".venv" / "marker").exists()
    assert (tmp_path / "containers" / "container_active.json").read_text() == "mine"
    assert "--force" in done.stdout


@pytest.mark.skipif(os.name != "posix", reason="bash script")
def test_a_failed_update_is_an_error(tmp_path):
    done = _installed(tmp_path, uv_exit=1)
    assert done.returncode != 0 and "uv sync failed" in done.stdout

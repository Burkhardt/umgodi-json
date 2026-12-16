"""Local mirror of PitSeeder and Cava's repeat, missing-target and empty-result cases."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("name", ["jpit", "umgodi"])
def test_local_cli_distinguishes_repeat_missing_and_empty(tmp_path, name):
	cli = Path(sys.executable).parent / (name + (".exe" if os.name == "nt" else ""))
	source = tmp_path / "drivers.json"
	source.write_text('[{"Id":"A","Name":"Max"}]', encoding="utf-8")

	def run(code, *args):
		result = subprocess.run([cli, *args, "-n", "-r", str(tmp_path) + os.sep],
			capture_output=True, text=True, timeout=30)
		assert result.returncode == code, (args, result.stdout, result.stderr)
		return result.stdout

	assert "1 written, 0 unchanged" in run(0, "seed", "Driver", "-s", source)
	assert "0 written, 1 unchanged" in run(0, "seed", "Driver", "-s", source)
	assert json.loads(run(0, "get", "Driver", "A", "--select", "Name")) == "Max"
	run(1, "grep", "Max", "Missing", "--json")
	assert json.loads(run(0, "grep", "Absent", "Driver", "--json")) == []
	run(2, "list", "--json")  # argparse usage errors
	listing = run(0, "list", "-al")
	assert "local directory" in listing and "Driver" in listing and "KB" in listing
	run(1, "get", "Driver", "A", "--where", "Name == 'Max'")
	assert len(json.loads(run(0, "history", "Driver", "A", "--json"))) == 1
	assert "Tombstoned entity 'A'" in run(0, "del", "Driver", "A")
	assert json.loads(run(0, "get", "Driver", "--json")) == []

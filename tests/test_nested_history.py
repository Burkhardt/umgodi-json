"""A ChangeFile group boundary must never decide which revisions survive."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from umgodi.canonical import canonical_with_hash, parse_iso_timestamp
from umgodi.changes import ChangeFile
from umgodi.cli import main


@pytest.fixture(params=["flat", "nested", "mixed_ids", "overlap"])
def history_root(pit_test_root, request):
	first = {"Id": "A", "Modified": "2026-12-11T10:00:00.0000001Z", "Deleted": False, "Name": "first"}
	other = {"Id": "B", "Modified": "2026-12-11T10:00:01.0000002Z", "Deleted": False, "Name": "other"}
	last = {"Id": "A", "Modified": "2026-12-11T10:00:02.0000003Z", "Deleted": False, "Name": "last"}
	rows = {
		"flat": [first, other, last],
		"nested": [[first], [other], [last]],
		"mixed_ids": [[last, other, first]],
		"overlap": [[last], other, [first, last]],
	}[request.param]
	directory = pit_test_root / "Revisions"
	directory.mkdir()
	(directory / "Revisions.pit").write_text("[]", encoding="utf-8")
	payload, digest = canonical_with_hash(rows)
	stem = ChangeFile.compose_name(parse_iso_timestamp(last["Modified"]), "Peer-app-42", digest)
	(directory / f"{stem}.json").write_text(payload, encoding="utf-8")
	return pit_test_root


def test_jpit_replays_each_id_once_per_revision(history_root, capsys):
	for key, names in [("A", ["last", "first"]), ("B", ["other"])]:
		assert main(["history", "Revisions", key, "-r", str(history_root), "-n"]) == 0
		assert [row["Name"] for row in json.loads(capsys.readouterr().out)] == names
	assert not list(history_root.rglob("*.flag"))


def test_pits_matches_jpit_history(history_root, capsys):
	dll = Path(__file__).resolve().parents[2] / "PitSeeder/pits/bin/Release/net10.0/pits.dll"
	if not dll.is_file() or not shutil.which("dotnet"):
		pytest.skip("Build the sibling pits Release project for cross-engine parity")
	for key in ("A", "B"):
		args = ["history", "Revisions", key, "-r", str(history_root), "-n"]
		assert main(args) == 0
		expected = json.loads(capsys.readouterr().out)
		result = subprocess.run(["dotnet", str(dll), *args], capture_output=True, text=True, timeout=30)
		assert result.returncode == 0, result.stderr
		actual = json.loads(result.stdout)
		# Normalize only the UTC suffix, preserving all seven fractional digits.
		for row in actual:
			row["Modified"] = row["Modified"].replace("+00:00", "Z")
		assert actual == expected
	assert not list(history_root.rglob("*.flag"))

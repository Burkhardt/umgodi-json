"""Provider test support for isolated, pytest-owned pit directories only."""
import json
from pathlib import Path

from inqaba import InqPath
from umgodi import Pit, PitSaveOutcome
from umgodi.fs import safe_write_in_place


def empty_pit(directory: Path, name: str | None = None) -> Path:
	"""Create a real empty snapshot before introducing any peer claims or changes."""
	with Pit(InqPath.from_directory(directory), name or directory.name, unflagged=True) as pit:
		assert pit.save(force=True).outcome == PitSaveOutcome.WROTE
		return Path(pit.canonical_file)


def _snapshot(directory: Path, name: str | None = None):
	# Resolve via the provider without loading history or replaying ChangeFiles.
	with Pit(InqPath.from_directory(directory), name or directory.name,
		read_only=True, autoload=False) as pit:
		return pit.canonical_file


def install_history(directory: Path, model: list | dict) -> Path:
	"""Preserve imported timestamps, legacy IDs and decision envelopes exactly."""
	target = _snapshot(directory)
	assert not target.exists()
	safe_write_in_place(target, json.dumps(model))
	return Path(target)


def copy_csharp_person(directory: Path) -> Path:
	source = _snapshot(Path(__file__).parent / "fixtures", "Person")
	target = _snapshot(directory, "Person")
	assert not target.exists()
	target.write_bytes(source.read_bytes())
	return Path(target)


def snapshot_bytes(directory: Path) -> bytes:
	"""Observe disk bytes independently of the projected living state."""
	return _snapshot(directory).read_bytes()

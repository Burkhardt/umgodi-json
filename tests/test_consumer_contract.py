"""Single-host AIA contracts. Engenho owns cross-machine propagation checks."""
from .pit_fixtures import empty_pit
import json

import pytest
from inqaba import InqPath
from umgodi import Pit, PitSaveOutcome
from umgodi.item import PitItem


@pytest.fixture
def seeded(pit_test_root):
	with Pit.open(InqPath.from_directory(pit_test_root / "Activity"), unflagged=True) as pit:
		pit.add({
			"Id": "A1", "Who": {"Owner": "O", "Observer": "B"},
			"Steps": ["old", "obsolete"], "Status": "Pending", "UseCase": "Create",
		})
		yield pit


def test_g04_nested_delta_retains_both_siblings(seeded):
	delta = PitItem(id="A1")
	delta.extend_with({"Who": {"Auditor": "A"}})
	assert seeded.add(delta)
	assert seeded["A1"]["Who"] == {"Owner": "O", "Observer": "B", "Auditor": "A"}
	assert seeded.historic_items["A1"].history[0]["Who"] == {"Auditor": "A"}


def test_g06_array_delta_replaces_all_entries(seeded):
	assert seeded.add(PitItem({"Id": "A1", "Steps": ["new"]}))
	assert seeded["A1"]["Steps"] == ["new"]


def test_g07_one_delta_sets_and_tombstones(seeded):
	delta = PitItem(id="A1")
	delta.extend_with({"Status": "Doing"})
	delta.delete_property_path("UseCase")
	assert seeded.add(delta)
	newest, original = seeded.historic_items["A1"].history
	assert original["UseCase"] == "Create"
	assert newest["Status"] == "Doing"
	assert "UseCase" in newest and newest["UseCase"] is None
	assert seeded["A1"]["Status"] == "Doing"
	assert "UseCase" not in seeded["A1"]


@pytest.mark.parametrize("dirty", [False, True], ids=["g10-peer-write", "g11-ticket-loss"])
def test_load_adopts_peer_and_preserves_edits(pit_test_root, dirty):
	directory = pit_test_root / "Activity"
	directory.mkdir()
	empty_pit(directory)
	path = InqPath.from_directory(directory)
	with Pit.open(path) as pit:
		if dirty:
			acquired, _ = pit.try_acquire_master()
			assert acquired
			pit.add({"Id": "A1", "Status": "Doing"})
			assert pit.invalid()
			assert not list(directory.glob("*.json"))

		pit.canonical_file.write_text(json.dumps([[{
			"Id": "A1", "Modified": "2025-01-01T00:00:00Z", "Deleted": False, "Name": "Peer",
		}]]))
		pit.master_flag.update(originator="Peer-app-123")
		assert pit.load()
		assert pit["A1"]["Name"] == "Peer"
		if not dirty:
			pit["A1"]["Status"] = "Doing"
		assert pit["A1"]["Status"] == "Doing"
		assert pit.invalid()
		assert pit.save().outcome == PitSaveOutcome.PUBLISHED_AS_CHANGES

	with Pit.open(path, read_only=True, unflagged=True) as reader:
		assert reader["A1"]["Status"] == "Doing"
		assert reader["A1"]["Name"] == "Peer"


def test_g05_fresh_fragment_tombstones_only_one_nested_key(seeded):
	delta = PitItem(id="A1")
	delta.delete_property_path("Who.Observer")
	assert seeded.add(delta)
	assert seeded.historic_items["A1"].history[0]["Who"] == {"Observer": None}
	assert seeded["A1"]["Who"] == {"Owner": "O"}


def test_g12_readd_after_extend_exposes_new_value(seeded):
	item = seeded["A1"]
	item.extend_with({"Status": "Doing"})
	assert seeded.add(item) is False
	assert seeded["A1"] is item
	assert seeded["A1"]["Status"] == "Doing"

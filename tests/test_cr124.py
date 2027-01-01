"""Shared CR124 payloads and Vasco's loss reproductions."""
import json
from pathlib import Path

import pytest
from inqaba import InqPath
from umgodi import Pit, PitItem, NullPropertyError
from umgodi.cli import main

data = json.loads(Path(__file__).with_name("cr124.json").read_text())


@pytest.mark.parametrize("initial", data["school"])
def test_school(initial, pit_test_root):
	path = InqPath.from_directory(pit_test_root / "School")
	with Pit.open(path, unflagged=True) as pit:
		pit.add({"Id": "S", **initial})
		pit.add({"Id": "Other", **data["school"][1]})
		pit["Other"].delete_property("SchoolName")
		assert pit["Other"]["School"] == "CMS" and "SchoolName" not in pit["Other"]
		pit.save()
		before = pit["S"].to_dict()
		with pytest.raises(NullPropertyError):
			pit["S"].merge(data["invalid"])
		assert pit["S"].to_dict() == before and len(pit.historic_items["S"]) == 1
		assert not pit.invalid()
	with Pit.open(path, unflagged=True) as pit:
		s = pit["S"]
		assert s.get("School") == initial.get("School")
		s.extend_with(data["valid"])
		assert s["School"] == "PLHS" and s["SchoolName"] == "Correia Middle School"
		s.extend_with(data["pair"])
		assert s["SchoolName"] == "Point Loma High School"
		s.delete_property("SchoolName")
		assert "SchoolName" not in s


def test_vasco_and_live_removals(pit_test_root):
	with Pit.open(InqPath.from_directory(pit_test_root / "Person"), unflagged=True) as pit:
		pit.add({"Id": "A", **data["vasco"], **data["live"], "Deep": {"B": {"C": 1}}})
		item = pit["A"]
		before = item.to_dict()
		with pytest.raises(NullPropertyError):
			PitItem({"Id": "A", **data["mixed"]})
		for patch in (data["mixed"], data["nested"], {"Id": "A", "F": None}):
			with pytest.raises(NullPropertyError):
				item.set_property(patch)
		with pytest.raises(ValueError, match=r"Cannot remove 'Who\.A' directly"):
			del item["Who"]["A"]
		with pytest.raises(ValueError, match=r"Cannot remove 'Deep\.B\.C' directly"):
			del item["Deep"]["B"]["C"]
		with pytest.raises(ValueError):
			item["Who"]["A"] = None
		delta = PitItem(id="A")
		delta["F"] = data["invalid"]["SchoolName"]
		with pytest.raises(NullPropertyError):
			pit.add(delta)
		with pytest.raises(NullPropertyError):
			pit.add(delta, refresh_modified=False)
		with pytest.raises(ValueError):
			pit.add(PitItem(id="A", deleted=bool(data["live"])))
		assert item.to_dict() == before == pit.get("A").to_dict()
		assert len(pit.historic_items["A"]) == 1
		item.extend_with(data["values"])
		assert item["Data"] == data["values"]["Data"]
		item["Who.A"] = 1
		item.delete_property("Who.A")
		assert "Who.A" not in item and "A" in item["Who"]


def test_assignment_replaces_patch_merges(pit_test_root):
	path = InqPath.from_directory(pit_test_root / "Album")
	with Pit.open(path, unflagged=True) as pit:
		pit.add({"Id": "A", **data["votes"]})
		item = pit["A"]
		class PrivateVote:
			pass
		for unsupported in (PrivateVote(), {"vote"}):
			with pytest.raises(TypeError):
				item.extend_with({"Prepared": True, "Votes": {"p1": unsupported}})
			assert "Prepared" not in item and item["Votes"] == data["votes"]["Votes"]
		item.extend_with(data["vote"])
		assert item["Votes"]["p1"]["Rejected"] == "1"
		assert item["Votes"]["p2"]["Accepted"] == "5"
		item["Votes"]["p1"] = {"Accepted": "9"}
		item["Start"] = "2026-12-30T18:00:00-08:00"
		pit.save()
	with Pit.open(path, unflagged=True) as pit:
		assert pit["A"]["Votes"] == {"p1": {"Accepted": "9"}, "p2": {"Accepted": "5"}}
		assert pit["A"]["Start"] == "2026-12-30T18:00:00-08:00"


def test_invalid_last_row_or_group(pit_test_root):
	root = pit_test_root / "target"
	for name in ("Person", "Object", "Place", "Activity"):
		rows = [{"Id": "ok"}]
		if name == "Activity":
			rows.append({"Id": "bad", **data["mixed"]})
		(pit_test_root / (name + ".json5")).write_text(json.dumps(rows))
	for args in (["Person", "-s", str(pit_test_root / "Activity.json5")], ["--wwwa", "-s", str(pit_test_root)]):
		assert main(["seed", *args, "-r", str(root), "-n"]) != 0
		assert not root.exists()


def test_cr127_note_intent(pit_test_root):
	path = InqPath.from_directory(pit_test_root / "Notes")
	with Pit.open(path, unflagged=True) as pit:
		pit.add(PitItem({"Id": "B", "Note": 0}))
		assert pit["B"].to_dict()["Note"] == "0"
		pit.add(PitItem("A", note="first"))
		pit.add(PitItem("A"))
		assert "Note" not in pit.historic_items["A"][0].to_dict()
		assert pit["A"].note == "first"
		pit.add(PitItem("A", note=""))
		assert pit["A"].to_dict()["Note"] == ""
		item = pit["A"]
		item.note = "again"
		with pytest.raises(NullPropertyError):
			item.note = data["mixed"]["What"]
		with pytest.raises(NullPropertyError):
			PitItem("A", note=None)
		item["Votes"] = {"7011": 1}
		item.delete_property_path("Note")
		assert item.to_dict()["Note"] == ""
		pit.save()
	with Pit.open(path, unflagged=True) as pit:
		assert pit["A"].to_dict()["Note"] == ""
		assert pit.historic_items["A"][0].to_dict()["Note"] == ""
		assert pit.historic_items["A"][2].note == "again"

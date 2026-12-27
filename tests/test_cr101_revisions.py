"""CR101 retained history, decision convergence and detached projections."""
from .pit_fixtures import install_history
import json
from pathlib import Path

import pytest
from inqaba import InqPath

from umgodi import revisions as rev
from umgodi.canonical import parse_iso_timestamp
from umgodi.cli import main
from umgodi.history import PitItems
from umgodi.item import PitItem
from umgodi.store import Pit


def row(tick, key="V", **fields):
	return {"Id": key, "Deleted": False, "Modified": f"2026-01-01T00:00:00.{tick:07}Z", **fields}


def rid(raw):
	return rev.revision_id(PitItem(raw, invalidate=False))


def setup_pit(root, *rows, enabled=False):
	directory = root / "Driver"
	directory.mkdir()
	model = [[r] for r in rows]
	return install_history(directory, {"Format": rev.FORMAT, "Histories": model} if enabled else model)


def test_shared_bytes():
	path = Path(__file__).resolve().parents[2] / "JsonPit/JsonPit.Tests/cr101-identity.json"
	if not path.exists():
		pytest.skip("Shared vector requires the umbrella checkout")
	for vector in json.loads(path.read_text()):
		item = PitItem(vector["Fragment"], invalidate=False)
		assert rev.revision_bytes(item).decode() == vector["Bytes"]
		assert rev.revision_id(item) == vector["RevisionId"]


def test_preview_no_mutation(pit_test_root):
	first = row(1, BestLapTime=81430)
	second = row(2, BestLapTime=80410)
	laps = [row(i, str(i), Lap=t) for i, t in enumerate([81430, 81650, 80410, 80530], 1)]
	path = setup_pit(pit_test_root, first, second, *laps)
	before = path.read_bytes()
	with Pit.open(InqPath.from_directory(path.parent), read_only=True, unflagged=True) as pit:
		live = pit.get("V")
		result = pit.get_without("V", [rid(second)] * 2)
		assert result["BestLapTime"] == 81430
		assert min(x["Lap"] for x in pit.preview([rid(laps[2])]).values() if "Lap" in x) == 80530
		assert pit.get_without("V", [rid(first), rid(second)]) is None
		for bad in ("short", "r1-" + "0"*64, rid(laps[0])):
			with pytest.raises(ValueError):
				pit.get_without("V", [bad])
		with pytest.raises(ValueError):
			pit.get_without("V", [rid(second)], parse_iso_timestamp(first["Modified"]))
		assert pit.get_without("V", [rid(second)], parse_iso_timestamp(second["Modified"]))["BestLapTime"] == 81430
		assert pit.get("V") is live and live["BestLapTime"] == 80410 and not pit.invalid()
	assert list(path.parent.iterdir()) == [path] and path.read_bytes() == before


def test_sparse_cli(pit_test_root, capsys):
	first = row(1, Address={"Zip": 8001, "Street": "Old"}, Team="Blue")
	second = row(2, Address={"Zip": 8002})
	third = row(3, Email="last", Address={"Street": None})
	fourth = row(4, Address={"Zip": 8003})
	setup_pit(pit_test_root, first, second, third, fourth)
	def query(*args):
		assert main(["get", "Driver", "--json", "-r", str(pit_test_root), "--without", rid(second), *args]) == 0
		return json.loads(capsys.readouterr().out)
	assert query("V")["Address"] == {"Zip": 8003}
	assert query("--without", rid(fourth), "--where", "Team == 'Blue'", "--select", "Address,Email") == [
		{"Address": {"Zip": 8001}, "Email": "last"}]
	assert main(["get", "--wwwa", "--without", rid(first)]) != 0


def test_decisions(pit_test_root):
	first, second = row(1, Value=1), row(2, Value=2)
	path = setup_pit(pit_test_root, first, second, enabled=True)
	target = rid(second)
	with Pit.open(InqPath.from_directory(path.parent), read_only=False) as pit:
		with pytest.raises(ValueError):
			pit.revoke("V", target, "  ")
		assert pit.revoke("V", target, "Track limits")["Status"] == "Revoked"
		assert pit.revoke("V", target, "Again")["Outcome"] == "Unchanged"
		assert pit.get_without("V", [target])["Value"] == 1
		d = rev.audit(pit.historic_items["V"].history)["Decisions"][0]
		with pytest.raises(ValueError):
			pit.reinstate("V", d["DecisionId"], "wrong")
		assert pit.reinstate("V", target, "Appeal")["Status"] == "Active"
	with Pit.open(InqPath.from_directory(path.parent), read_only=True, unflagged=True) as pit:
		audit = rev.audit(pit.historic_items["V"].history)
		assert [d["Reason"] for d in audit["Decisions"]] == ["Appeal", "Track limits"]
		timeline = [first, second, *reversed(audit["Decisions"])]
		assert [pit.get_at("V", parse_iso_timestamp(r["Modified"]))["Value"] for r in timeline] == [1, 2, 1, 2]
		assert [r["RevisionId"] for r in audit["Revisions"]] == [target, rid(first)]


def test_reverse_delivery_and_deletion():
	first, deletion, recreation = row(1, Old=42), row(2, Deleted=True), row(3, New=7)
	def decision(n, action, tick=4):
		return PitItem(row(tick, **{rev.MARKER: dict(Format=rev.FORMAT, Action=action, DecisionId="d1-"+str(n)*32,
			RevisionId=rid(deletion), Actor="host-test-1", Reason="review")}))
	decisions = [decision(1, "Revoke"), decision(2, "Reinstate")]
	for order in (decisions, decisions[::-1]):
		history = PitItems("V", order, 0)
		assert history.project_state() is None
		for fragment in (recreation, deletion, first, deletion):
			history = history.push(PitItem(fragment))
		assert history.project_state()["Old"] == 42 and len(history) == 5
		history = history.push(decision(3, "Reinstate", 5))
		assert "Old" not in history.project_state()
		assert history.project_state(parse_iso_timestamp(deletion["Modified"]), with_deleted=True).deleted


def test_retention_boundary(pit_test_root):
	from umgodi.exceptions import PitCorruptError
	rows = [row(i, Value=i) for i in range(1, 16)]
	path = setup_pit(pit_test_root, *rows, enabled=True)
	where = InqPath.from_directory(path.parent)
	before = path.read_bytes()
	with pytest.raises(PitCorruptError):
		Pit.open(where, default_max_count=2, read_only=True)
	with Pit.open(where, read_only=True, unflagged=True) as pit:
		assert len(pit.historic_items["V"]) == 15
		with pytest.raises(ValueError):
			pit.get_without("V", [rid(row(0, Value=0))])
	assert path.read_bytes() == before

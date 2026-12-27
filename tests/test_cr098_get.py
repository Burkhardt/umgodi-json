"""Agent-facing jpit contract, including the umgodi console entry point."""
from .pit_fixtures import install_history
import json
from pathlib import Path
import shutil
import subprocess
import sys
from importlib.metadata import distribution

import pytest

from umgodi.canonical import parse_iso_timestamp
from umgodi.changes import ChangeFile
from umgodi.item import PitItem
from umgodi.cli import main
from umgodi.exceptions import JsonPitError
from umgodi.query import predicate

T1 = "2026-12-01T10:00:00Z"
T2 = "2026-12-02T10:00:00Z"


@pytest.fixture
def person(cloud_tenant):
	_, tenant = cloud_tenant
	directory = tenant / "Person"
	directory.mkdir()
	install_history(directory, [
		[{"Id": "Max", "Modified": T1, "Deleted": False, "Address": {"Zip": "8001"}, "Email": "first"},
		 {"Id": "Max", "Modified": "2026-12-02T10:00:00.0000001Z", "Deleted": False, "Email": "last"}],
		[{"Id": "Absent", "Modified": T1, "Deleted": False}],
		[{"Id": "Gone", "Modified": T1, "Deleted": False}, {"Id": "Gone", "Modified": T2, "Deleted": True}],
	])
	ChangeFile.create(directory, PitItem({"Id": "Max", "Pending": "arrived"}, modified=parse_iso_timestamp(T2)), "CR098-test-1")
	return tenant


@pytest.mark.parametrize("name", ["jpit", "umgodi"])
def test_console_entry_point_reads_and_projects(name, person, capsys, monkeypatch):
	entry = next(ep for ep in distribution("umgodi-json").entry_points if ep.name == name)
	monkeypatch.setattr("sys.argv", [name, "get", "Person", "-r", str(person),
		"--where", "Address.Zip == '8001'", "--select", "Id, Email, Address.Zip", "--at", T1])
	assert entry.load()() == 0
	assert json.loads(capsys.readouterr().out) == [{"Id": "Max", "Email": "first", "Address": {"Zip": "8001"}}]


def test_get_pipeline_and_zero_flag(person, capsys):
	before = {p: p.read_bytes() for p in person.rglob("*") if p.is_file()}

	def read(*args):
		assert main(["get", *args, "-r", str(person)]) == 0
		return json.loads(capsys.readouterr().out)

	assert read("Person", "Max", "--at", T2, "--select", "Email") == "first"
	assert read("Person", "Max", "--select", "Address.Zip") == "8001"
	assert read("Person", "Max", "--select", ".Address.Zip") == "8001"
	assert read("Person", "--where", "Pending == 'arrived'", "--select", "Id") == ["Max"]
	assert read("Person", "Absent", "--select", "Address.Zip") is None
	assert read("Person", "--where", "Email == 'first'", "--select", "Id", "--at", T1) == ["Max"]
	assert read("Person", "--where", "Email == 'first'") == []
	assert read("Person", "--select", "Id") == ["Absent", "Max"]
	assert read("Person", "Gone", "--with-deleted")["Deleted"]
	assert read("--wwwa", "--where", "Id == 'Max'", "--select", "Email") == {
		"Person": ["last"], "Object": [], "Place": [], "Activity": []}
	for args in [("Person", "Missing"), ("Person", "Gone"), ("Person", "Max", "--where", "Id == 'Max'")]:
		assert main(["get", *args, "-r", str(person)]) == 1
		streams = capsys.readouterr()
		assert streams.err and not streams.out
	assert before == {p: p.read_bytes() for p in person.rglob("*") if p.is_file()}


@pytest.mark.parametrize(("expression", "expected"), [
	("Name contains 'ax' && Name startswith \"M\"", True),
	("Age >= 42 and (Age < 43 || !Active == true)", True),
	("Age > 42 or not (Age <= 42)", False),
	("Missing.Zip == null && Active != 1", True),
	("Missing.Zip < 1 || Age == '42'", False),
	("Age == 42.0", True),
	("Name == 'O\\'Brien'", False),
])
def test_where_grammar(expression, expected):
	assert predicate(expression)({"Name": "Max", "Age": 42, "Active": True}) is expected


@pytest.mark.parametrize("expression", ["", "Age + 1", "Age > 0 trailing", "(Age > 0", "Id == call()", "Age === 42"])
def test_where_fails_closed(expression):
	with pytest.raises(JsonPitError):
		predicate(expression)

@pytest.mark.parametrize("args", [["grep", "Max", "Person"], ["history", "Person", "Max"], ["get", "Person", "Max"]])
def test_retired_jq_option_is_rejected(args):
	result = subprocess.run([sys.executable, "-m", "umgodi.cli", *args, "--jq", "."], capture_output=True, text=True)
	assert result.returncode != 0
	assert "--jq" in result.stderr and not result.stdout


def test_pits_and_python_commands_agree_on_shared_pit(person, cloud_tenant):
	"""Compare real console programs when tested inside a built RAIkeep checkout."""
	root = Path(__file__).resolve().parents[2]
	dll = root / "PitSeeder/pits/bin/Release/net11.0/pits.dll"
	if not dll.is_file() or not shutil.which("dotnet"):
		pytest.skip("Build the sibling pits Release project for cross-engine parity")
	launchers = [[sys.executable, "-m", "umgodi.cli"], ["dotnet", str(dll)]]
	cases = [
		(["Person", "Max"], 0),
		(["Person", "Max", "--at", T2, "--select", "Email"], 0),
		(["Person", "Max", "--at", "2026-12-02T10:00:00.0000001Z", "--select", "Email"], 0),
		(["Person"], 0),
		(["Person", "Max", "--at", T1, "--select", ".Address.Zip"], 0),
		(["Person", "--where", "Email contains 'irs' || Address.Zip == null",
		  "--at", T1, "--select", "Id,Email,Address.Zip"], 0),
		(["Person", "--where", "Id == 'Nobody'"], 0),
		(["Person", "--where", "Pending == 'arrived'", "--select", "Id"], 0),
		(["Person", "Gone", "--with-deleted", "--select", "Deleted"], 0),
		(["--wwwa", "--where", "Email startswith 'l'", "--select", "Id"], 0),
		(["Person", "Max", "--where", "Id == 'Max'"], 1),
		(["Person", "Gone"], 1),
	]
	for args, expected_code in cases:
		results = [subprocess.run([*cli, "get", *args, "-r", str(person)], capture_output=True, text=True)
			for cli in launchers]
		assert [r.returncode for r in results] == [expected_code, expected_code], results
		if expected_code:
			assert all(r.stderr and not r.stdout for r in results)
		else:
			assert json.loads(results[0].stdout) == json.loads(results[1].stdout)

	# Resolve the same fixture by its configured provider and tenant name.
	provider, tenant = cloud_tenant
	for cli in launchers:
		result = subprocess.run([*cli, "get", "Person", "Max", "-c", provider, "-r", tenant.name,
			"-n", "--select", "Pending"], capture_output=True, text=True)
		assert result.returncode == 0, result.stderr
		assert json.loads(result.stdout) == "arrived"

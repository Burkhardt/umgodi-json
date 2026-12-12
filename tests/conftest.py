from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import pytest
from umgodi.config import OsConfig


@pytest.fixture(autouse=True)
def mac_test_timing(monkeypatch):
	# Also inherited by the pits and jpit subprocesses in parity tests.
	if sys.platform == "darwin":
		monkeypatch.setenv("RAIKEEP_TEST_ENGENHO_TIMING", "1")


def _amafu_cloud_root(provider):
	try:
		result = subprocess.run(
			["amafu", "list", "cloud", provider], capture_output=True, text=True, check=False,
		)
	except FileNotFoundError:
		pytest.skip("Cloud tests require Amafu on PATH to locate the configured cloud drive")
	if result.returncode:
		pytest.skip(f"Cannot resolve {provider} through amafu: {result.stderr.strip() or result.stdout.strip()}")
	lines = result.stdout.splitlines()
	if len(lines) != 1 or not Path(lines[0]).is_absolute():
		pytest.fail(f"amafu did not return one absolute {provider} root")
	root = Path(lines[0]).resolve()
	configured = OsConfig.load().get_cloud_root(provider)
	if configured is None:
		pytest.skip(f"Cloud.{provider} is not configured")
	configured_root = Path(str(configured))
	if configured_root.resolve() != root:
		pytest.fail(f"amafu {provider} root differs from the real configuration")
	if not root.is_dir():
		pytest.skip(f"Cloud tests require the configured {provider} cloud drive to be installed and available")
	return configured_root


@pytest.fixture
def configured_test_cloud():
	path = Path.home() / ".config" / "RAIkeep.json5"
	if not path.is_file():
		pytest.skip("Cloud tests require ~/.config/RAIkeep.json5 with an available TestDataCloud")
	active = OsConfig.find_config_file()
	if active is None or Path(active).resolve() != path.resolve():
		pytest.skip("Cloud tests require the user's active ~/.config/RAIkeep.json5 and an available TestDataCloud")
	provider = OsConfig.load().test_data_cloud
	if provider is None:
		pytest.skip("TestDataCloud is unset in the active RAIkeep configuration")
	return provider, _amafu_cloud_root(provider)


@pytest.fixture
def cloud_tenant(configured_test_cloud):
	provider, root = configured_test_cloud
	with TemporaryDirectory(dir=root, prefix="RAIkeepTest-") as directory:
		yield provider, Path(directory)


@pytest.fixture
def pit_test_root(configured_test_cloud):
	_, root = configured_test_cloud
	root = root.resolve()
	parent = root / "RAIkeepTests" / "umgodi-json"
	if not parent.resolve().is_relative_to(root):
		pytest.fail("Umgodi test directory resolves outside TestDataCloud")
	parent.mkdir(parents=True, exist_ok=True)
	with TemporaryDirectory(dir=parent, prefix="run-") as directory:
		yield Path(directory)


@pytest.fixture
def csharp_person_pit(pit_test_root):
	source = Path(__file__).parent / "fixtures" / "Person.pit"
	destination = pit_test_root / "Person.pit"
	shutil.copyfile(source, destination)
	return destination

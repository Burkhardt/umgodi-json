"""Read the same TestDataCloud file via the local Engenho daemon on restricted Macs."""
from http.client import HTTPConnection, HTTPException
import json
from urllib.parse import quote

from inqaba import InqEntry


def timing_config(response, provider, root, config_file):
	clouds = response.get("clouds")
	if (response.get("raikeepConfigPath") != str(config_file) or not isinstance(clouds, list)
		or len(clouds) != 1 or not isinstance(clouds[0], dict)):
		raise PermissionError("Engenho did not return the active configuration and one cloud")
	row = clouds[0]
	path = row.get("cloudRoot")
	if (row.get("cloud") != provider or row.get("present") is not True
		or not isinstance(row.get("roles"), list) or "TestDataCloud" not in row["roles"]
		or not isinstance(path, str) or not InqEntry(path).is_absolute()
		or InqEntry(path).resolve() != root.resolve()
		or row.get("timingPath") != path.rstrip("/") + "/JsonPit/timing.json5"):
		raise PermissionError("Engenho did not return the configured TestDataCloud timing file")
	# Missing or null fields must fail the normal numeric validation, never select defaults.
	return {key: row.get(key[0].lower() + key[1:]) for key in (
		"TicketDurationSeconds", "SyncPitDurationSeconds", "SyncFlagDurationSeconds", "BufferSeconds")}


def read_timing(provider, root, config_file):
	conn = HTTPConnection("127.0.0.1", 4042, timeout=3)
	try:
		conn.request("GET", "/timing?cloud=" + quote(provider, safe=""))
		reply = conn.getresponse()
		body = reply.read(65537)
		if reply.status != 200 or len(body) > 65536:
			raise PermissionError("Invalid Engenho timing response")
		return timing_config(json.loads(body), provider, root, config_file)
	except (HTTPException, OSError, ValueError) as exc:
		raise PermissionError(f"Engenho timing unavailable: {exc}") from exc
	finally:
		conn.close()

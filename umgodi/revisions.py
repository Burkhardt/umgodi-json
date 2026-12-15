"""CR101 portable, versioned identities for immutable JSON fragments."""
import hashlib
import math
import re
import struct

from .canonical import datetime_to_utc_ticks


def encode(value):
	"""ASCII type tags, ordinal keys, UTF-8 hex strings and big-endian binary64."""
	if value is None:
		return "n"
	if isinstance(value, bool):
		return "t" if value else "f"
	if isinstance(value, str):
		return "s" + value.encode().hex() + ";"
	if isinstance(value, int):
		return f"i{value};"
	if isinstance(value, float) and math.isfinite(value):
		return "d" + struct.pack(">d", value).hex() + ";"
	if isinstance(value, list):
		return "[" + "".join(map(encode, value)) + "]"
	if isinstance(value, dict):
		return "{" + "".join(encode(k) + encode(value[k]) for k in sorted(value, key=lambda s: s.encode("utf-16-be"))) + "}"
	raise ValueError("Unsupported revision value")


def revision_bytes(item):
	if item._missing_revision_time:
		raise ValueError("Revision identity unavailable without original Modified.")
	data = item.to_dict()
	data["Modified"] = datetime_to_utc_ticks(item.modified)
	return encode(data).encode("ascii")


def revision_id(item):
	return "r1-" + hashlib.sha256(revision_bytes(item)).hexdigest()


FORMAT = "JsonPit/4.8"
MARKER = "$JsonPitDecision"


def is_decision(row):
	body = row.get(MARKER)
	return isinstance(body, dict) and body.get("Format") == FORMAT


def revoked(rows):
	winners = {}
	for row in rows:
		if not is_decision(row):
			continue
		body = row[MARKER]
		if (len(row) != 4 or set(body) != {"Format", "RevisionId", "Action", "DecisionId", "Actor", "Reason"}
				or not all(isinstance(v, str) for v in body.values()) or row._missing_revision_time):
			raise ValueError("Invalid revision decision.")
		target = body["RevisionId"]
		if (row.deleted or body["Action"] not in ("Revoke", "Reinstate")
				or not re.fullmatch("r1-[0-9a-f]{64}", target)
				or not re.fullmatch("d1-[0-9a-f]{32}", body["DecisionId"])
				or not body["Reason"].strip() or not body["Actor"].strip()):
			raise ValueError("Invalid revision decision.")
		order = (datetime_to_utc_ticks(row.modified), body["Action"] == "Revoke", body["DecisionId"])
		winners[target] = max(order, winners.get(target, order))
	return {key for key, value in winners.items() if value[1]}


def effective(rows, at=None, omit=()):
	if at is not None:
		cutoff = datetime_to_utc_ticks(at)
		rows = [r for r in rows if datetime_to_utc_ticks(r.modified) <= cutoff]
	removed = revoked(rows).union(omit)
	return [r for r in rows if not is_decision(r) and (not removed or revision_id(r) not in removed)]


def audit(rows):
	removed = revoked(rows)
	result = {"Revisions": [], "Decisions": []}
	for row in rows:
		raw = row.to_dict()
		if is_decision(row):
			result["Decisions"].append(dict(raw[MARKER], Id=row.id, Modified=raw["Modified"]))
		else:
			key = revision_id(row)
			result["Revisions"].append({"RevisionId": key, "Status": "Revoked" if key in removed else "Active", "Fragment": raw})
	return result

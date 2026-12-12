"""
Collision-safe change files and receipt lifecycle protocol.
Adheres strictly to CR003 / CR021:
- Filename: {Modified.UtcTicks}_{ExactProcessIdentity}_{Sha256}.json
- Receipt: {Stem}.receipt (10-minute cleanup grace)
"""

from __future__ import annotations

import datetime
import json
import os
from inqaba import InqEntry
from typing import Any

from .canonical import (
	canonical_json,
	canonical_with_hash,
	datetime_to_utc_ticks,
	format_iso_timestamp,
	parse_iso_timestamp,
	sha256_hex,
	utcnow,
)
from .fs import safe_delete_file, safe_read_text, safe_write_in_place
from .item import PitItem


class ChangeFile:
	"""
	Collision-safe change-file identity and validated payload access.
	Single writes retain [[fragment]]. Multi-fragment saves use flat arrays.
	"""

	@staticmethod
	def canonical_payload_for(fragment: PitItem) -> tuple[str, str]:
		"""Produces the canonical JSON payload [[fragment]] and its lowercase SHA-256."""
		payload = [[fragment.to_dict()]]
		return canonical_with_hash(payload)

	MAX_FRAGMENTS = 256
	MAX_BYTES = 256 * 1024

	@classmethod
	def encode_batches(cls, dirty: list[PitItem]):
		"""Split at fragment boundaries, including commas and brackets in the byte bound."""
		if len(dirty) == 1:
			yield dirty[0].modified, cls.canonical_payload_for(dirty[0])[0]
			return
		rows = []
		size = 2
		modified = None
		for item in sorted(dirty, key=lambda f: (f.id, -datetime_to_utc_ticks(f.modified))):
			row = canonical_json(item.to_dict())
			length = len(row.encode("utf-8"))
			if rows and (len(rows) == cls.MAX_FRAGMENTS or size + 1 + length > cls.MAX_BYTES):
				yield modified, "[" + ",".join(rows) + "]"
				rows.clear()
				size = 2
			if not rows or datetime_to_utc_ticks(item.modified) > datetime_to_utc_ticks(modified):
				modified = item.modified
			size += length + int(bool(rows))
			rows.append(row)
		if rows:
			yield modified, "[" + ",".join(rows) + "]"

	@classmethod
	def publish_batches(cls, directory: InqEntry, identity: str, dirty: list[PitItem]):
		"""Create exclusively, then check exact bytes and replayability before acknowledgement."""
		directory.mkdir(parents=True, exist_ok=True)
		for modified, text in cls.encode_batches(dirty):
			sha = sha256_hex(text)
			stem = cls.compose_name(modified, identity, sha[:4] if len(dirty) == 1 else sha)
			path = directory / f"{stem}.json"
			payload = text.encode("utf-8")
			try:
				with path.open("xb") as stream:
					stream.write(payload)
					stream.flush()
					os.fsync(stream.fileno())
			except FileExistsError:
				pass  # Only identical, valid contents count as an idempotent retry.
			if path.read_bytes() != payload or cls.read_validated(path) is None:
				raise OSError(f"ChangeFile verification failed for {path}")

	@staticmethod
	def compose_name(
		modified: datetime.datetime,
		exact_process_identity: str,
		sha256: str | None = None,
	) -> str:
		"""
		Composes the change-file stem.
		CR041 clean format: {UtcTicks}_{ExactProcessIdentity}.
		CR003 legacy format: {UtcTicks}_{ExactProcessIdentity}_{Sha256}.
		"""
		ticks = datetime_to_utc_ticks(modified)
		if sha256:
			return f"{ticks}_{exact_process_identity}_{sha256}"
		return f"{ticks}_{exact_process_identity}"

	@classmethod
	def compose_name_for(
		cls,
		fragment: PitItem,
		exact_process_identity: str,
		include_sha: bool = True,
	) -> str:
		"""Composes the change-file stem directly from a PitItem fragment with 4-char checksum."""
		if include_sha:
			_, sha = cls.canonical_payload_for(fragment)
			return cls.compose_name(fragment.modified, exact_process_identity, sha[:4])
		return cls.compose_name(fragment.modified, exact_process_identity)

	@staticmethod
	def try_parse_name(name_without_extension: str) -> tuple[int, str, str | None] | None:
		"""
		Parses a change-file name without extension.
		Supports 4-character checksum format ({ticks}_{identity}_{sha4}),
		CR041 clean format ({ticks}_{identity}), and
		CR003 legacy format ({ticks}_{identity}_{sha256}).
		Returns (utc_ticks, exact_process_identity, sha_or_none) or None if invalid.
		"""
		if not name_without_extension:
			return None

		first_sep = name_without_extension.find("_")
		if first_sep <= 0 or first_sep == len(name_without_extension) - 1:
			return None

		ticks_str = name_without_extension[:first_sep]
		try:
			ticks = int(ticks_str)
		except ValueError:
			return None

		remainder = name_without_extension[first_sep + 1 :]
		last_sep = remainder.rfind("_")

		# Check if remainder has a trailing 4-char or 64-char hex checksum
		if last_sep > 0:
			sha_candidate = remainder[last_sep + 1 :]
			if (len(sha_candidate) == 4 or len(sha_candidate) == 64) and all(
				c in "0123456789abcdef" for c in sha_candidate.lower()
			):
				identity = remainder[:last_sep]
				if identity:
					return ticks, identity, sha_candidate.lower()

		# CR041 clean format: {ticks}_{identity}
		if remainder:
			return ticks, remainder, None

		return None

	@classmethod
	def identity_of(cls, name_without_extension: str) -> str | None:
		"""Extracts the process identity segment from a change file name."""
		parsed = cls.try_parse_name(name_without_extension)
		if parsed:
			return parsed[1]
		return None

	@classmethod
	def read_validated(cls, file_path: InqEntry) -> list[dict[str, Any] | list[dict[str, Any]]] | None:
		"""
		Reads and validates a change file.
		For files with embedded checksum (4-char or 64-char), verifies content matches prefix.
		For clean unhashed CR041 files, verifies valid JSON structure.
		Returns parsed JSON payload or None if invalid or corrupt.
		"""
		content = safe_read_text(file_path)
		if content is None or not content.strip():
			return None

		parsed_meta = cls.try_parse_name(file_path.stem)
		if not parsed_meta:
			return None
		_, _, expected_sha = parsed_meta
		if expected_sha is not None and not sha256_hex(content).startswith(expected_sha):
			return None

		try:
			data = json.loads(content)
			if not isinstance(data, list) or not data:
				return None
			for group in data:
				if not group:
					return None
				for row in group if isinstance(group, list) else [group]:
					if not isinstance(row, dict) or not isinstance(row.get("Id"), str) or not row["Id"].strip():
						return None
					if "Deleted" in row and not isinstance(row["Deleted"], bool):
						return None
					if "Modified" in row:
						parse_iso_timestamp(row["Modified"])
			return data
		except Exception:
			return None

	@classmethod
	def create(
		cls,
		pit_dir: InqEntry,
		fragment: PitItem,
		exact_process_identity: str,
	) -> InqEntry:
		"""
		Writes a fragment as an ordinary collision-safe clean change file with 4-char checksum.
		Filename: {Modified.UtcTicks}_{ExactProcessIdentity}_{Sha4}.json.
		Exact byte contract: canonical UTF-8 JSON without trailing newline.
		"""
		payload, sha = cls.canonical_payload_for(fragment)
		stem = cls.compose_name(fragment.modified, exact_process_identity, sha[:4])
		target_path = pit_dir / f"{stem}.json"

		if not target_path.is_file():
			safe_write_in_place(target_path, payload)

		if not target_path.is_file():
			safe_write_in_place(target_path, payload)

		return target_path


class ReceiptFile:
	"""
	Immutable cleanup-eligibility receipt for one JsonPit change file (CR021).
	Stored beside the change file with the same stem and the .receipt extension.
	Content is the single round-trip ISO-8601 UTC timestamp of canonical accounting.
	"""

	CLEANUP_GRACE: datetime.timedelta = datetime.timedelta(minutes=10)

	def __init__(self, change_file_path: InqEntry) -> None:
		self.change_file_path = change_file_path
		self.path = change_file_path.with_suffix(".receipt")

		if self.path.is_file():
			content = safe_read_text(self.path) or ""
			line = content.splitlines()[0] if content.splitlines() else ""
			try:
				self.time = parse_iso_timestamp(line)
			except Exception:
				self.time = utcnow()
		else:
			self.time = utcnow()
			safe_write_in_place(self.path, format_iso_timestamp(self.time))

	@property
	def is_eligible_for_cleanup(self) -> bool:
		"""True when the 10-minute grace period has passed since canonical accounting."""
		return (utcnow() - self.time) >= self.CLEANUP_GRACE

	def remove(self) -> bool:
		"""Removes this receipt file from disk."""
		return safe_delete_file(self.path)

	@classmethod
	def path_for(cls, change_file_path: InqEntry) -> InqEntry:
		"""Returns the path of the sibling receipt file."""
		return change_file_path.with_suffix(".receipt")

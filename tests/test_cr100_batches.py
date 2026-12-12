"""CR100 byte limits, interruption, invalid input and exact ownership."""
import hashlib
import json

import pytest
from inqaba import InqPath
from umgodi.changes import ChangeFile
from umgodi.item import PitItem
from umgodi.store import Pit, PitSaveOutcome


def test_bounded_batches_count_bytes_and_oversized_singleton():
	items = [PitItem({"Id": f"seed-{i:04}", "Value": "x"*320}) for i in range(1200)]
	batches = list(ChangeFile.encode_batches(items))
	assert [len(json.loads(text)) for _, text in batches] == [256, 256, 256, 256, 176]
	assert all(len(text.encode()) <= 256 * 1024 for _, text in batches)
	unicode_rows = [PitItem({"Id": f"A{i}", "Name": "界"*n}) for i, n in enumerate([50000, 50000, 90000, 1])]
	pieces = [text for _, text in ChangeFile.encode_batches(unicode_rows)]
	assert [len(json.loads(text)) for text in pieces] == [1]*4
	assert [len(text.encode()) > 256*1024 for text in pieces] == [False, False, True, False]
	assert list(ChangeFile.encode_batches(items[:1]))[0][1] == ChangeFile.canonical_payload_for(items[0])[0]


@pytest.mark.parametrize("invalid", [{}, [False], {"Id": "B", "Modified": "broken"}])
def test_invalid_suffix_rejects_entire_batch(pit_test_root, invalid):
	payload = json.dumps([{"Id": "A"}, invalid])
	change = pit_test_root / f"639326265124557769_Peer-app-42_{hashlib.sha256(payload.encode()).hexdigest()}.json"
	change.write_text(payload)
	with Pit.open(InqPath.from_directory(pit_test_root), read_only=True) as pit:
		assert not pit.historic_items
	assert not list(pit_test_root.glob("*.receipt"))


def test_partial_publication_fails_closed_then_retries(pit_test_root):
	directory = pit_test_root / "Recovery"
	directory.mkdir()
	pit = Pit.open(InqPath.from_directory(directory))
	try:
		pit.master_flag.update(originator="Remote-app-123")
		for i in range(257):
			pit.add({"Id": f"row-{i}"})
		fragments = [h.history[0] for h in pit.historic_items.values()]
		modified, text = list(ChangeFile.encode_batches(fragments))[-1]
		stem = ChangeFile.compose_name(modified, pit.exact_process_identity, hashlib.sha256(text.encode()).hexdigest())
		partial = directory / f"{stem}.json"
		partial.write_text(text[:-1])
		with pytest.raises(OSError, match="verification failed"):
			pit.save()
		assert pit.invalid() and not pit.canonical_file.exists()
		assert partial.read_text() == text[:-1]
		assert ChangeFile.read_validated(partial) is None
		complete, = [file for file in directory.glob("*.json") if file != partial]
		assert len(ChangeFile.read_validated(complete)) == 256
		partial.write_text(text)
		assert pit.save().fragment_count == 257
		assert len(list(directory.glob("*.json"))) == 2
		assert not list(directory.glob("*.receipt"))
	finally:
		pit.close(save_dirty=False)


def test_lost_ticket_after_publication_keeps_batch_without_receipt(pit_test_root, monkeypatch):
	directory = pit_test_root / "Takeover"
	directory.mkdir()
	with Pit.open(InqPath.from_directory(directory)) as pit:
		for key in ("A", "B"):
			pit.add({"Id": key})
		publish = pit._publish_dirty

		def takeover(dirty):
			count = publish(dirty)
			pit.master_flag.update(originator="Remote-app-123")
			return count

		monkeypatch.setattr(pit, "_publish_dirty", takeover)
		saved = pit.save()
		assert saved.outcome == PitSaveOutcome.PUBLISHED_AS_CHANGES and saved.fragment_count == 2
		assert not pit.canonical_file.exists()
	change, = directory.glob("*.json")
	assert len(json.loads(change.read_text())) == 2
	assert not list(directory.glob("*.receipt"))

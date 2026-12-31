"""
umgodi — Cloud-first, eventually-consistent replicated storage engine in pure Python.
100% C# JsonPit parity · Shared Inqaba filesystem boundaries.
"""

from .canonical import (
	utcnow,
)
from .exceptions import (
	JsonPitError,
	ObjectDisposedError,
	PitConcurrencyError,
	PitCorruptError,
	PitDisposedError,
	PitInstanceConflictError,
	PitNotFoundError,
	ProtectedAttributeError,
	StrictPatchValidationError,
	TombstoneError,
)
from .audit import (
	LogLevel,
	PitAudit,
	PitAuditEvent,
	PitAuditReadResult,
)
from .config import DEFAULT_CONFIG_FILE_LOCATION, InqConfig, missing_configuration_diagnostic
from .history import PitItems
from .icons import Icons
from .item import NullPropertyError, PitItem
from .store import (
	MutationTrackingMode,
	Pit,
	PitMaintenanceOptions,
	PitMaintenanceResult,
	PitSaveOutcome,
	PitSaveResult,
	PitStore,
	TimeValue,
	parse_and_validate_seed_payload,
)

__version__ = "5.2.2"

__all__ = [
	"NullPropertyError",
	"Pit",
	"PitSaveOutcome",
	"PitSaveResult",
	"PitStore",
	"MutationTrackingMode",
	"TimeValue",
	"PitMaintenanceOptions",
	"PitMaintenanceResult",
	"parse_and_validate_seed_payload",
	"PitItem",
	"PitItems",
	"LogLevel",
	"PitAuditEvent",
	"PitAuditReadResult",
	"PitAudit",
	"InqConfig",
	"OsConfig",
	"DEFAULT_CONFIG_FILE_LOCATION",
	"missing_configuration_diagnostic",
	"Icons",
	"JsonPitError",
	"ObjectDisposedError",
	"PitDisposedError",
	"PitNotFoundError",
	"PitCorruptError",
	"PitConcurrencyError",
	"PitInstanceConflictError",
	"ProtectedAttributeError",
	"StrictPatchValidationError",
	"TombstoneError",
	"utcnow",
]

# Compatibility for early Umgodi consumers.
OsConfig = InqConfig

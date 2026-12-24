"""Read FIT activity files with Garmin's official SDK, or with Baseline's own reader in the
Mac app, which isn't allowed to carry the SDK (fit_format.py, decision 065).

parse_fit() turns file bytes into plain ParsedSession records and never touches
the database, so the import view can preview a file and later save it inside a
single transaction. Any decoding error rejects the whole file: a partly read
file is not a trustworthy record of a workout.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

try:
    from garmin_fit_sdk import Decoder, Stream
except ImportError:
    from .fit_format import Decoder, Stream

PARSER_VERSION = "fit-2"  # fit-2: per-second records (power, heart rate, cadence)
MAX_SAMPLES = 86_400
MAX_FIT_BYTES = 10 * 1024 * 1024  # long 1 Hz rides are a few MB

SPORTS = {"cycling": "cycling", "running": "running", "swimming": "swimming", "transition": "transition"}
INDOOR_SUB_SPORTS = {"indoor_cycling", "virtual_activity", "spin", "treadmill", "indoor_running"}
OUTDOOR_SUB_SPORTS = {"road", "mountain", "gravel_cycling", "cyclocross", "downhill", "commuting", "trail", "street", "track"}


class FitImportError(Exception):
    """A problem the athlete can act on; the message is shown to them as-is."""


@dataclass
class ParsedSession:
    index: int
    sport: str
    sub_sport: str | None
    started_at: datetime
    elapsed_seconds: float | None
    timer_seconds: float | None
    distance_m: float | None
    elevation_gain_m: float | None
    environment: str
    is_virtual: bool
    pool_length_m: float | None = None
    pool_length_unit: str = ""
    active_swim_seconds: float | None = None
    pace_distance_m: float | None = None
    quality_flags: list[str] = field(default_factory=list)
    # Per-second records within this session: offsets from start, and channels
    # (None when the file has no such sensor; None entries where a sample is missing).
    offsets: list[float] = field(default_factory=list)
    power: list | None = None
    heart_rate: list | None = None
    cadence: list | None = None


@dataclass
class ParsedFile:
    sessions: list[ParsedSession]
    device: str
    file_created_at: datetime | None
    skipped: list[str]


def _decoder(data: bytes) -> Decoder:
    return Decoder(Stream.from_byte_array(bytearray(data)))


def parse_fit(data: bytes) -> ParsedFile:
    if len(data) > MAX_FIT_BYTES:
        raise FitImportError("This file is larger than 10 MB, which is more than an activity file should be.")
    if not _decoder(data).is_fit():
        raise FitImportError("This isn't a FIT file. Export the original activity file (.fit) and try again.")
    if not _decoder(data).check_integrity():
        raise FitImportError("This FIT file is damaged: its checksum doesn't match. Export it again and retry.")

    messages, errors = _decoder(data).read(
        convert_datetimes_to_dates=True, convert_types_to_strings=True, apply_scale_and_offset=True
    )
    if errors:
        raise FitImportError("Part of this FIT file couldn't be read, so nothing was imported. Try exporting it again.")

    file_id = (messages.get("file_id_mesgs") or [{}])[0]
    if file_id.get("type") not in (None, "activity"):
        raise FitImportError(f"This FIT file contains {file_id.get('type')} data, not a recorded activity.")

    raw_sessions = messages.get("session_mesgs") or []
    if not raw_sessions:
        raise FitImportError("This FIT file has no activity sessions in it.")

    lengths = messages.get("length_mesgs") or []
    records = [r for r in messages.get("record_mesgs") or [] if isinstance(r.get("timestamp"), datetime)]
    sessions: list[ParsedSession] = []
    skipped: list[str] = []
    for index, raw in enumerate(raw_sessions):
        sport = SPORTS.get(raw.get("sport"))
        if sport is None:
            skipped.append(f"Session {index + 1} records {raw.get('sport') or 'an unknown sport'}, which Baseline doesn't support yet.")
            continue
        started_at = raw.get("start_time")
        if not isinstance(started_at, datetime):
            skipped.append(f"Session {index + 1} has no start time.")
            continue
        session = _session(index, sport, raw, started_at, lengths)
        _attach_records(session, records)
        sessions.append(session)

    if not sessions:
        raise FitImportError(" ".join(skipped) or "This FIT file has no supported sessions.")

    manufacturer = file_id.get("manufacturer")
    product = file_id.get("garmin_product") or file_id.get("product_name") or file_id.get("product")
    device = " ".join(str(part) for part in (manufacturer, product) if part not in (None, "")).replace("_", " ")
    created = file_id.get("time_created")
    return ParsedFile(sessions=sessions, device=device[:120], file_created_at=created if isinstance(created, datetime) else None, skipped=skipped)


def _number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


def _environment(sport: str, sub_sport: str | None, raw: dict) -> str:
    if sport == "swimming":
        if sub_sport == "open_water":
            return "open_water"
        if sub_sport == "lap_swimming" or raw.get("pool_length"):
            return "pool"
        return ""
    if sub_sport in INDOOR_SUB_SPORTS:
        return "indoor"
    if sub_sport in OUTDOOR_SUB_SPORTS:
        return "outdoor"
    return ""  # "generic" says nothing about where the activity happened


def _session(index: int, sport: str, raw: dict, started_at: datetime, lengths: list[dict]) -> ParsedSession:
    sub_sport = raw.get("sub_sport")
    session = ParsedSession(
        index=index,
        sport=sport,
        sub_sport=sub_sport,
        started_at=started_at,
        elapsed_seconds=_number(raw.get("total_elapsed_time")),
        timer_seconds=_number(raw.get("total_timer_time")),
        distance_m=_number(raw.get("total_distance")),
        elevation_gain_m=_number(raw.get("total_ascent")),
        environment=_environment(sport, sub_sport, raw),
        is_virtual=sub_sport == "virtual_activity",
    )
    if session.timer_seconds is None and session.elapsed_seconds is not None:
        session.quality_flags.append("elapsed_time_only")
    if sport == "swimming":
        _summarise_swim(session, raw, lengths)
    return session


def _attach_records(session: ParsedSession, records: list[dict]) -> None:
    """Samples recorded during this session, as offsets from its start. In a
    multisport file each leg gets only its own records."""
    if session.sport == "transition":
        return
    end = session.started_at + timedelta(seconds=(session.elapsed_seconds or 0) + 1)
    own = [r for r in records if session.started_at <= r["timestamp"] < end]
    if len(own) > MAX_SAMPLES:
        session.quality_flags.append("samples_truncated")
        own = own[:MAX_SAMPLES]
    if not own:
        return
    session.offsets = [(r["timestamp"] - session.started_at).total_seconds() for r in own]
    for channel in ("power", "heart_rate", "cadence"):
        values = [_number(r.get(channel)) for r in own]
        setattr(session, channel, values if any(v is not None for v in values) else None)


def _summarise_swim(session: ParsedSession, raw: dict, lengths: list[dict]) -> None:
    """Active pace needs per-length timing: rest is recorded as idle lengths,
    and lengths swum in drill mode are excluded from pace (but count as distance)."""
    pool_length = _number(raw.get("pool_length"))
    unit = {"metric": "m", "statute": "yd"}.get(raw.get("pool_length_unit"), "")
    session.pool_length_m = pool_length
    session.pool_length_unit = unit if pool_length else ""

    end = session.started_at + timedelta(seconds=(session.elapsed_seconds or 0) + 1)
    own = [l for l in lengths if isinstance(l.get("start_time"), datetime) and session.started_at <= l["start_time"] < end]
    active = [l for l in own if l.get("length_type") == "active"]

    if session.environment != "pool" or not pool_length or not active:
        session.quality_flags.append("no_length_data")
        return

    eligible = [l for l in active if l.get("swim_stroke") != "drill" and _number(l.get("total_timer_time")) is not None]
    if len(eligible) < len(active):
        session.quality_flags.append("lengths_excluded_from_pace")
    if session.distance_m is None:
        session.distance_m = len(active) * pool_length
    if eligible:
        session.active_swim_seconds = sum(float(l["total_timer_time"]) for l in eligible)
        session.pace_distance_m = len(eligible) * pool_length

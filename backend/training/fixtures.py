"""Synthetic FIT files for tests and local demos.

These are genuine FIT binaries written with Garmin's official encoder, but the
workouts are invented: device "development", file names starting "synthetic-".
They exercise the import path; they are not evidence that real device exports
from any particular watch or app import correctly.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from garmin_fit_sdk import Encoder, Profile

_MESG = {name: int(num) for num, name in Profile["types"]["mesg_num"].items()}
YARD = 0.9144


@dataclass
class FitBuilder:
    created: datetime
    sessions: list[dict] = field(default_factory=list)
    lengths: list[dict] = field(default_factory=list)

    def _session(self, start: datetime, sport: str, sub_sport: str, elapsed: float, timer: float | None, **extra) -> datetime:
        session = {
            "mesg_num": _MESG["session"], "message_index": len(self.sessions),
            "start_time": start, "timestamp": start + timedelta(seconds=elapsed),
            "sport": sport, "sub_sport": sub_sport, "total_elapsed_time": elapsed, **extra,
        }
        if timer is not None:
            session["total_timer_time"] = timer
        self.sessions.append(session)
        return start + timedelta(seconds=elapsed)

    def ride(self, start, minutes, km, *, ascent_m=None, sub_sport="road", paused_minutes=0.0, timer=True):
        extra = {"total_distance": km * 1000}
        if ascent_m is not None:
            extra["total_ascent"] = ascent_m
        elapsed = (minutes + paused_minutes) * 60
        return self._session(start, "cycling", sub_sport, elapsed, minutes * 60 if timer else None, **extra)

    def run(self, start, minutes, km, *, ascent_m=None, sub_sport="road"):
        extra = {"total_distance": km * 1000}
        if ascent_m is not None:
            extra["total_ascent"] = ascent_m
        return self._session(start, "running", sub_sport, minutes * 60, minutes * 60, **extra)

    def transition(self, start, seconds):
        return self._session(start, "transition", "generic", seconds, seconds)

    def open_water(self, start, minutes, metres):
        return self._session(start, "swimming", "open_water", minutes * 60, minutes * 60, total_distance=metres)

    def pool_swim(self, start, pool_length, unit, plan):
        """plan: ("swim", seconds_per_length, lengths), ("drill", seconds_per_length, lengths), or ("rest", seconds)."""
        pool_m = pool_length * (YARD if unit == "yd" else 1.0)
        t, active = start, 0
        for step in plan:
            if step[0] == "rest":
                t = self._length(t, step[1], "idle", None)
                continue
            kind, seconds, count = step
            for _ in range(count):
                t = self._length(t, seconds, "active", "drill" if kind == "drill" else "freestyle")
                active += 1
        elapsed = (t - start).total_seconds()
        return self._session(
            start, "swimming", "lap_swimming", elapsed, elapsed,  # the watch timer runs through rests
            total_distance=active * pool_m, pool_length=pool_m,
            pool_length_unit="statute" if unit == "yd" else "metric", num_active_lengths=active,
        )

    def _length(self, start, seconds, length_type, stroke):
        length = {
            "mesg_num": _MESG["length"], "message_index": len(self.lengths), "start_time": start,
            "timestamp": start + timedelta(seconds=seconds), "total_elapsed_time": seconds,
            "total_timer_time": seconds, "length_type": length_type,
        }
        if stroke:
            length["swim_stroke"] = stroke
        self.lengths.append(length)
        return start + timedelta(seconds=seconds)

    def to_bytes(self) -> bytes:
        encoder = Encoder()
        encoder.write_mesg({"mesg_num": _MESG["file_id"], "type": "activity", "manufacturer": "development",
                            "product": 0, "serial_number": 1, "time_created": self.created})
        for message in self.lengths + self.sessions:
            encoder.write_mesg(message)
        return encoder.close()


def single(kind: str, start: datetime, *args, **kwargs) -> bytes:
    builder = FitBuilder(created=start)
    getattr(builder, kind)(start, *args, **kwargs)
    return builder.to_bytes()

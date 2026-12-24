"""Synthetic FIT files for tests and local demos.

These are genuine FIT binaries, written with Garmin's official encoder (or Baseline's own in
the Mac app, which doesn't carry the SDK: fit_format.py), but the workouts are invented: device "development", file names starting "synthetic-".
They exercise the import path; they are not evidence that real device exports
from any particular watch or app import correctly.
"""

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta

try:
    from garmin_fit_sdk import Encoder, Profile
except ImportError:
    from .fit_format import Encoder, Profile

_MESG = {name: int(num) for num, name in Profile["types"]["mesg_num"].items()}
YARD = 0.9144


@dataclass
class FitBuilder:
    created: datetime
    sessions: list[dict] = field(default_factory=list)
    lengths: list[dict] = field(default_factory=list)
    records: list[dict] = field(default_factory=list)

    def powered_ride(self, start, fractions, *, ftp=250, threshold_hr=165, km=None, sub_sport="road",
                     pause_at=None, pause_s=0, dropouts=0, seed=0):
        """A ride with 1 Hz power, heart rate, and cadence records.

        `fractions` is target power per second as a fraction of FTP (e.g. a
        workout's `fractions()`). Heart rate follows power with a 30-second lag
        and drifts slowly upward, as it does in real riding. `pause_at` (seconds)
        inserts a stop of `pause_s` with no records; `dropouts` blanks a few power
        samples to mimic a sensor dropping out."""
        rng = random.Random(seed)
        hr = 95.0
        t = start
        dropped = set(rng.sample(range(60, max(61, len(fractions) - 60)), dropouts)) if dropouts else set()
        for i, fraction in enumerate(fractions):
            if pause_at is not None and i == pause_at:
                t += timedelta(seconds=pause_s)
            coasting = sub_sport != "virtual_activity" and rng.random() < 0.02
            watts = 0 if coasting else max(0, round(fraction * ftp * (1 + rng.gauss(0, 0.05))))
            target = 60 + 0.62 * threshold_hr * min(fraction, 1.3) ** 0.8 + i / 3600 * 3
            hr += (target - hr) / 30
            record = {"mesg_num": _MESG["record"], "timestamp": t,
                      "heart_rate": max(50, min(200, round(hr + rng.gauss(0, 1)))),
                      "cadence": 0 if watts == 0 else round(88 + rng.gauss(0, 3))}
            if i not in dropped:
                record["power"] = watts
            self.records.append(record)
            t += timedelta(seconds=1)
        moving = len(fractions)
        distance_km = km if km is not None else moving / 3600 * 31
        return self._session(start, "cycling", sub_sport, moving + pause_s, moving, total_distance=distance_km * 1000)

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

    def recorded_run(self, start, minutes, km, *, avg_hr, ascent_m=None, seed=0):
        """A run with 1 Hz heart-rate records that settle around `avg_hr` after a
        few minutes' warm-up, as a chest strap or watch would record them."""
        rng = random.Random(seed)
        seconds = round(minutes * 60)
        hr = 95.0
        t = start
        for i in range(seconds):
            target = avg_hr + 4 * (i / seconds - 0.5)  # a little drift over the run
            hr += (target - hr) / 45
            self.records.append({"mesg_num": _MESG["record"], "timestamp": t,
                                 "heart_rate": max(60, min(205, round(hr + rng.gauss(0, 1.2))))})
            t += timedelta(seconds=1)
        extra = {"total_distance": km * 1000}
        if ascent_m is not None:
            extra["total_ascent"] = ascent_m
        return self._session(start, "running", "road", seconds, seconds, **extra)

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
        for message in self.records + self.lengths + self.sessions:
            encoder.write_mesg(message)
        return encoder.close()


def single(kind: str, start: datetime, *args, **kwargs) -> bytes:
    builder = FitBuilder(created=start)
    getattr(builder, kind)(start, *args, **kwargs)
    return builder.to_bytes()

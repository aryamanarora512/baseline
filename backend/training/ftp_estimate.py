"""An estimate of FTP from recent rides. It's a suggestion: Baseline never changes
the athlete's FTP setting by itself.

Two readings, and the higher one is used, because each can only read low:
- Best effort: 95% of the best 20-minute power. Only as good as that effort, so
  it reads far too low if the athlete hasn't ridden hard for 20 minutes.
- Heart rate: power at each heart rate, read against the app's own zone tables,
  where each heart-rate zone corresponds to the power zone of the same number
  (e.g. the top of zone 2 is 84% of threshold heart rate and 76% of FTP). It works
  from easy rides too, but needs a threshold heart rate.

Pure functions.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from . import ride_analysis

FROM_20MIN = 0.95
WINDOW_DAYS = 42
MIN_HR_SECONDS = 30 * 60
ROUND_HR_ESTIMATE_TO = 5  # watts: it's a rough reading, so it doesn't claim more

# (share of threshold heart rate, share of FTP) at the top of zones 1–4.
ANCHORS = [(hr, power) for (_, _, hr), (_, _, power) in zip(ride_analysis.HR_ZONES[:4], ride_analysis.POWER_ZONES[:4])]


@dataclass(frozen=True)
class Evidence:
    activity_id: int
    local_date: date
    name: str
    best_20min: float | None = None
    # bpm → (pedalling seconds, watt-seconds), as stored by ride_analysis.power_by_heart_rate
    power_by_hr: dict[int, tuple[float, float]] = field(default_factory=dict)


def ftp_share(hr_share: float) -> float | None:
    """The share of FTP that matches a share of threshold heart rate, between the
    anchors. None below zone 2 or above zone 4, where heart rate says little about power."""
    for (hr0, power0), (hr1, power1) in zip(ANCHORS, ANCHORS[1:]):
        if hr0 <= hr_share <= hr1:
            return power0 + (hr_share - hr0) / (hr1 - hr0) * (power1 - power0)
    return None


def from_heart_rate(bins: dict[int, tuple[float, float]], threshold_hr: float) -> float | None:
    """The FTP that best explains the power at each heart rate (least squares,
    weighted by time). None with too little time in zone 2 or above."""
    time = numerator = denominator = 0.0
    for bpm, (seconds, watt_seconds) in bins.items():
        share = ftp_share(bpm / threshold_hr)
        if share is None or seconds <= 0:
            continue
        time += seconds
        numerator += watt_seconds * share  # seconds × mean power × share
        denominator += seconds * share * share
    return numerator / denominator if time >= MIN_HR_SECONDS else None


def estimate(rides: list[Evidence], today: date, threshold_hr: float | None) -> dict | None:
    """{value, method, activity_id, explanation}, or None without enough to go on."""
    start = today - timedelta(days=WINDOW_DAYS - 1)
    recent = [r for r in rides if start <= r.local_date <= today]
    weeks = WINDOW_DAYS // 7

    best = max((r for r in recent if r.best_20min), key=lambda r: r.best_20min, default=None)
    from_effort = best.best_20min * FROM_20MIN if best else None

    bins: dict[int, tuple[float, float]] = {}
    for ride in recent:
        for bpm, (seconds, watt_seconds) in ride.power_by_hr.items():
            old = bins.get(bpm, (0.0, 0.0))
            bins[bpm] = (old[0] + seconds, old[1] + watt_seconds)
    from_hr = from_heart_rate(bins, threshold_hr) if threshold_hr else None

    if from_hr is not None and (from_effort is None or from_hr > from_effort):
        return {
            "value": round(from_hr / ROUND_HR_ESTIMATE_TO) * ROUND_HR_ESTIMATE_TO,
            "method": "heart rate",
            "activity_id": None,
            "explanation": (f"From your power at each heart rate over the last {weeks} weeks, read against your zones "
                            f"(threshold heart rate {round(threshold_hr)} bpm). Heat, fatigue, and caffeine shift it, "
                            "so a test gives a better number."),
        }
    if from_effort is None:
        return None
    return {
        "value": round(from_effort),
        "method": "best 20 minutes",
        "activity_id": best.activity_id,
        "explanation": (f"95% of your best 20-minute power in the last {weeks} weeks ({round(best.best_20min)} W, "
                        f"{best.name} on {best.local_date:%b} {best.local_date.day}). A common field estimate. It's only as "
                        "good as that effort: if it wasn't all-out, your FTP is probably higher. A test gives a better number."),
    }

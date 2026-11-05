"""Ride analysis from recorded samples (power, heart rate, cadence).

Pure functions with no database or HTTP code. Samples arrive as offsets in
seconds from the start of the activity, with irregular spacing, missing values,
and pauses. Everything is computed on a 1-second grid built by `resample`, under
these rules (each is a unit test in tests/test_ride_analysis.py):

- A gap of more than MAX_GAP_S seconds between samples is a pause. The grid
  stops and a new segment begins; values are never bridged across a pause, and
  no rolling window spans one.
- Within a segment, a second with no sample, or whose sample has no value (a
  sensor dropout), takes the last known value for at most MAX_GAP_S seconds
  (zero-order hold, as 1 Hz recorders behave). Beyond that it is missing (None).
- Missing is never treated as 0, and a rolling window containing a missing
  second is skipped. A recorded 0 W (coasting) is a real zero and is included.

Named methods follow published conventions (Coggan power and heart-rate zones;
30-second rolling fourth-power mean for weighted power). In-app labels avoid
third-party trademarks; see docs/METRICS.md.
"""

from dataclasses import dataclass
from math import ceil

CALCULATION_VERSION = "ride-4"  # ride-4: adds power by heart rate; ride-3: the power curve; ride-2: steady-only decoupling
MAX_GAP_S = 5
WEIGHTED_WINDOW_S = 30
PEAK_DURATIONS_S = (5, 60, 300, 1200)
# The power curve's durations, 1 s to 4 h, roughly evenly spaced on a log scale.
CURVE_DURATIONS_S = (1, 2, 3, 5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 300, 420, 600, 900, 1200, 1800, 2700,
                     3600, 5400, 7200, 10800, 14400)
DECOUPLING_MIN_S = 40 * 60
DECOUPLING_MAX_VARIABILITY = 1.05  # weighted ÷ average power; steady endurance rides are ~1.00–1.03

# Upper bounds (exclusive) as fractions of FTP; the last zone is open-ended.
POWER_ZONES = [
    (1, "Active recovery", 0.56),
    (2, "Endurance", 0.76),
    (3, "Tempo", 0.91),
    (4, "Threshold", 1.06),
    (5, "VO2max", 1.21),
    (6, "Anaerobic", 1.51),
    (7, "Neuromuscular", None),
]
# Upper bounds (exclusive) as fractions of threshold heart rate.
HR_ZONES = [
    (1, "Recovery", 0.69),
    (2, "Endurance", 0.84),
    (3, "Tempo", 0.95),
    (4, "Threshold", 1.06),
    (5, "VO2max and above", None),
]


@dataclass(frozen=True)
class Segment:
    start: int  # seconds from the activity start
    values: list  # one value per second; None where missing


def resample(offsets: list[float], values: list, max_gap: int = MAX_GAP_S) -> list[Segment]:
    segments: list[Segment] = []
    seg_start, seg_values = None, []
    prev_t = None
    last_known_t, last_known_v = None, None

    def value_at(second: int, raw):
        # A value is carried forward for at most `max_gap` seconds (a dropped record
        # or a sample the sensor didn't report); after that it is missing.
        nonlocal last_known_t, last_known_v
        if raw is not None:
            last_known_t, last_known_v = second, raw
            return raw
        if last_known_t is not None and second - last_known_t <= max_gap:
            return last_known_v
        return None

    for t, v in zip(offsets, values):
        t = int(round(t))
        if prev_t is None or t - prev_t > max_gap:
            if prev_t is not None:
                segments.append(Segment(seg_start, seg_values))
            last_known_t, last_known_v = None, None  # never carried across a pause
            seg_start, seg_values = t, [value_at(t, v)]
        elif t <= prev_t:
            seg_values[-1] = value_at(prev_t, v)  # duplicate timestamp: the later sample wins
            continue
        else:
            seg_values.extend(value_at(second, None) for second in range(prev_t + 1, t))
            seg_values.append(value_at(t, v))
        prev_t = t
    if seg_start is not None:
        segments.append(Segment(seg_start, seg_values))
    return segments


def recorded_seconds(segments: list[Segment]) -> int:
    return sum(len(s.values) for s in segments)


def known(segments: list[Segment]) -> list[float]:
    return [v for s in segments for v in s.values if v is not None]


def average(segments: list[Segment]) -> float | None:
    values = known(segments)
    return sum(values) / len(values) if values else None


def maximum(segments: list[Segment]) -> float | None:
    values = known(segments)
    return max(values) if values else None


def _runs(segments: list[Segment]):
    """Stretches of consecutive known values, never crossing a pause or a gap."""
    for segment in segments:
        run: list[float] = []
        for v in segment.values:
            if v is None:
                if run:
                    yield run
                run = []
            else:
                run.append(v)
        if run:
            yield run


def rolling_means(segments: list[Segment], window: int):
    for run in _runs(segments):
        if len(run) < window:
            continue
        total = sum(run[:window])
        yield total / window
        for i in range(window, len(run)):
            total += run[i] - run[i - window]
            yield total / window


def weighted_power(segments: list[Segment]) -> float | None:
    """Fourth-root of the mean fourth power of 30-second rolling averages.
    None if there isn't a single complete 30-second window."""
    means = list(rolling_means(segments, WEIGHTED_WINDOW_S))
    if not means:
        return None
    return (sum(m ** 4 for m in means) / len(means)) ** 0.25


def peak(segments: list[Segment], seconds: int) -> float | None:
    """Highest average over any `seconds` of continuous, fully recorded data."""
    return max(rolling_means(segments, seconds), default=None)


def power_curve(segments: list[Segment]) -> dict[str, float]:
    """Best average power for every duration in CURVE_DURATIONS_S (mean-maximal
    power), each over continuous recording only. Durations longer than any
    continuous stretch are left out rather than guessed."""
    prefixes = []
    for run in _runs(segments):
        prefix = [0.0]
        for value in run:
            prefix.append(prefix[-1] + value)
        prefixes.append(prefix)
    curve = {}
    for seconds in CURVE_DURATIONS_S:
        best = None
        for prefix in prefixes:
            for start in range(len(prefix) - seconds):
                total = prefix[start + seconds] - prefix[start]
                if best is None or total > best:
                    best = total
        if best is not None:
            curve[str(seconds)] = best / seconds
    return curve


def histogram(segments: list[Segment]) -> dict[int, int]:
    """Seconds spent at each whole value (1-W or 1-bpm bins), so zone times can
    be recomputed exactly for any FTP or threshold heart rate."""
    counts: dict[int, int] = {}
    for v in known(segments):
        key = int(round(v))
        counts[key] = counts.get(key, 0) + 1
    return counts


def power_by_heart_rate(power: list[Segment], hr: list[Segment]) -> dict[str, list[float]]:
    """Pedalling seconds and total power at each whole heart rate, as
    {bpm: [seconds, watt-seconds]}. Like the histograms it doesn't depend on any
    setting, so power in any heart-rate zone can be worked out exactly later."""
    bins: dict[str, list[float]] = {}
    for ps, hs in zip(power, hr):
        for p, h in zip(ps.values, hs.values):
            if p is None or h is None or p <= 0 or h <= 0:
                continue
            entry = bins.setdefault(str(int(round(h))), [0, 0.0])
            entry[0] += 1
            entry[1] += p
    return bins


def zone_seconds(hist: dict, threshold: float, zones: list) -> list[dict]:
    totals = {number: 0 for number, _, _ in zones}
    for value, seconds in hist.items():
        fraction = float(value) / threshold
        for number, _, upper in zones:
            if upper is None or fraction < upper:
                totals[number] += seconds
                break
    known_total = sum(totals.values())
    out = []
    lower = 0.0
    for number, label, upper in zones:
        out.append({
            "zone": number,
            "label": label,
            "lower": round(lower * threshold) if number > 1 else None,
            "upper": round(upper * threshold) if upper is not None else None,
            "seconds": totals[number],
            "share": totals[number] / known_total if known_total else 0.0,
        })
        lower = upper or lower
    return out


def intensity(weighted: float, ftp: float) -> float:
    return weighted / ftp


def load(seconds: float, weighted: float, ftp: float) -> float:
    """Training load: hours × intensity² × 100 (one hour at FTP = 100)."""
    return seconds / 3600 * (weighted / ftp) ** 2 * 100


def _paired_halves(power: list[Segment], hr: list[Segment]):
    """Seconds where both power and heart rate are known, split into halves by time."""
    pairs = [(p, h) for ps, hs in zip(power, hr) for p, h in zip(ps.values, hs.values)
             if p is not None and h is not None and h > 0]
    middle = len(pairs) // 2
    return pairs[:middle], pairs[middle:], len(pairs)


def decoupling(power: list[Segment], hr: list[Segment], weighted: float | None, avg_power: float | None) -> dict:
    """Change in power per heartbeat from the first half to the second half.
    Reported only for long, steady rides; intervals make the comparison meaningless."""
    first, second, paired = _paired_halves(power, hr)
    if paired < DECOUPLING_MIN_S:
        return {"available": False, "reason": "Needs at least 40 minutes with both power and heart rate."}
    if weighted and avg_power and weighted / avg_power > DECOUPLING_MAX_VARIABILITY:
        return {"available": False, "reason": "Power was too variable (intervals or surges) for a fair first-half/second-half comparison."}

    def ratio(half):
        return (sum(p for p, _ in half) / len(half)) / (sum(h for _, h in half) / len(half))

    r1, r2 = ratio(first), ratio(second)
    if r1 <= 0:
        return {"available": False, "reason": "Not enough pedalling in the first half."}
    return {"available": True, "percent": (r1 - r2) / r1 * 100, "first_ratio": r1, "second_ratio": r2, "paired_seconds": paired}


def summarise(offsets: list[float], power: list | None, heart_rate: list | None, cadence: list | None) -> dict:
    """FTP-independent summary stored with the activity at import.
    FTP-dependent values (intensity, load, zones) are computed when shown,
    using the FTP that applied on the ride's date."""
    summary: dict = {"version": CALCULATION_VERSION}
    p_seg = resample(offsets, power) if power else None
    h_seg = resample(offsets, heart_rate) if heart_rate else None
    c_seg = resample(offsets, cadence) if cadence else None
    base = p_seg or h_seg or c_seg or []
    summary["recorded_s"] = recorded_seconds(base)

    if p_seg and known(p_seg):
        values = known(p_seg)
        weighted = weighted_power(p_seg)
        avg = sum(values) / len(values)
        summary["power"] = {
            "known_s": len(values),
            "average": avg,
            "maximum": max(values),
            "weighted": weighted,
            "variability": (weighted / avg) if weighted and avg else None,
            "work_kj": sum(values) / 1000,
            "peaks": {str(d): peak(p_seg, d) for d in PEAK_DURATIONS_S},
            "curve": power_curve(p_seg),
            "histogram": {str(k): v for k, v in histogram(p_seg).items()},
        }
    else:
        summary["power"] = None

    if h_seg and known(h_seg):
        values = [v for v in known(h_seg) if v > 0]
        summary["heart_rate"] = {
            "known_s": len(values),
            "average": sum(values) / len(values) if values else None,
            "maximum": max(values) if values else None,
            "histogram": {str(k): v for k, v in histogram(h_seg).items() if k > 0},
        } if values else None
    else:
        summary["heart_rate"] = None

    if c_seg:
        pedalling = [v for v in known(c_seg) if v > 0]
        summary["cadence"] = {"average_pedalling": sum(pedalling) / len(pedalling)} if pedalling else None
    else:
        summary["cadence"] = None

    if summary["power"] and summary["heart_rate"]:
        summary["efficiency"] = (summary["power"]["weighted"] / summary["heart_rate"]["average"]
                                 if summary["power"]["weighted"] and summary["heart_rate"]["average"] else None)
        summary["decoupling"] = decoupling(p_seg, h_seg, summary["power"]["weighted"], summary["power"]["average"])
        summary["power_by_hr"] = power_by_heart_rate(p_seg, h_seg)
    else:
        summary["efficiency"] = None
        summary["decoupling"] = {"available": False, "reason": "Needs both power and heart rate."}
        summary["power_by_hr"] = {}
    return summary


def chart_series(offsets: list[float], channels: dict[str, list | None], max_points: int = 600) -> dict:
    """Bucket averages for plotting, at most `max_points` points. Each point
    carries its segment number so a chart can break its line at pauses."""
    segments = {name: resample(offsets, values) for name, values in channels.items() if values}
    if not segments:
        return {"t": [], "segment": []}
    reference = next(iter(segments.values()))
    total = recorded_seconds(reference)
    bucket = max(1, ceil(total / max_points))
    out: dict[str, list] = {"t": [], "segment": [], **{name: [] for name in segments}}
    for index, ref in enumerate(reference):
        for start in range(0, len(ref.values), bucket):
            out["t"].append(ref.start + start + min(bucket, len(ref.values) - start) / 2)
            out["segment"].append(index)
            for name, segs in segments.items():
                chunk = [v for v in segs[index].values[start:start + bucket] if v is not None]
                out[name].append(round(sum(chunk) / len(chunk), 1) if chunk else None)
    out["bucket_s"] = bucket
    return out

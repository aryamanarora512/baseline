"""Baseline's own FIT reader against Garmin's SDK (decision 065). The Mac app can't carry the
SDK, so these hold the replacement to the SDK's answers on everything the importer uses."""

import struct
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import garmin_fit_sdk as sdk
from django.test import SimpleTestCase

from training import fit_format, fit_import, fixtures, synthetic_year
from training.fit_import import FitImportError, parse_fit

START = datetime(2026, 5, 2, 9, 0, tzinfo=timezone.utc)


def reading_with(module):
    return mock.patch.multiple(fit_import, Decoder=module.Decoder, Stream=module.Stream)


def writing_with(module):
    return mock.patch.object(fixtures, "Encoder", module.Encoder)


def read(module, data):
    """What the importer makes of a file, apart from the device's name, which differs by design."""
    with reading_with(module):
        parsed = parse_fit(data)
    return parsed.sessions, parsed.file_created_at, parsed.skipped


def fit_file(body: bytes) -> bytes:
    header = struct.pack("<BBHI4s", 14, 0x20, 2100, len(body), b".FIT")
    data = header + struct.pack("<H", fit_format.crc16(header)) + body
    return data + struct.pack("<H", fit_format.crc16(data))


def fit_time(when: datetime) -> int:
    return int((when - fit_format.EPOCH).total_seconds())


class SameAnswersTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with writing_with(sdk):
            files = synthetic_year.plan_year(date(2026, 12, 24)).files
        # One of each kind the sample year has, and a few more: rides, runs, pool swims, triathlons.
        kinds = {}
        for name, data in files:
            kinds.setdefault(name.split("-", 5)[-1], (name, data))
        cls.files = list(kinds.values()) + files[::40]

    def test_every_kind_of_file_reads_the_same(self):
        self.assertGreater(len(self.files), 10)
        for name, data in self.files:
            self.assertEqual(read(fit_format, data), read(sdk, data), name)

    def test_what_it_writes_reads_the_same_in_both(self):
        build = lambda: [fixtures.single("pool_swim", START, 25, "yd", [("swim", 24, 6), ("rest", 30), ("drill", 30, 2)]),
                         fixtures.single("powered_ride", START, [0.7] * 600, pause_at=200, pause_s=90, dropouts=4, seed=3),
                         fixtures.single("run", START, 40, 8.1, ascent_m=60)]
        with writing_with(sdk):
            theirs = build()
        with writing_with(fit_format):
            ours = build()
        for a, b in zip(ours, theirs):
            self.assertEqual(read(fit_format, a), read(sdk, b))
            self.assertEqual(read(sdk, a), read(sdk, b))

    def test_its_words_are_the_sdks_words(self):
        types = sdk.Profile["types"]
        for ours, theirs in ((fit_format.SPORT, "sport"), (fit_format.SUB_SPORT, "sub_sport"), (fit_format.SWIM_STROKE, "swim_stroke"),
                             (fit_format.LENGTH_TYPE, "length_type"), (fit_format.POOL_UNIT, "display_measure"),
                             (fit_format.FILE, "file"), (fit_format.MANUFACTURER, "manufacturer")):
            for number, word in ours.items():
                self.assertEqual(types[theirs].get(number), word, f"{theirs} {number}")
        self.assertLessEqual(set(fit_import.SPORTS), set(fit_format.SPORT.values()))
        self.assertLessEqual(fit_import.INDOOR_SUB_SPORTS | fit_import.OUTDOOR_SUB_SPORTS, set(fit_format.SUB_SPORT.values()))


class ProtocolTests(SimpleTestCase):
    """Shapes real devices write that the sample files don't."""

    def file_id(self) -> bytes:
        return struct.pack("<BBBHB", 0x40, 0, 0, 0, 2) + bytes((0, 1, 0x00, 1, 2, 0x84)) + struct.pack("<BBH", 0, 4, 1)

    def session(self, seconds: int) -> bytes:
        shape = bytes((2, 4, 0x86, 253, 4, 0x86, 5, 1, 0x00, 6, 1, 0x00, 7, 4, 0x86, 8, 4, 0x86))
        return (struct.pack("<BBBHB", 0x41, 0, 0, 18, 6) + shape
                + struct.pack("<BIIBBII", 1, fit_time(START), fit_time(START) + seconds, 2, 7, seconds * 1000, seconds * 1000))

    def both(self, data):
        ours, theirs = read(fit_format, data), read(sdk, data)
        self.assertEqual(ours, theirs)
        return ours[0][0]

    def test_big_endian_developer_fields_and_unknown_fields(self):
        # Field 200 isn't one anyone knows; the two developer bytes belong to some add-on sensor.
        definition = struct.pack(">BBBHB", 0x62, 0, 1, 20, 4) + bytes((253, 4, 0x86, 7, 2, 0x84, 200, 3, 0x0D, 3, 1, 0x02)) + bytes((1, 0, 2, 0))
        records = b"".join(struct.pack(">BIH3sBH", 2, fit_time(START) + i, 200 + i, b"abc", 0xFF if i == 2 else 140, 7) for i in range(5))
        described = (struct.pack("<BBBHB", 0x43, 0, 0, 207, 1) + bytes((3, 1, 0x02)) + bytes((3, 0))
                     + struct.pack("<BBBHB", 0x44, 0, 0, 206, 3) + bytes((0, 1, 0x02, 1, 1, 0x02, 2, 1, 0x02)) + bytes((4, 0, 0, 0x84)))
        session = self.both(fit_file(self.file_id() + described + definition + records + self.session(5)))
        self.assertEqual(session.power, [200, 201, 202, 203, 204])
        self.assertEqual(session.heart_rate, [140, 140, None, 140, 140])

    def test_compressed_timestamps_roll_over(self):
        full = struct.pack("<BBBHB", 0x42, 0, 0, 20, 2) + bytes((253, 4, 0x86, 7, 2, 0x84))
        short = struct.pack("<BBBHB", 0x43, 0, 0, 20, 1) + bytes((7, 2, 0x84))
        first = fit_time(START)
        body = self.file_id() + full + struct.pack("<BIH", 2, first, 100) + short
        for i in range(1, 70):  # past 32 seconds twice, so the 5-bit clock wraps
            body += struct.pack("<BH", 0x80 | (3 << 5) | ((first + i) & 0x1F), 100 + i)
        data = fit_file(body + self.session(70))
        with reading_with(sdk), self.assertRaises(FitImportError):
            parse_fit(data)  # the SDK doesn't read this part of the protocol, so there's nothing to compare
        session = read(fit_format, data)[0][0]
        self.assertEqual(session.offsets, [float(i) for i in range(70)])
        self.assertEqual(session.power[-1], 169)

    def test_damaged_and_wrong_files_are_refused_the_same_way(self):
        good = fixtures.single("run", START, 30, 6)
        broken = bytearray(good)
        broken[len(good) // 2] ^= 0xFF
        orphan = fit_file(b"\x05\x00\x00")  # a message with no definition before it
        for data in (b"", b"not a fit file at all", bytes(broken), good[:-10], orphan):
            for module in (sdk, fit_format):
                with reading_with(module), self.assertRaises(FitImportError):
                    parse_fit(data)

    def test_a_sport_it_has_no_word_for_is_skipped_not_guessed(self):
        body = self.file_id() + self.session(60).replace(struct.pack("<BB", 2, 7), struct.pack("<BB", 200, 7))
        with reading_with(fit_format), self.assertRaisesMessage(FitImportError, "an unknown sport"):
            parse_fit(fit_file(body))

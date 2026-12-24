"""Baseline's own FIT reader and writer, for copies of Baseline that are given away (decision 065).

The server decodes FIT files with Garmin's official SDK. Its licence allows that, but doesn't
allow the SDK to be handed to anyone else, which a downloadable Mac app would do. So the Mac
app carries this instead: the published protocol, for the five messages Baseline uses, behind
the same few calls the SDK offers. `fit_import` and `fixtures` use the SDK when it's installed
and this when it isn't, and tests hold the two to the same answers.

It reads what `fit_import` acts on and skips the rest. Two things differ from the SDK, and
neither changes a number on a chart: a device is named by its maker alone unless the file
carries its name, and heart rate that a chest strap stored for later (separate `hr` messages,
from some swims) isn't merged back into the records.
"""

import struct
from datetime import datetime, timedelta, timezone

EPOCH = datetime(1989, 12, 31, tzinfo=timezone.utc)

# Base type -> (struct code, size, the value that means "not recorded").
BASE_TYPES = {
    0x00: ("B", 1, 0xFF), 0x01: ("b", 1, 0x7F), 0x02: ("B", 1, 0xFF), 0x83: ("h", 2, 0x7FFF), 0x84: ("H", 2, 0xFFFF),
    0x85: ("i", 4, 0x7FFFFFFF), 0x86: ("I", 4, 0xFFFFFFFF), 0x0A: ("B", 1, 0), 0x8B: ("H", 2, 0), 0x8C: ("I", 4, 0),
    0x88: ("f", 4, None), 0x89: ("d", 8, None), 0x8E: ("q", 8, 0x7FFFFFFFFFFFFFFF), 0x8F: ("Q", 8, 0xFFFFFFFFFFFFFFFF),
    0x90: ("Q", 8, 0),
}
STRING = 0x07
ENUM, UINT8, UINT16, UINT32, UINT32Z = 0x00, 0x02, 0x84, 0x86, 0x8C

FILE = {1: "device", 2: "settings", 3: "sport", 4: "activity", 5: "workout", 6: "course", 7: "schedules", 9: "weight",
        10: "totals", 11: "goals", 14: "blood_pressure", 15: "monitoring_a", 20: "activity_summary", 28: "monitoring_daily",
        32: "monitoring_b", 34: "segment", 35: "segment_list"}
MANUFACTURER = {1: "garmin", 23: "suunto", 32: "wahoo_fitness", 89: "tacx", 123: "polar_electro", 255: "development",
                260: "zwift", 265: "strava", 267: "bryton", 289: "hammerhead", 294: "coros"}
SPORT = {0: "generic", 1: "running", 2: "cycling", 3: "transition", 4: "fitness_equipment", 5: "swimming", 10: "training",
         11: "walking", 12: "cross_country_skiing", 13: "alpine_skiing", 14: "snowboarding", 15: "rowing", 16: "mountaineering",
         17: "hiking", 18: "multisport", 19: "paddling", 21: "e_biking"}
SUB_SPORT = {0: "generic", 1: "treadmill", 2: "street", 3: "trail", 4: "track", 5: "spin", 6: "indoor_cycling", 7: "road",
             8: "mountain", 9: "downhill", 11: "cyclocross", 17: "lap_swimming", 18: "open_water", 45: "indoor_running",
             46: "gravel_cycling", 48: "commuting", 58: "virtual_activity"}
SWIM_STROKE = {0: "freestyle", 1: "backstroke", 2: "breaststroke", 3: "butterfly", 4: "drill", 5: "mixed", 6: "im"}
LENGTH_TYPE = {0: "idle", 1: "active"}
POOL_UNIT = {0: "metric", 1: "statute"}
DATE = "date"

# Message number -> (name, {field number: (name, base type, scale, meaning)}).
MESSAGES = {
    0: ("file_id", {0: ("type", ENUM, 1, FILE), 1: ("manufacturer", UINT16, 1, MANUFACTURER), 2: ("product", UINT16, 1, None),
                    3: ("serial_number", UINT32Z, 1, None), 4: ("time_created", UINT32, 1, DATE), 8: ("product_name", STRING, 1, None)}),
    18: ("session", {254: ("message_index", UINT16, 1, None), 253: ("timestamp", UINT32, 1, DATE), 2: ("start_time", UINT32, 1, DATE),
                     5: ("sport", ENUM, 1, SPORT), 6: ("sub_sport", ENUM, 1, SUB_SPORT), 7: ("total_elapsed_time", UINT32, 1000, None),
                     8: ("total_timer_time", UINT32, 1000, None), 9: ("total_distance", UINT32, 100, None),
                     22: ("total_ascent", UINT16, 1, None), 33: ("num_active_lengths", UINT16, 1, None),
                     44: ("pool_length", UINT16, 100, None), 46: ("pool_length_unit", ENUM, 1, POOL_UNIT)}),
    20: ("record", {253: ("timestamp", UINT32, 1, DATE), 3: ("heart_rate", UINT8, 1, None), 4: ("cadence", UINT8, 1, None),
                    7: ("power", UINT16, 1, None)}),
    101: ("length", {254: ("message_index", UINT16, 1, None), 253: ("timestamp", UINT32, 1, DATE), 2: ("start_time", UINT32, 1, DATE),
                     3: ("total_elapsed_time", UINT32, 1000, None), 4: ("total_timer_time", UINT32, 1000, None),
                     7: ("swim_stroke", ENUM, 1, SWIM_STROKE), 12: ("length_type", ENUM, 1, LENGTH_TYPE)}),
}
TIMESTAMP = 253
Profile = {"types": {"mesg_num": {number: name for number, (name, _) in MESSAGES.items()}}}


def _crc_table() -> list[int]:
    nibbles = (0x0000, 0xCC01, 0xD801, 0x1400, 0xF001, 0x3C00, 0x2800, 0xE401, 0xA001, 0x6C00, 0x7800, 0xB401, 0x5000, 0x9C01, 0x8801, 0x4400)
    table = []
    for byte in range(256):
        crc = byte
        for _ in range(2):
            crc = (crc >> 4) ^ nibbles[crc & 0xF]
        table.append(crc)
    return table


CRC_TABLE = _crc_table()


def crc16(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc = (crc >> 8) ^ CRC_TABLE[(crc ^ byte) & 0xFF]
    return crc


class FitFormatError(ValueError):
    """The bytes don't follow the FIT protocol."""


class Stream:
    """The bytes to read, made the way the SDK makes them."""

    def __init__(self, data: bytes):
        self.data = data

    @classmethod
    def from_byte_array(cls, data) -> "Stream":
        return cls(bytes(data))


class _Layout:
    """One message definition: how many bytes a message takes, and where the fields Baseline
    uses are. Fields it doesn't use, including developer fields, are stepped over."""

    __slots__ = ("size", "name", "reader", "wanted", "strings")

    def __init__(self, number: int, order: str, fields: list[tuple[int, int, int]], developer_bytes: int):
        self.size = sum(size for _, size, _ in fields) + developer_bytes
        self.name, known = MESSAGES.get(number, (None, {}))
        self.wanted, self.strings, code, offset = [], [], order, 0
        for field_number, size, base_type in fields:
            entry = known.get(field_number)
            plain = BASE_TYPES.get(base_type)
            if entry and entry[1] == STRING and base_type == STRING:
                self.strings.append((entry[0], offset, size))
                code += f"{size}x"
            elif entry and plain and plain[1] == size:
                self.wanted.append((entry[0], plain[2], entry[2], entry[3]))
                code += plain[0]
            else:  # not one Baseline uses, or an array where it expects one value
                code += f"{size}x"
            offset += size
        self.reader = struct.Struct(code)


class Decoder:
    def __init__(self, stream: Stream):
        self.data = stream.data

    def _files(self):
        """(start of messages, end of messages, end of file) for each file in the data: usually
        one, but the protocol lets several be joined."""
        data, start = self.data, 0
        while start < len(data):
            header = data[start]
            if header not in (12, 14) or len(data) < start + header or data[start + 8:start + 12] != b".FIT":
                raise FitFormatError("not a FIT header")
            body = start + header
            end = body + struct.unpack_from("<I", data, start + 4)[0]
            if len(data) < end + 2:
                raise FitFormatError("the file ends early")
            yield start, body, end
            start = end + 2

    def is_fit(self) -> bool:
        data = self.data
        return len(data) >= 14 and data[0] in (12, 14) and data[8:12] == b".FIT"

    def check_integrity(self) -> bool:
        try:
            for start, body, end in self._files():
                if body - start == 14:
                    header_crc = struct.unpack_from("<H", self.data, start + 12)[0]
                    if header_crc and header_crc != crc16(self.data[start:start + 12]):
                        return False
                if struct.unpack_from("<H", self.data, end)[0] != crc16(self.data[start:end]):
                    return False
        except FitFormatError:
            return False
        return True

    def read(self, **_options) -> tuple[dict[str, list[dict]], list[Exception]]:
        """Every message Baseline uses, by the SDK's names ("session_mesgs"), and what went
        wrong. The options are the SDK's; this always does what `fit_import` asks for: dates as
        datetimes, types as words, scales applied."""
        messages: dict[str, list[dict]] = {}
        try:
            for _, body, end in self._files():
                self._messages(body, end, messages)
        except (FitFormatError, struct.error, IndexError) as problem:
            return messages, [problem]
        return messages, []

    def _messages(self, at: int, end: int, messages: dict[str, list[dict]]) -> None:
        data = self.data
        layouts: dict[int, _Layout] = {}
        last_timestamp = 0
        while at < end:
            header = data[at]
            at += 1
            if header & 0x80:  # a data message whose time is a 5-bit offset from the last one
                kind, offset = (header >> 5) & 0x3, header & 0x1F
                last_timestamp += (offset - last_timestamp) & 0x1F
            elif header & 0x40:
                order = ">" if data[at + 1] else "<"
                number, count = struct.unpack_from(order + "HB", data, at + 2)
                at += 5
                fields = [(data[at + i], data[at + i + 1], data[at + i + 2]) for i in range(0, count * 3, 3)]
                at += count * 3
                developer_bytes = 0
                if header & 0x20:
                    developer = data[at]
                    developer_bytes = sum(data[at + 2 + i * 3] for i in range(developer))
                    at += 1 + developer * 3
                layouts[header & 0xF] = _Layout(number, order, fields, developer_bytes)
                continue
            else:
                kind, offset = header & 0xF, None
            layout = layouts.get(kind)
            if layout is None:
                raise FitFormatError("a message came before its definition")
            if at + layout.size > end:
                raise FitFormatError("a message runs past the end")
            if layout.name:
                message = {}
                for (name, missing, scale, meaning), value in zip(layout.wanted, layout.reader.unpack_from(data, at)):
                    if value == missing or value != value:
                        continue
                    if meaning is DATE:
                        if name == "timestamp":
                            last_timestamp = value
                        value = EPOCH + timedelta(seconds=value)
                    elif meaning is not None:
                        value = meaning.get(value)
                    elif scale != 1:
                        value = value / scale
                    message[name] = value
                for name, start, size in layout.strings:
                    text = data[at + start:at + start + size].split(b"\0")[0].decode("utf-8", "replace")
                    if text:
                        message[name] = text
                if offset is not None:
                    message["timestamp"] = EPOCH + timedelta(seconds=last_timestamp)
                if layout.name == "file_id":
                    message.pop("product", None)  # a number that means nothing without the maker's list
                messages.setdefault(layout.name + "_mesgs", []).append(message)
            at += layout.size


class Encoder:
    """Writes the messages above, for sample training. Never used on an athlete's own files."""

    def __init__(self):
        self.body = bytearray()
        self.current = None  # the definition in force; a new one is written when the shape changes

    def write_mesg(self, message: dict) -> None:
        number = message["mesg_num"]
        known = {name: (field, base, scale, meaning) for field, (name, base, scale, meaning) in MESSAGES[number][1].items()}
        shape, code, values = [], "<", []
        for name, value in message.items():
            if name == "mesg_num" or value is None:
                continue
            field, base, scale, meaning = known[name]
            if meaning is DATE:
                value = int((value - EPOCH).total_seconds())
            elif meaning is not None:
                value = next(n for n, word in meaning.items() if word == value)
            else:
                value = round(value * scale)
            letter, size, _ = BASE_TYPES[base]
            shape.append((field, size, base))
            code += letter
            values.append(value)
        if (number, shape) != self.current:
            self.body += struct.pack("<BBBHB", 0x40, 0, 0, number, len(shape)) + b"".join(bytes(f) for f in shape)
            self.current = (number, shape)
        self.body += b"\0" + struct.pack(code, *values)

    def close(self) -> bytes:
        header = struct.pack("<BBHI4s", 14, 0x20, 2100, len(self.body), b".FIT")
        data = header + struct.pack("<H", crc16(header)) + bytes(self.body)
        return data + struct.pack("<H", crc16(data))

"""EU5 local save observations and default PC key bindings. No input is sent here."""

from __future__ import annotations

import math
import os
import re
import subprocess
import zipfile
import zlib
from collections.abc import Iterator
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from threading import Timer
from typing import BinaryIO

COMMANDS: dict[str, tuple[str, ...]] = {
    "toggle_pause": ("space",),
    "back": ("esc",),
    "center_capital": ("home",),
    "find_location": ("f",),
    "government": ("f1",),
    "economy": ("f2",),
    "production": ("f3",),
    "society": ("f4",),
    "diplomacy": ("f5",),
    "military": ("f6",),
    "geopolitics": ("f7",),
    "advances": ("f8",),
    "map_modes": ("m",),
    "map_terrain": ("ctrl+q",),
    "map_materials": ("ctrl+r",),
    "map_control": ("ctrl+t",),
    "map_population": ("ctrl+d",),
    "map_cultures": ("ctrl+f",),
    "map_religions": ("ctrl+g",),
    "map_proximity": ("ctrl+y",),
}

_LIMIT = 512 * 1024 * 1024
_TIMEOUT = 120


def _read_limited(stream: BinaryIO) -> bytearray:
    result = bytearray()
    while chunk := stream.read(1024 * 1024):
        if len(result) + len(chunk) > _LIMIT:
            raise ValueError("Decoded EU5 save exceeds the size limit")
        result.extend(chunk)
    return result


def _melt(path: Path) -> bytearray:
    """Use only a locally configured decoder. Never search the working directory."""
    exe = Path(os.environ.get("EU5_RAKALY", ""))
    if not exe.is_absolute() or not exe.is_file() or (os.name == "nt" and exe.suffix.lower() != ".exe"):
        raise ValueError("Binary EU5 save. Set EU5_RAKALY to an absolute trusted Rakaly CLI path.")
    args = [str(exe), "melt", "--to-stdout", str(path.resolve(strict=True))]
    with subprocess.Popen(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        shell=False,
    ) as proc:
        watchdog = Timer(_TIMEOUT, proc.kill)
        watchdog.daemon = True
        watchdog.start()
        try:
            assert proc.stdout is not None
            out = _read_limited(proc.stdout)
            if proc.wait() != 0:
                raise ValueError("Rakaly failed or timed out. Check EU5 and Rakaly versions.")
            return out
        finally:
            watchdog.cancel()
            if proc.poll() is None:
                proc.kill()


def _body(data: bytes | bytearray) -> int:
    if data.startswith(b"SAV"):
        end = data.find(b"\n", 0, 128)
        if end < 0:
            raise ValueError("Incomplete EU5 save header")
        return end + 1
    return 3 if data.startswith(b"\xef\xbb\xbf") else 0


def _plaintext(head: bytes) -> bool:
    body = head[_body(head) :]
    return b"=" in body and b"\x00" not in body


def _load(path: Path) -> tuple[bytearray, str]:
    with path.open("rb") as stream:
        head = stream.read(8192)
        stream.seek(0)
        if zipfile.is_zipfile(stream):
            try:
                with zipfile.ZipFile(stream) as archive:
                    records = [entry for entry in archive.infolist() if entry.filename == "gamestate"]
                    if len(records) != 1 or sum(e.file_size for e in archive.infolist()) > _LIMIT:
                        raise ValueError("EU5 save needs one gamestate and a bounded decoded size")
                    entry = records[0]
                    if entry.flag_bits & 1:
                        raise ValueError("Encrypted EU5 archive")
                    if entry.compress_type in (
                        zipfile.ZIP_STORED,
                        zipfile.ZIP_DEFLATED,
                    ):
                        with archive.open(entry) as game:
                            if _plaintext(game.peek(8192)[:8192]):
                                return _read_limited(game), "zip_text"
            except (zipfile.BadZipFile, zlib.error, EOFError) as exc:
                raise ValueError("Damaged EU5 archive") from exc
        elif _plaintext(head):
            stream.seek(0)
            return _read_limited(stream), "text"
        elif not head.startswith(b"SAV"):
            raise ValueError("Unrecognized EU5 save")
    return _melt(path), "rakaly"


# A block is a pair of byte offsets. Skip large unrelated sections (population,
# buildings, history) instead of materializing millions of intermediate objects.
_Span = tuple[int, int]
_Value = str | _Span
_QUOTED = rb'"(?:[^"\\]++|\\.)*+"'
_BOUNDARY = re.compile(_QUOTED + rb'|#[^\r\n]*|[{}"]')
_TOKEN = re.compile(_QUOTED + rb'|#[^\r\n]*|[{}="]|[^\s{}="#]+')
_ASSIGN = re.compile(rb"\s*=")


class _Text:
    def __init__(self, data: bytearray):
        self.data = data
        self.root = (_body(data), len(data))

    def _block(self, start: int, stop: int) -> _Span:
        depth = 1
        for token in _BOUNDARY.finditer(self.data, start, stop):
            char = self.data[token.start()]
            if char == 123:  # {
                depth += 1
                if depth > 256:
                    raise ValueError("EU5 save nested too deeply")
            elif char == 125:  # }
                depth -= 1
                if not depth:
                    return start, token.start()
            elif char == 34 and token.end() == token.start() + 1:
                raise ValueError("Unterminated EU5 string")
        raise ValueError("Incomplete EU5 block")

    def items(self, span: _Value | None) -> Iterator[tuple[str | None, _Value]]:
        """Reads both key=value records and anonymous list elements."""
        if not isinstance(span, tuple):
            return
        pos, stop = span
        key = None
        while (match := _TOKEN.search(self.data, pos, stop)) is not None:
            pos = match.end()
            first = self.data[match.start()]
            if first == 35:  # comment
                continue
            value: _Value
            if first == 123:
                value = self._block(pos, stop)
                pos = value[1] + 1
            elif first in (125, 61) or (first == 34 and pos - match.start() == 1):
                raise ValueError("Malformed EU5 value")
            else:
                if pos - match.start() > 65536:
                    raise ValueError("Unexpectedly long EU5 token")
                value = match.group().strip(b'"').decode("utf-8", errors="replace")
                if key is None and (equal := _ASSIGN.match(self.data, pos, stop)):
                    key, pos = value, equal.end()
                    continue
            yield key, value
            key = None
        if key is not None:
            raise ValueError("Missing EU5 value")

    def fields(self, span: _Value | None) -> dict[str, _Value]:
        values = {}
        for key, value in self.items(span):
            if key is not None:
                if len(values) >= 100_000:
                    raise ValueError("EU5 table exceeds the entry limit")
                values[key] = value
        return values


def _player_ids(doc: _Text, span: _Value) -> set[str]:
    result = set()
    for key, value in doc.items(span):
        if key == "country" and isinstance(value, str):
            result.add(value)
        elif isinstance(value, tuple):
            record = doc.fields(value)
            if isinstance(record.get("country"), str):
                result.add(record["country"])
    return result


def _tag(record: dict, fallback: _Value | None) -> str | None:
    for value in (
        fallback,
        record.get("definition"),
        record.get("tag"),
        record.get("country_name"),
    ):
        if isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{1,11}", value):
            return value.upper()
    return None


def _select(doc: _Text, countries: _Value, wanted: str) -> tuple[str, str | None, dict]:
    table = doc.fields(countries)
    tags = doc.fields(table.get("tags"))
    records = doc.fields(table["database"]) if "database" in table else table
    found = None
    for identity, span in records.items():
        if not identity.isdecimal() or not isinstance(span, tuple):
            continue
        if wanted.isdecimal() and identity != wanted:
            continue
        if identity in tags and not wanted.isdecimal() and _tag({}, tags[identity]) != wanted:
            continue
        record = doc.fields(span)
        tag = _tag(record, tags.get(identity))
        if wanted in (identity, tag):
            if found is not None:
                raise ValueError("Ambiguous EU5 tag. Supply a numeric country ID.")
            found = identity, tag, record
    if found is None:
        raise ValueError("Country not present in EU5 save")
    return found


def _numbers(record: dict, *names: str) -> dict:
    result = {}
    for key in names:
        raw = record.get(key)
        if isinstance(raw, str) and re.fullmatch(r"[+-]?\d{1,18}(?:\.\d{1,12})?", raw):
            number = float(raw) if "." in raw else int(raw)
            if math.isfinite(number):
                result[key] = number
    return result


def _project(data: bytearray, country: str | None) -> dict:
    doc = _Text(data)
    players: set[str] = set()
    root = {}
    for key, value in doc.items(doc.root):
        if key in ("played_country", "played_countries"):
            players.update(_player_ids(doc, value))
        elif key in ("countries", "metadata", "date", "locations"):
            root[key] = value
    if "countries" not in root:
        raise ValueError("Missing EU5 countries table")
    if country is None:
        if len(players) != 1:
            raise ValueError("Specify a country tag or ID for this EU5 save")
        country = next(iter(players))
    if not isinstance(country, str) or not re.fullmatch(r"[a-zA-Z0-9_]{1,12}", country.strip()):
        raise ValueError("Expected a country tag or numeric ID")
    identity, tag, state = _select(doc, root["countries"], country.strip().upper())
    meta = doc.fields(root.get("metadata"))
    date = meta.get("date", root.get("date"))
    version = meta.get("version")
    economy = _numbers(doc.fields(state.get("economy")), "income", "expense", "monthly_gold")
    economy.update(_numbers(state, "last_months_tax_income", "current_tax_base", "monthly_trade_value"))
    if "income" in economy and "expense" in economy:
        economy["income_less_expense"] = round(economy["income"] - economy["expense"], 6)
    currency = _numbers(
        doc.fields(state.get("currency_data")),
        "gold",
        "inflation",
        "stability",
        "prestige",
        "manpower",
        "government_power",
        "army_tradition",
        "navy_tradition",
    )
    info = _numbers(
        state,
        "capital",
        "great_power_rank",
        "great_power_points",
        "max_manpower",
        "monthly_manpower",
        "max_sailors",
    )
    owned = state.get("owned_locations")
    if isinstance(owned, tuple):
        info["owned_location_count"] = sum(
            1 for _, value in doc.items(owned) if isinstance(value, str) and value.isdecimal()
        )
    if not (currency or economy or info):
        raise ValueError("EU5 country record has no supported numeric fields")
    result = {
        "game": "eu5",
        "source": "save",
        "live": False,
        "date": date
        if isinstance(date, str) and re.fullmatch(r"\d{1,4}(?:\.\d{1,2}){2,3}", date)
        else None,
        "version": version
        if isinstance(version, str) and re.fullmatch(r"[\d.]{1,24}", version)
        else None,
        "country": {"id": identity, "tag": tag, **info},
        "economy": economy,
        "currency": currency,
    }
    if "capital" in info and "locations" in root:
        locations = doc.fields(root["locations"])
        for name in ("locations", "database"):
            if name in locations:
                locations = doc.fields(locations[name])
        capital = doc.fields(locations.get(str(info["capital"])))
        result["capital"] = _numbers(
            capital,
            "owner",
            "controller",
            "control",
            "prosperity",
            "market_access",
            "development",
            "tax",
            "possible_tax",
        )
    return result


def _revision(path: Path) -> tuple[int, ...]:
    info = path.stat()
    return info.st_size, info.st_mtime_ns, info.st_ino, info.st_dev, info.st_ctime_ns


@lru_cache(maxsize=1)
def _snapshot(path: Path, country: str | None, revision: tuple[int, ...]) -> dict:
    # Retain one small projection, never the original save or decoder output.
    data, encoding = _load(path)
    result = _project(data, country)
    if _revision(path) != revision:
        raise ValueError("EU5 save changed while reading. Retry after saving finishes.")
    return {**result, "encoding": encoding, "modified_unix": revision[1] / 1e9}


def read_state(path: Path, country: str | None = None) -> dict:
    """Project the selected .eu5 save, or the newest direct child of a save directory."""
    path = Path(path)
    if path.is_dir():
        saves = (
            p
            for p in path.iterdir()
            if p.suffix.lower() == ".eu5" and not p.is_symlink() and p.is_file()
        )
        latest = max(saves, key=lambda p: (p.stat().st_mtime_ns, p.name), default=None)
        if latest is None:
            raise ValueError("No local EU5 saves in this directory")
        path = latest
    if path.suffix.lower() != ".eu5" or path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular .eu5 save file")
    revision = _revision(path)
    if not 0 < revision[0] <= _LIMIT:
        raise ValueError("EU5 save is empty or exceeds the size limit")
    return deepcopy(_snapshot(path.absolute(), country, revision))

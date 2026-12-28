"""Read-only access to the tables of a Microsoft Money file (.mny).

A Money file is a Jet 4 database (the engine behind Access 2000) in Money's
own "MSISAM" variant: pages 1 to 14, which hold the table catalogue, are RC4
encrypted; everything after them is not. Files that never had a password are
encrypted too, with an empty one.

The page layout follows the notes of the mdbtools project, and the key
derivation that of Jackcess Encrypt (Apache License 2.0,
https://jackcessencrypt.sourceforge.io).
"""

from __future__ import annotations

import datetime
import hashlib
import struct
from pathlib import Path
from typing import Iterator, Optional

PAGE = 4096
_LAST_ENCRYPTED_PAGE = 14
_EPOCH = datetime.datetime(1899, 12, 30)

BOOL, BYTE, INT, LONG, MONEY, FLOAT, DOUBLE, DATETIME = range(1, 9)
BINARY, TEXT, OLE, MEMO = 9, 10, 11, 12
GUID = 15
_FIXED = {BYTE: "<B", INT: "<h", LONG: "<i", FLOAT: "<f", DOUBLE: "<d"}


class JetError(Exception):
    """The file is not a Money file, or is damaged."""


class PasswordError(JetError):
    """The file needs a password, or the one given is wrong."""


def _rc4(key: bytes, data: bytes) -> bytes:
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) & 0xFF
        s[i], s[j] = s[j], s[i]
    out = bytearray(len(data))
    i = j = 0
    for n, byte in enumerate(data):
        i = (i + 1) & 0xFF
        j = (j + s[i]) & 0xFF
        s[i], s[j] = s[j], s[i]
        out[n] = byte ^ s[(s[i] + s[j]) & 0xFF]
    return bytes(out)


def _u16(data: bytes, pos: int) -> int:
    return struct.unpack_from("<H", data, pos)[0]


def _u32(data: bytes, pos: int) -> int:
    return struct.unpack_from("<I", data, pos)[0]


def _unpack_backup(data: bytes) -> bytes:
    """The Money file inside a Money backup (.mbf), which is a Windows cabinet
    holding that one file. Anything else is returned as it is."""
    if data[:4] != b"MSCF":
        return data
    if data[30:32] != b"\0\0":  # reserved areas or several cabinets
        raise JetError("This kind of Money backup cannot be read. "
                       "Restore it in Money and use the .mny file.")
    try:
        at, blocks, method = struct.unpack_from("<IHH", data, 36)
        if method & 0xF:
            raise JetError("This Money backup is compressed, which Argent cannot "
                           "read. Restore it in Money and use the .mny file.")
        out = []
        for _ in range(blocks):
            size = _u16(data, at + 4)
            out.append(data[at + 8:at + 8 + size])
            at += 8 + size
    except struct.error as e:
        raise JetError("This Money backup is damaged.") from e
    return b"".join(out)


def _mix(salt: bytes, data: bytes) -> bytes:
    value = _u32(salt, 0)
    for i, byte in enumerate(data):
        value ^= (byte << (i % 24)) & 0xFFFFFFFF
    return struct.pack("<I", value)


class JetFile:
    def __init__(self, path: str | Path, password: str = ""):
        self._data = _unpack_backup(Path(path).read_bytes())
        if len(self._data) < 3 * PAGE or self._data[4:19] != b"MSISAM Database":
            raise JetError("This is not a Microsoft Money file.")
        self._key, self._page_at = self._make_key(password)
        self._decrypted: dict[int, bytes] = {}
        try:
            self._tables = {
                row["Name"]: row["Id"] & 0xFFFFFF
                for row in self._rows_of(2)
                if row["Type"] == 1 and row["Name"]
            }
        except (struct.error, IndexError, KeyError, UnicodeDecodeError) as e:
            raise JetError("This Money file is damaged and cannot be read.") from e

    # ---- Encryption -------------------------------------------------------

    def _make_key(self, password: str) -> tuple[bytes, int]:
        """The page key, and the offset in it where the page number goes."""
        # the header is additionally hidden behind a fixed key
        head = bytearray(self._data[:PAGE])
        head[24:152] = _rc4(b"\xc7\xda\x39\x6b", bytes(head[24:152]))
        head = bytes(head)
        salt = head[0x72:0x7A]
        flags = head[0x298]
        if flags & 0x6:
            digest = hashlib.sha1 if flags & 0x20 else hashlib.md5
            text = password.upper().encode("utf-16-le")[:40].ljust(40, b"\0")
            key = digest(text, usedforsecurity=False).digest()[:16]
            check_at = 0x2E9 + salt[0]
            check = head[check_at:check_at + 4]
            if any(check) and _rc4(key + salt, check) != salt[:4]:
                raise PasswordError(
                    "That password does not open this file." if password
                    else "This file is protected by a password.")
            return key + salt[:4], 16
        # Money 2001 and older: the key does not depend on the password
        region = bytearray(head[0x42:0x42 + 80])
        mask = struct.pack("<i", int(struct.unpack_from("<d", head, 0x72)[0]))
        for i in range(40):
            region[i] ^= mask[i % 4]
        for i in range(20):
            region[60 + i] ^= mask[i % 4]
        return _mix(_mix(salt[:4], bytes(region[::2])), head[4:19]), 0

    def _page(self, number: int) -> bytes:
        if number not in self._decrypted:
            page = self._data[number * PAGE:(number + 1) * PAGE]
            if len(page) < PAGE:
                raise JetError("This Money file is cut off or damaged.")
            if not 1 <= number <= _LAST_ENCRYPTED_PAGE:
                return page
            key, at = bytearray(self._key), self._page_at
            struct.pack_into("<I", key, at, _u32(key, at) ^ number)
            self._decrypted[number] = _rc4(bytes(key), page)
        return self._decrypted[number]

    # ---- Pages and rows ---------------------------------------------------

    def _slot(self, page: bytes, row: int) -> tuple[int, int, int]:
        """(flags, start, end) of a row on a data page."""
        raw = _u16(page, 14 + 2 * row)
        end = _u16(page, 12 + 2 * row) & 0x1FFF if row else PAGE
        return raw & 0xC000, raw & 0x1FFF, end

    def _pointed(self, pointer: int) -> bytes:
        """The row a 4-byte pointer (row number, 3-byte page) refers to."""
        page = self._page(pointer >> 8)
        _, start, end = self._slot(page, pointer & 0xFF)
        return page[start:end]

    def _table_pages(self, usage: int) -> Iterator[int]:
        """Data pages listed in a table's usage map."""
        entry = self._pointed(usage)
        if entry[0] == 0:
            maps = [(_u32(entry, 1), entry[5:])]
        else:
            per_map = (PAGE - 4) * 8
            maps = [(i * per_map, self._page(p)[4:])
                    for i in range((len(entry) - 1) // 4)
                    if (p := _u32(entry, 1 + 4 * i))]
        for first, bits in maps:
            for i, byte in enumerate(bits):
                for bit in range(8):
                    if byte >> bit & 1:
                        yield first + i * 8 + bit

    def _definition(self, number: int) -> tuple[list[tuple], int]:
        """Columns of a table and the pointer to its usage map."""
        page = self._page(number)
        if page[0] != 2:
            raise JetError("This Money file is damaged and cannot be read.")
        body, seen = page, {number}
        while (following := _u32(page, 4)) and following not in seen:
            seen.add(following)
            page = self._page(following)
            body += page[8:]
        count, indexes = _u16(body, 45), _u32(body, 51)
        at = 63 + 12 * indexes
        name_at = at + 25 * count
        columns = []
        for i in range(count):
            entry = body[at + 25 * i:at + 25 * (i + 1)]
            size = _u16(body, name_at)
            name = body[name_at + 2:name_at + 2 + size].decode("utf-16-le")
            name_at += 2 + size
            columns.append((name, entry[0], _u16(entry, 5), _u16(entry, 7),
                            bool(entry[15] & 1), _u16(entry, 21), _u16(entry, 23)))
        return columns, _u32(body, 55)

    def _rows_of(self, table_page: int) -> Iterator[dict]:
        columns, usage = self._definition(table_page)
        for number in self._table_pages(usage):
            page = self._page(number)
            if page[0] != 1 or _u32(page, 4) != table_page:
                continue
            for r in range(_u16(page, 12)):
                flags, start, end = self._slot(page, r)
                if flags & 0x8000:  # deleted
                    continue
                row = page[start:end]
                while flags & 0x4000:  # moved to another page
                    pointer = _u32(row, 0)
                    target = self._page(pointer >> 8)
                    flags, start, end = self._slot(target, pointer & 0xFF)
                    row = target[start:end]
                if row:
                    yield self._decode_row(row, columns)

    def _decode_row(self, row: bytes, columns: list[tuple]) -> dict:
        stored = _u16(row, 0)
        mask_size = (stored + 7) // 8
        mask_at = len(row) - mask_size
        variable = _u16(row, mask_at - 2) if any(not c[4] for c in columns) else 0
        out = {}
        for name, kind, number, var_index, fixed, offset, length in columns:
            present = (number < stored
                       and row[mask_at + number // 8] >> (number % 8) & 1)
            if kind == BOOL:
                out[name] = bool(present)
            elif not present:
                out[name] = None
            elif fixed:
                out[name] = self._value(kind, row[2 + offset:2 + offset + length])
            elif var_index >= variable:
                out[name] = None
            else:
                at = mask_at - 4 - 2 * var_index
                out[name] = self._value(kind, row[_u16(row, at):_u16(row, at - 2)])
        return out

    # ---- Values -----------------------------------------------------------

    def _value(self, kind: int, raw: bytes):
        if kind in _FIXED:
            return struct.unpack(_FIXED[kind], raw)[0]
        if kind == MONEY:  # ten-thousandths
            return struct.unpack("<q", raw)[0]
        if kind == DATETIME:
            days = struct.unpack("<d", raw)[0]
            try:
                return _EPOCH + datetime.timedelta(days=days)
            except OverflowError:
                return None
        if kind == TEXT:
            return self._text(raw)
        if kind in (MEMO, OLE):
            long = self._long_value(raw)
            return self._text(long) if kind == MEMO else long
        return raw

    def _long_value(self, raw: bytes) -> bytes:
        if len(raw) < 12:
            return b""
        size, where = _u32(raw, 0) & 0x3FFFFFFF, _u32(raw, 0) >> 30
        if where & 2:
            return raw[12:12 + size]
        pointer = _u32(raw, 4)
        if where & 1:
            return self._pointed(pointer)[:size]
        out = b""
        while pointer and len(out) < size:
            chunk = self._pointed(pointer)
            pointer = _u32(chunk, 0)
            out += chunk[4:]
        return out[:size]

    @staticmethod
    def _text(raw: bytes) -> str:
        if raw[:2] != b"\xff\xfe":
            return raw.decode("utf-16-le", "replace")
        # compressed: one byte per character, a zero byte switches to and
        # from plain UTF-16
        out, compressed, pos = "", True, 2
        while pos < len(raw):
            if compressed:
                end = raw.find(b"\0", pos)
                end = len(raw) if end < 0 else end
                out += raw[pos:end].decode("latin-1")
                pos = end + 1
            else:
                end = pos
                while end + 1 < len(raw) and raw[end] != 0:
                    end += 2
                out += raw[pos:end].decode("utf-16-le", "replace")
                pos = end + 1
            compressed = not compressed
        return out

    # ---- Public -----------------------------------------------------------

    def tables(self) -> list[str]:
        return sorted(self._tables)

    def rows(self, table: str) -> list[dict]:
        """Every row of a table as a dict; empty if there is no such table."""
        page: Optional[int] = self._tables.get(table)
        if page is None:
            return []
        try:
            return list(self._rows_of(page))
        except (struct.error, IndexError, RecursionError) as e:
            raise JetError(f"This Money file is damaged ({table}).") from e

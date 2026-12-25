"""Recover deleted rows from SQLite databases.

When an app deletes a chat or a call, the row is usually only *unlinked*, not
wiped: its bytes stay in free space inside the .db file, or in the -wal side
file, until that space is reused. This reads the raw bytes of a database and
rebuilds records that the database itself no longer lists. It never changes the
evidence file; it only reads a copy.

This is best-effort. A recovered row is a real deleted row only as far as the
leftover bytes allow, so the report marks these clearly as "carved".
"""
import re
import struct
from pathlib import Path


def _varint(buf, pos):
    """Read a SQLite variable-length integer. Returns (value, bytes_used)."""
    value = 0
    for i in range(9):
        if pos + i >= len(buf):
            return None, 0
        byte = buf[pos + i]
        if i == 8:
            return (value << 8) | byte, 9
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            return value, i + 1
    return value, 9


# How many bytes each "serial type" takes in the record body.
_FIXED = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 6, 6: 8, 7: 8, 8: 0, 9: 0}


def _decode_record(buf, pos, want_columns):
    """Try to read one record starting at pos. Returns (values, total_length) or None."""
    header_len, used = _varint(buf, pos)
    if not header_len or header_len > 0x7FFF or used == 0 or pos + header_len > len(buf):
        return None
    serials, p, header_end = [], pos + used, pos + header_len
    while p < header_end:
        serial, step = _varint(buf, p)
        if step == 0:
            return None
        if len(serials) == want_columns or serial in (10, 11):    # too many columns, or a type SQLite never writes
            return None
        serials.append(serial)
        p += step
    if p != header_end or len(serials) != want_columns:
        return None
    values, body = [], header_end
    for serial in serials:
        if serial in _FIXED:
            size = _FIXED[serial]
            raw = buf[body:body + size]
            if len(raw) != size:
                return None
            if serial in (1, 2, 3, 4, 5, 6):
                values.append(int.from_bytes(raw, "big", signed=True))
            elif serial == 7:
                values.append(struct.unpack(">d", raw)[0] if size == 8 else None)
            elif serial == 8:
                values.append(0)
            elif serial == 9:
                values.append(1)
            else:
                values.append(None)
        elif serial >= 12:
            size = (serial - 12) // 2
            if size > 2_000_000 or body + size > len(buf):
                return None
            raw = buf[body:body + size]
            if serial % 2:                                   # odd -> text
                try:
                    text = raw.decode("utf-8")
                except UnicodeDecodeError:
                    return None
                if any(ord(c) < 9 for c in text):            # control bytes mean this is not real text
                    return None
                values.append(text)
            else:
                values.append("<blob %d bytes>" % size if size else "")
        else:
            return None
        body += size if serial >= 12 else _FIXED.get(serial, 0)
    return values, body - pos


def _text_key(values):
    """A row's identity for de-duplication: only its text/blob fields (integers such as an
    autonumber id are stored differently for live vs deleted rows, so they are ignored)."""
    return tuple(v for v in values if isinstance(v, str) and len(v) >= 2)


def _live_keys(db, table):
    """The text identity of every row the database still lists, to drop carved duplicates."""
    keys = set()
    try:
        for row in db.execute(f'SELECT * FROM "{table}"'):
            keys.add(_text_key(list(row)))
    except Exception:
        pass
    return keys


# 1 for every byte that ends a variable-length integer, 0 for every byte that continues one.
_ENDS = bytes(1 if b < 0x80 else 0 for b in range(256))


def _candidates(data, count, start=100):
    """Positions where a record with `count` columns could begin.

    A record starts with the length of its header, and the header holds one integer per
    column. So the number of integer endings in the header must be exactly `count`. This
    throws away nearly every position before the slow decoding.
    """
    ends = data.translate(_ENDS)
    low, high = count + 1, min(9 * count + 1, 127)
    if low <= 127:
        first = re.compile(b"[" + re.escape(bytes([low])) + b"-" + re.escape(bytes([high])) + b"]")
        for m in first.finditer(data, start):
            pos = m.start()
            if ends.count(1, pos + 1, pos + data[pos]) == count:
                yield pos
    if 9 * count + 2 > 127:                                  # wide tables: the length itself takes two bytes
        for m in re.compile(rb"[\x81-\xff][\x00-\x7f]").finditer(data, start):
            pos = m.start()
            size = (data[pos] & 0x7F) << 7 | data[pos + 1]
            if count + 2 <= size <= 9 * count + 2 and ends.count(1, pos + 2, pos + size) == count:
                yield pos


def carve_database(path, tables):
    """Recover deleted rows. `tables` maps table name -> (column names, column count).

    Returns {table: [row-dicts]} where each row is a recovered deleted record.
    """
    import sqlite3
    data = Path(path).read_bytes()
    for extra in ("-wal", "-journal"):
        side = Path(str(path) + extra)
        if side.exists():
            data += side.read_bytes()                        # old page copies live here too
    db = sqlite3.connect(path)
    db.text_factory = lambda b: b.decode("utf-8", "replace")
    found = {}
    for table, (names, count) in tables.items():
        live = _live_keys(db, table)
        seen, rows = set(), []
        done = 0                                             # end of the last live row
        for pos in _candidates(data, count):
            if pos < done:
                continue
            record = _decode_record(data, pos, count)
            if record:
                values, length = record
                key = _text_key(values)
                if key in live:
                    done = pos + max(1, length)              # surely a real row, so nothing can begin inside it
                elif key and key not in seen:
                    seen.add(key)
                    rows.append(dict(zip(names, values)))
        if rows:
            found[table] = rows
    db.close()
    return found


def _schema(db_path):
    """Return {table: (column_names, count)} for every normal table in a database."""
    import sqlite3
    out = {}
    try:
        db = sqlite3.connect(db_path)
        tables = [r[0] for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        for t in tables:
            cols = [r[1] for r in db.execute(f'PRAGMA table_info("{t}")')]
            if cols:
                out[t] = (cols, len(cols))
        db.close()
    except Exception:
        pass
    return out


def _pick(cols):
    """Guess which columns hold the time, the other party, and the message text."""
    low = [c.lower() for c in cols]
    def first(words):
        for c, l in zip(cols, low):
            if any(w in l for w in words):
                return c
        return None
    return (first(["timestamp", "date", "_ts", "zdate", "time"]),
            first(["address", "number", "jid", "raw_string", "sender", "from", "zaddress", "contact"]),
            first(["text_data", "body", "ztext", "text", "content", "snippet", "data", "title", "url"]))


# Tables worth carving hold user content; tiny lookup tables (jid, chat) only add noise.
_CONTENT = re.compile(r"(message|messages|sms|mms|chat|call|history|visit|note|email|"
                      r"conversation|zwamessage|zmessage|zcallrecord)", re.I)


def _looks_like_content(value):
    """True for real message-like text, not a short fragment or an id."""
    value = (value or "").strip()
    if re.fullmatch(r"<blob \d+ bytes>", value):
        return False
    return len(value) >= 4 and (" " in value or len(value) >= 8) and not value.replace(".", "").isdigit()


def recover(case, db_path, label):
    """Carve deleted rows from the content tables of one database into the deleted-records list."""
    schema = {t: v for t, v in _schema(db_path).items()
              if v[1] >= 6 and (_CONTENT.search(t) or v[1] >= 10)}
    if not schema:
        return
    found = carve_database(db_path, schema)
    kept = 0
    for table, rows in found.items():
        tw, th, tt = _pick(schema[table][0])
        if not tt:
            continue
        for r in rows:
            text = r.get(tt)
            if not isinstance(text, str) or not _looks_like_content(text):   # a number here means misread bytes
                continue
            case.deleted.append(dict(
                when=case_time(r.get(tw)), who=str(r.get(th, "") or "")[:80],
                text=text[:500], table=table, source=label))
            kept += 1
    if kept:
        case.log(f"Deleted records carved from {label}: {kept}")


def case_time(value):
    """Best-effort time: handles Unix seconds, milliseconds, and Apple 2001-epoch values."""
    from .common import iso
    try:
        v = float(value)
    except (TypeError, ValueError):
        return ""
    if v > 1e17:            # Apple nanoseconds
        return iso(v / 1e9 + 978307200)
    if v > 1e12:            # milliseconds
        return iso(v / 1000)
    if 3e8 < v < 1e10:      # Apple seconds (approx 2010-2286) or Unix seconds
        return iso(v + 978307200) if v < 9.5e8 else iso(v)
    return iso(v) if v > 1e8 else ""

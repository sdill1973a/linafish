"""The learner's co-occurrence pairs, on disk (linafish#123).

A large fish's pair table costs over 100 bytes a pair as a ``Counter`` and has to be
written out whole, as JSON, on every save. This store keeps the same table as:

  * a GENERATION FILE: every term once (its position is its 32-bit id), then two sorted
    columns, a packed 64-bit key ``(id_lo << 32) | id_hi`` and a 32-bit count. It is
    written once, never changed, and read through ``mmap``, so it costs the process
    only the pages it touches;
  * a DELTA: the pairs touched since the last fold, in a plain dict, with their
    absolute counts. A save writes the delta to a small file. Past ``fold_limit`` the
    delta is merged into a new generation file by one streaming pass.

Files are never modified in place. A new file is written under a new name and synced,
and only then does the caller record its name (the manifest) in its own JSON with one
atomic replace. A crash before that replace leaves the old manifest and the old files.

Readers never see a half-made fold: everything a lookup needs sits in ONE tuple that
is swapped by a single assignment. One writer at a time; any number of readers.

Standard library only. Little-endian hosts only (``available()`` says so).
"""

import bisect
import heapq
import math
import mmap
import os
import struct
import sys
import zlib
from array import array

__all__ = ["PairFile", "PairFileError", "available"]

_MAGIC_BASE = b"LFPAIRS1"
_MAGIC_DELTA = b"LFDELTA1"
_VERSION = 1
# magic, version, crc32(body), then six uint64 fields (see _write_base / _write_delta)
_HEADER = struct.Struct("<8sII6Q")
_MAX_COUNT = 0xFFFFFFFF
_LOW = 0xFFFFFFFF
_CHUNK = 1 << 20


class PairFileError(Exception):
    """A sidecar file is missing, short, damaged, or disagrees with its manifest."""


def available() -> bool:
    """The on-disk layout is fixed-width little-endian and read in place."""
    return (sys.byteorder == "little" and array("Q").itemsize == 8
            and array("I").itemsize == 4)


def _fault(point: str) -> None:
    """Test hook: called between file writes so a test can die at that point."""


def _pad8(n: int) -> int:
    return (8 - n % 8) % 8


def _fsync_dir(path: str) -> None:
    try:
        fd = os.open(os.path.dirname(path) or ".", os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


class _CrcWriter:
    """Write the body after a blank header, keeping the body's crc as it goes."""

    def __init__(self, path):
        self.f = open(path, "wb")
        self.f.write(b"\0" * _HEADER.size)
        self.crc = 0

    def write(self, data):
        if len(data):
            self.crc = zlib.crc32(data, self.crc)
            self.f.write(data)

    def finish(self, magic, fields):
        self.f.seek(0)
        self.f.write(_HEADER.pack(magic, _VERSION, self.crc & 0xFFFFFFFF, *fields))
        self.f.flush()
        os.fsync(self.f.fileno())
        self.f.close()
        return self.crc & 0xFFFFFFFF


def _read_header(path, magic):
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            raw = f.read(_HEADER.size)
    except OSError as e:
        raise PairFileError(f"{path}: {e}") from e
    if len(raw) < _HEADER.size:
        raise PairFileError(f"{path}: shorter than its header")
    got = _HEADER.unpack(raw)
    if got[0] != magic or got[1] != _VERSION:
        raise PairFileError(f"{path}: not a version-{_VERSION} pair file")
    return size, got[2], got[3:]


class _Base:
    """One generation file, mapped read-only."""

    def __init__(self, path, expect_crc=None):
        size, crc, (n, mass, nterms, tbytes, stamp, saturated) = _read_header(path, _MAGIC_BASE)
        want = _HEADER.size + tbytes + _pad8(tbytes) + 12 * n
        if size != want:
            raise PairFileError(f"{path}: {size} bytes on disk, {want} expected")
        if expect_crc is not None and crc != expect_crc:
            raise PairFileError(f"{path}: not the file the manifest names")
        self.path, self.name = path, os.path.basename(path)
        self.n, self.mass, self.nterms, self.stamp = n, mass, nterms, stamp
        self.saturated, self.crc = saturated, crc
        self.f = open(path, "rb")
        self.mm = mmap.mmap(self.f.fileno(), 0, access=mmap.ACCESS_READ)
        mv = memoryview(self.mm)
        if zlib.crc32(mv[_HEADER.size:]) & 0xFFFFFFFF != crc:
            raise PairFileError(f"{path}: checksum does not match (damaged)")
        k0 = _HEADER.size + tbytes + _pad8(tbytes)
        self.terms_blob = bytes(mv[_HEADER.size:_HEADER.size + tbytes])
        self.key_bytes = mv[k0:k0 + 8 * n]
        self.count_bytes = mv[k0 + 8 * n:k0 + 12 * n]
        self.keys = self.key_bytes.cast("Q")
        self.counts = self.count_bytes.cast("I")

    def terms(self):
        if not self.terms_blob:
            return []
        out = self.terms_blob.decode("utf-8").split("\n")
        if len(out) != self.nterms:
            raise PairFileError(f"{self.path}: term list does not match its header")
        return out


class PairFile:
    """The pair table. Reads like a mapping from a sorted token pair to its count."""

    def __init__(self, prefix, fold_limit=200_000, hard_limit=1_000_000):
        self.prefix = os.path.abspath(prefix)
        self.fold_limit = fold_limit        # checkpoint() folds past this many delta pairs
        self.hard_limit = hard_limit        # a feeder folds between documents past this
        self._terms = []
        self._ids = {}
        self._base = None
        self._snap = (array("Q"), array("I"), 0, {})     # keys, counts, rows, delta
        self.n = 0
        self.mass = 0
        self.saturated = 0
        self._dirty = False
        self._delta_name = None
        self._delta_crc = None
        self._delta_seq = 0
        self._committed = set()             # file names the caller's manifest may still name
        self._last = (None, None)           # (base, delta) of the last manifest handed out

    # ---- construction -------------------------------------------------------------

    @classmethod
    def create(cls, prefix, pairs=None, fold_limit=200_000, stamp=0):
        """A new table, optionally filled from ``((a, b), count)`` items."""
        s = cls(prefix, fold_limit=fold_limit)
        os.makedirs(os.path.dirname(s.prefix) or ".", exist_ok=True)
        s.fold(stamp)                       # generation file for the empty table
        if pairs is not None:
            for (a, b), c in pairs:
                s.incr(a, b, c)
                if len(s._snap[3]) >= fold_limit:
                    s.fold(stamp)
            if s._snap[3]:
                s.fold(stamp)
        return s

    @classmethod
    def open(cls, prefix, manifest, fold_limit=200_000):
        """Open the table a manifest describes. Raises PairFileError unless it is whole."""
        s = cls(prefix, fold_limit=fold_limit)
        try:
            base_name, delta_name = manifest["base"], manifest.get("delta")
            want_n, want_mass = int(manifest["n"]), int(manifest["mass"])
            base_crc, delta_crc = manifest.get("base_crc"), manifest.get("delta_crc")
        except (KeyError, TypeError, ValueError) as e:
            raise PairFileError(f"{prefix}: unreadable manifest ({e})") from e
        d = os.path.dirname(s.prefix)
        s._attach(_Base(os.path.join(d, os.path.basename(base_name)), base_crc))
        if delta_name:
            s._read_delta(os.path.join(d, os.path.basename(delta_name)), delta_crc)
        if s.n != want_n or s.mass != want_mass:
            raise PairFileError(
                f"{prefix}: sidecar holds {s.n} pairs (mass {s.mass}); "
                f"the manifest says {want_n} (mass {want_mass})")
        s._last = (s._base.name, s._delta_name)
        s._committed = {x for x in (s._base.name, s._delta_name,
                                    manifest.get("prev_base"), manifest.get("prev_delta")) if x}
        return s

    @classmethod
    def recover(cls, prefix, fold_limit=200_000):
        """No manifest: the newest generation that is whole, with its newest whole delta.

        Returns ``(store, stamp)`` or None. ``stamp`` is the number the writer passed at
        that save (the learner's document count), so the caller can tell how old it is.
        """
        prefix = os.path.abspath(prefix)
        d, stem = os.path.dirname(prefix), os.path.basename(prefix)
        try:
            names = os.listdir(d)
        except OSError:
            return None
        bases = sorted((x for x in names if x.startswith(stem + ".pairs-")
                        and not x.endswith(".tmp")), reverse=True)
        for b in bases:
            gen = b[len(stem) + 7:]
            deltas = sorted((x for x in names if x.startswith(f"{stem}.delta-{gen}-")
                             and not x.endswith(".tmp")), reverse=True)
            for dn in deltas + [None]:
                s = cls(prefix, fold_limit=fold_limit)
                try:
                    s._attach(_Base(os.path.join(d, b)))
                    stamp = s._base.stamp
                    if dn:
                        stamp = s._read_delta(os.path.join(d, dn), None)
                except PairFileError:
                    continue
                s._last = (s._base.name, s._delta_name)
                s._committed = {x for x in s._last if x}
                return s, stamp
        return None

    def _attach(self, base):
        self._base = base
        self._terms = base.terms()
        self._ids = {t: i for i, t in enumerate(self._terms)}
        self._snap = (base.keys, base.counts, base.n, {})
        self.n, self.mass, self.saturated = base.n, base.mass, base.saturated
        self._dirty = False
        self._delta_name = self._delta_crc = None

    # ---- names --------------------------------------------------------------------

    def _gen_of(self, name):
        try:
            return int(name.rsplit(".pairs-", 1)[1][:6])
        except (IndexError, ValueError):
            return 0

    def _next_gen(self):
        d, stem = os.path.dirname(self.prefix), os.path.basename(self.prefix)
        top = self._gen_of(self._base.name) if self._base else 0
        try:
            for x in os.listdir(d):
                if x.startswith(stem + ".pairs-"):
                    top = max(top, self._gen_of(x))
        except OSError:
            pass
        return top + 1

    # ---- terms and keys -----------------------------------------------------------

    def _intern(self, term):
        if not isinstance(term, str) or "\n" in term:
            raise ValueError(f"not a storable term: {term!r}")
        i = len(self._terms)
        if i >= 1 << 31:
            raise ValueError("term table is full")
        self._terms.append(term)
        self._ids[term] = i
        return i

    def _pk(self, key):
        """Packed key for a lookup, or None when the pair cannot be present."""
        if isinstance(key, str):
            parts = key.split("|")
            if len(parts) != 2:
                return None
            a, b = parts
        else:
            try:
                a, b = key
            except (TypeError, ValueError):
                return None
        if a > b:
            a, b = b, a
        ids = self._ids
        ia = ids.get(a)
        if ia is None:
            return None
        ib = ids.get(b)
        if ib is None:
            return None
        return (ia << 32) | ib

    # ---- reads (any thread) ---------------------------------------------------------

    def get(self, key, default=0):
        pk = self._pk(key)
        if pk is None:
            return default
        keys, counts, nb, delta = self._snap           # ONE read: a whole, consistent view
        v = delta.get(pk)
        if v is not None:
            return v
        i = bisect.bisect_left(keys, pk, 0, nb)
        if i < nb and keys[i] == pk:
            return counts[i]
        return default

    def __getitem__(self, key):
        return self.get(key, 0)

    def __contains__(self, key):
        return self.get(key, None) is not None

    def __len__(self):
        return self.n

    def __bool__(self):
        return self.n > 0

    @property
    def delta_len(self):
        return len(self._snap[3])

    def _rows(self):
        """(packed key, count) for every pair, once. Base rows in key order, then the delta."""
        keys, counts, nb, delta = self._snap
        if delta:
            live = list(delta.items())
            for i in range(nb):
                pk = keys[i]
                if pk not in delta:
                    yield pk, counts[i]
            yield from live
        else:
            for i in range(nb):
                yield keys[i], counts[i]

    def items(self):
        terms = self._terms
        for pk, c in self._rows():
            yield (terms[pk >> 32], terms[pk & _LOW]), c

    def __iter__(self):
        for k, _ in self.items():
            yield k

    def keys(self):
        return iter(self)

    def values(self):
        for _, c in self._rows():
            yield c

    def top_by_contribution(self, k, token_counts, total_tokens, pair_mass):
        """The ``k`` pairs with the largest ``p_joint * PMI``: the save valve's criterion.

        Equal contributions are ordered by the token pair, so the answer depends on the
        table alone and never on the order the pairs arrived in.
        """
        if k <= 0 or not self.n:
            return []
        terms = self._terms
        total_tokens = total_tokens or 1
        pair_mass = pair_mass or 1
        p = [token_counts.get(t, 0) / total_tokens for t in terms]
        log2 = math.log2

        def contribution(pk, joint):
            p_j = joint / pair_mass
            p1 = p[pk >> 32]
            p2 = p[pk & _LOW]
            if p_j <= 0 or p1 <= 0 or p2 <= 0:
                return 0.0
            return p_j * log2(p_j / (p1 * p2))

        scores = array("d", (contribution(pk, c) for pk, c in self._rows()))
        if k >= len(scores):
            floor = float("-inf")
        else:
            floor = heapq.nlargest(k, scores)[-1]
        above, ties = [], []
        for i, (pk, c) in enumerate(self._rows()):
            x = scores[i]
            if x > floor:
                above.append((-x, (terms[pk >> 32], terms[pk & _LOW]), c))
            elif x == floor:
                ties.append(((terms[pk >> 32], terms[pk & _LOW]), c))
        above.sort()
        out = [(key, c) for _, key, c in above]
        if len(out) < k and ties:
            ties.sort()
            out.extend(ties[:k - len(out)])
        return out

    # ---- writes (one thread) --------------------------------------------------------

    def incr(self, a, b, k=1):
        """Add ``k`` to the count of the pair (a, b)."""
        if a > b:
            a, b = b, a
        ids = self._ids
        ia = ids.get(a)
        if ia is None:
            ia = self._intern(a)
        ib = ids.get(b)
        if ib is None:
            ib = self._intern(b)
        pk = (ia << 32) | ib
        keys, counts, nb, delta = self._snap
        v = delta.get(pk)
        if v is None:
            i = bisect.bisect_left(keys, pk, 0, nb)
            if i < nb and keys[i] == pk:
                v = counts[i]
            else:
                v = 0
                self.n += 1
        delta[pk] = v + k
        self.mass += k
        self._dirty = True

    def fold(self, stamp=0):
        """Merge the delta into a new generation file and switch to it."""
        keys, counts, nb, delta = self._snap
        old = self._base
        ks = sorted(delta)
        pos = []
        lo = 0
        for pk in ks:
            lo = bisect.bisect_left(keys, pk, lo, nb)
            pos.append(lo)
        mass, saturated = self.mass, self.saturated
        vals = []
        for pk, p in zip(ks, pos):
            c = delta[pk]
            if c > _MAX_COUNT:
                mass -= c - _MAX_COUNT
                if not (p < nb and keys[p] == pk and counts[p] == _MAX_COUNT):
                    saturated += 1
                c = _MAX_COUNT
            vals.append(c)

        final = "%s.pairs-%06d" % (self.prefix, self._next_gen())
        tmp = final + ".tmp"
        w = _CrcWriter(tmp)
        try:
            blob = "\n".join(self._terms).encode("utf-8")
            nterms = len(self._terms)
            w.write(blob)
            w.write(b"\0" * _pad8(len(blob)))
            kb = old.key_bytes if old else b""
            cb = old.count_bytes if old else b""
            for col, width, new in ((kb, 8, array("Q", ks)), (cb, 4, array("I", vals))):
                prev = 0
                for j, p in enumerate(pos):
                    if p > prev:
                        w.write(col[prev * width:p * width])
                    w.write(new[j:j + 1].tobytes())
                    prev = p + 1 if (p < nb and keys[p] == ks[j]) else p
                if prev < nb:
                    w.write(col[prev * width:])
            w.finish(_MAGIC_BASE, (self.n, mass, nterms, len(blob), stamp, saturated))
        except BaseException:
            try:
                w.f.close()
                os.unlink(tmp)
            except OSError:
                pass
            raise
        _fault("base_tmp_written")
        os.rename(tmp, final)
        _fsync_dir(final)
        _fault("base_written")

        base = _Base(final)
        if base.n != self.n or base.mass != mass:
            raise PairFileError(f"{final}: fold wrote {base.n} pairs, {self.n} expected")
        self._base = base
        self.mass, self.saturated = mass, saturated
        self._snap = (base.keys, base.counts, base.n, {})   # the switch: one assignment
        self._dirty = False
        self._delta_name = self._delta_crc = None
        if old is not None and old.name not in self._committed:
            self._unlink(old.name)          # an intermediate generation nothing names

    def _write_delta(self, stamp):
        delta = self._snap[3]
        self._delta_seq += 1
        gen = self._gen_of(self._base.name)
        final = "%s.delta-%06d-%06d" % (self.prefix, gen, self._delta_seq)
        while os.path.exists(final):
            self._delta_seq += 1
            final = "%s.delta-%06d-%06d" % (self.prefix, gen, self._delta_seq)
        tmp = final + ".tmp"
        w = _CrcWriter(tmp)
        try:
            blob = "\n".join(self._terms[self._base.nterms:]).encode("utf-8")
            w.write(blob)
            w.write(b"\0" * _pad8(len(blob)))
            ks = sorted(delta)
            w.write(array("Q", ks).tobytes())
            w.write(array("Q", (delta[k] for k in ks)).tobytes())
            crc = w.finish(_MAGIC_DELTA, (len(ks), len(self._terms), len(blob), stamp,
                                          self.n, self.mass))
        except BaseException:
            try:
                w.f.close()
                os.unlink(tmp)
            except OSError:
                pass
            raise
        os.rename(tmp, final)
        _fsync_dir(final)
        _fault("delta_written")
        self._delta_name, self._delta_crc = os.path.basename(final), crc
        self._dirty = False

    def _read_delta(self, path, expect_crc):
        size, crc, (nd, nterms_total, tbytes, stamp, total_n, total_mass) = \
            _read_header(path, _MAGIC_DELTA)
        want = _HEADER.size + tbytes + _pad8(tbytes) + 16 * nd
        if size != want:
            raise PairFileError(f"{path}: {size} bytes on disk, {want} expected")
        if expect_crc is not None and crc != expect_crc:
            raise PairFileError(f"{path}: not the file the manifest names")
        with open(path, "rb") as f:
            f.seek(_HEADER.size)
            body = f.read()
        if zlib.crc32(body) & 0xFFFFFFFF != crc:
            raise PairFileError(f"{path}: checksum does not match (damaged)")
        new_terms = body[:tbytes].decode("utf-8").split("\n") if tbytes else []
        if len(self._terms) + len(new_terms) != nterms_total:
            raise PairFileError(f"{path}: does not belong to {self._base.name}")
        for t in new_terms:
            self._intern(t)
        k0 = tbytes + _pad8(tbytes)
        ks, cs = array("Q"), array("Q")
        ks.frombytes(body[k0:k0 + 8 * nd])
        cs.frombytes(body[k0 + 8 * nd:k0 + 16 * nd])
        base = self._base
        self._snap = (base.keys, base.counts, base.n, dict(zip(ks, cs)))
        self.n, self.mass = total_n, total_mass
        self._delta_name, self._delta_crc = os.path.basename(path), crc
        try:
            self._delta_seq = max(self._delta_seq, int(path.rsplit("-", 1)[1]))
        except (IndexError, ValueError):
            pass
        self._dirty = False
        return stamp

    def checkpoint(self, stamp=0):
        """Make the current table durable and return the manifest that names it.

        Nothing an earlier manifest names is touched. The caller commits by writing the
        manifest into its own file atomically, then calls ``sweep(manifest)``.
        """
        if self._base is None:
            self.fold(stamp)
        delta = self._snap[3]
        if delta and len(delta) >= self.fold_limit:
            self.fold(stamp)
        elif delta and (self._dirty or self._delta_name is None):
            self._write_delta(stamp)
        prev_base, prev_delta = self._last
        man = {
            "version": _VERSION,
            "base": self._base.name, "base_crc": self._base.crc,
            "delta": self._delta_name, "delta_crc": self._delta_crc,
            "n": self.n, "mass": self.mass,
            "prev_base": prev_base, "prev_delta": prev_delta,
            "stamp": stamp,
        }
        self._committed |= {x for x in (man["base"], man["delta"]) if x}
        self._last = (man["base"], man["delta"])
        return man

    def _unlink(self, name):
        try:
            os.unlink(os.path.join(os.path.dirname(self.prefix), name))
        except OSError:
            pass                            # e.g. still mapped by another process

    def sweep(self, manifest):
        """After the manifest is committed: remove sidecar files it does not name."""
        keep = {x for x in (manifest.get("base"), manifest.get("delta"),
                            manifest.get("prev_base"), manifest.get("prev_delta")) if x}
        d, stem = os.path.dirname(self.prefix), os.path.basename(self.prefix)
        try:
            names = os.listdir(d)
        except OSError:
            return
        for x in names:
            if (x.startswith(stem + ".pairs-") or x.startswith(stem + ".delta-")) \
                    and x not in keep:
                self._unlink(x)
        self._committed = keep

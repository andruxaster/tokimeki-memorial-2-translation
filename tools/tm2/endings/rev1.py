"""Audit the published TM2 EN Disc 1 patch, or rebuild its endings from a clean Rev 1 BIN."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ending_modules as E
from cdsector import build_mode2_form1

RAW, SECTOR, HEAD = 2352, 2048, 24
SIZE = 692447616
MD5 = 'bdb4628430b087b84f1a94e523ee7206'
SHA1 = 'a29b680028c50983762f001f709b3ea8b3413751'
CRC = 0xfb3550c1
BASE = '8670952d763b9db28aeddb10f9fb127d03ff359a3f7c25d18969716fe609b773'
TABLE = 'd8e09b8cb8541767e2732e2c7fc14ebd2e0bdddb0ccb9acbbe37c21bd6842b78'
SIG = b'PPF30\x02'
MARKS = re.compile(r'\{[^}]+\}')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


RU_BIN = ('4afa78f862f4065c35f67489230d13c7', 'cf12488a80ef5985f2543727ce4bda723cfa3690', 0x0884486e)
RU_PATCH = '3d33c3cb362728f660d18f3353f8083944b3125d987e5d83710a48b4b0c0fecc'
PLAIN = '6e59af358f938d19fc8cb560cdd3f223d4a96126b027a8547eef441be28e2e39'


def check_disc(f, expected=(MD5, SHA1, CRC)):
    n = f.seek(0, 2)
    require(n == SIZE, f'Wrong BIN size {n}, expected {SIZE} (Japan Disc 1 Rev 1)')
    f.seek(0)
    md, sh, crc = hashlib.md5(), hashlib.sha1(), 0
    for block in iter(lambda: f.read(1 << 20), b''):
        md.update(block)
        sh.update(block)
        crc = zlib.crc32(block, crc)
    print(f'BIN MD5 {md.hexdigest()}  SHA1 {sh.hexdigest()}  CRC32 {crc:08X}')
    require((md.hexdigest(), sh.hexdigest(), crc) == expected,
            f'Wrong input BIN. Expected MD5 {expected[0]}.')


def parse(ppf, length=SIZE):
    require(len(ppf) >= 60 and ppf[:6] == SIG and ppf[56:60] == bytes(4),
            'Expected project PPF3 BIN format without block check, undo or trailer')
    records = collections.defaultdict(list)
    i, end = 60, 0
    while i < len(ppf):
        require(i + 9 <= len(ppf), 'Short PPF record')
        off, n = struct.unpack_from('<QB', ppf, i)
        i += 9
        require(n and end <= off and off + n <= length and i + n <= len(ppf),
                f'Invalid or overlapping PPF record at {off}')
        end = off + n
        while off < end:
            lba, k = divmod(off, RAW)
            require(k >= HEAD, f'Unexpected header write at sector {lba}')
            take = min(end - off, RAW - k)
            records[lba].append((k, ppf[i:i + take]))
            i += take
            off += take
    require(records, 'Empty PPF')
    return records


def patched(sec, edits):
    out = bytearray(sec)
    for k, data in edits:
        out[k:k + len(data)] = data
    return bytes(out)


def corrected(sec):
    out = bytearray(sec)
    build_mode2_form1(out)
    return bytes(out)


class Disc:
    """Expose absolute user-data offsets to the ending module parser."""
    def __init__(self, f):
        self.f = f

    def __len__(self):
        return SIZE // RAW * SECTOR

    def raw(self, lba):
        self.f.seek(lba * RAW)
        s = self.f.read(RAW)
        require(len(s) == RAW, f'Short sector {lba}')
        return s

    def __getitem__(self, sl):
        lo, hi = sl.start, sl.stop
        require(0 <= lo <= hi <= len(self) and sl.step is None, 'Invalid user data range')
        buf = bytearray()
        for lba in range(lo // SECTOR, (hi + SECTOR - 1) // SECTOR):
            buf.extend(self.raw(lba)[HEAD:HEAD + SECTOR])
        return bytes(buf[lo % SECTOR:lo % SECTOR + hi - lo])


class ModuleSource(Disc):
    """Recover only the 13 ending regions of the known RU image in memory."""
    def __init__(self, f, repo, table):
        super().__init__(f)
        self.restored = {}
        rp = (repo / 'patches/ru/TM2_RU_disc1.ppf').read_bytes()
        idx = (repo / 'work/plain_index.json').read_bytes().replace(b'\r\n', b'\n')
        require(sha(rp) == RU_PATCH and sha(idx) == PLAIN, 'RU patch or index checksum mismatch')
        edits = parse(rp)
        for lba, changes in edits.items():
            src = self.raw(lba)
            require(patched(src, changes) == src and corrected(src) == src,
                    f'RU verification failed at sector {lba}')
        fields = collections.defaultdict(list)
        for jp, occ in json.loads(idx)['occ'].items():
            for d, off, cap in occ:
                if d == '1':
                    fields[536 + off // SECTOR].append((off % SECTOR, jp.encode('cp932'), cap))
        for mod, spec in zip(E.find(self), table['modules'], strict=True):
            lba = mod.sector
            require(lba == spec['lba'] and lba in edits and
                    not any(lba + n in edits for n in range(1, mod.size // SECTOR)),
                    f'Unexpected RU module edits at LBA {lba}')
            src = self.raw(lba)
            tmp = bytearray(src)
            for k, jb, cap in fields[lba]:
                width = max(len(jb), cap) + 1
                require(k + width <= SECTOR, 'Invalid field boundary')
                tmp[HEAD+k:HEAD+k+width] = jb.ljust(width, b'\0')
            orig = corrected(tmp)
            require(patched(orig, edits[lba]) == src, f'RU reapplication failed at {lba}')
            self.restored[lba] = orig
        print('RU source verified. Restored only the ending regions in memory.')

    def raw(self, lba):
        return self.restored[lba] if lba in self.restored else super().raw(lba)


def load_table():
    raw = Path(__file__).with_name('en.json').read_bytes().replace(b'\r\n', b'\n')
    require(sha(raw) == TABLE, 'Translation table checksum mismatch')
    return json.loads(raw)


def audit(records, table):
    """No clean BIN needed. Use known module starts and first dialogue offsets."""
    total = 0
    for m in table['modules']:
        start = m['lba']
        first = min(a for a, _, _ in m['entries'])
        high = max((k + len(b) - HEAD - 1 for k, b in records[start]
                    if k < HEAD + SECTOR), default=-1)
        require(0 <= high < first, f'Unexpected modification at {start}')
        # A maximum-size window may reach the next module. Stop at its start.
        stop = min([x['lba'] for x in table['modules'] if x['lba'] > start] + [start + E.MAX_SECTORS])
        require(not any(l in records for l in range(start + 1, stop)),
                f'Unexpected edits after first sector of {m["key"]}')
        n = len(m['entries'])
        total += n
        print(f'{m["key"]} LBA {start}  last edit +{high}  first dialogue +{first}  untouched {n}/{n}')
    print(f'Base patch leaves {total} dialogue entries untouched in {len(table["modules"])} modules.')


def translations(wb, spec):
    require(wb['key'] == spec['key'], f'Unexpected resource {wb["key"]}')
    loc = {a: (digest, en) for a, digest, en in spec['entries']}
    require(len(loc) == len(spec['entries']) == len(wb['messages']), 'Message count mismatch')
    result = {}
    for msg in wb['messages']:
        lines = msg['lines']
        a = lines[0]['at'] // 32
        digest, en = loc.pop(a)
        ja = '\n'.join(x['ja'] for x in lines)
        require(digest == sha(ja.encode()), f'Source text mismatch {wb["key"]} / {a}')
        tags, original = MARKS.findall(en), MARKS.findall(ja)
        if 'NARRATION' in wb['key']:
            tags, original = sorted(tags), sorted(original)
        require(tags == original, f'Control code mismatch at {a}')
        for i, (line, val) in enumerate(zip(lines, en.split('\n'), strict=True)):
            require(val.strip() and line['at'] == 32 * a + i, f'Bad line at {a}')
            result[str(line['at'])] = val
    return result


def verify_dialogue(mod, out, tl):
    for s in mod.dialogue:
        lines, seps = E.split_lines(E.decode(s.raw[3:]))
        values = [tl[str(mod.at(s, i))] for i in range(len(lines))]
        target = s.raw[:3] + E.encode(E.join_lines(values, seps)) + b'\0'
        require(E.cells(target[3:-1]) <= 20, 'Dialogue width overflow')
        for r in s.refs:
            p = struct.unpack_from('<I', out, r)[0] - E.RAM
            require(0 <= p < len(out) and out[p:p + len(target)] == target,
                    f'Wrong translated dialogue pointer in {mod.key} at {r:x}')


def from_clean_bin(path):
    """Read the unmodified image before any in-place name or script patches."""
    require(__debug__, 'Run without -O. Parser assertions are required.')
    with open(path, 'rb') as f:
        check_disc(f)
        return build_modules(Disc(f), load_table())


def build_modules(disc, table, mips=False):
    mods = E.find(disc)
    require(len(mods) == 13, f'Expected 13 ending modules, found {len(mods)}')
    narr = translations(E.narration_workbook(mods, '1'), table['narration'])
    blocks = {}
    for mod, spec in zip(mods, table['modules'], strict=True):
        require(mod.sector == spec['lba'] and mod.size == len(mod.m)
                and 0 < mod.size <= 40 * SECTOR and mod.size % SECTOR == 0,
                f'Bad module boundaries for {mod.key}')
        tl = translations(mod.workbook('1'), spec)
        report = []
        out = mod.rebuild(tl, narr, table['ui'], report)
        require(not report, '\n'.join(report))
        require(out != mod.m and len(out) == mod.size, f'Rebuild failed for {mod.key}')
        E.verify(mod, out)
        verify_dialogue(mod, out, tl)
        if mips:
            import mips_check
            mips_check.verify(mod, out)
        for k in range(0, mod.size, SECTOR):
            lba = mod.sector + k // SECTOR
            require(lba not in blocks, 'Overlapping modules')
            blocks[lba] = out[k:k + SECTOR]
        print(f'{mod.key} OK, {len(mod.dialogue)} dialogue entries, {len(mod.units)} narration units')
    return blocks


def assemble(disc, records, blocks):
    """Cover both clean and old EN bytes so one PPF can also update the published EN."""
    desc = b'Tokimeki Memorial 2 EN D1 Rev 1 endings TEST'
    patch = bytearray(SIG + desc.ljust(50) + bytes(4))
    targets = {}
    for lba in sorted(records.keys() | blocks.keys()):
        src = disc.raw(lba)
        require(src[15] == 2 and src[16:20] == src[20:24] and not src[18] & 32,
                f'Expected MODE2 Form 1 sector {lba}')
        old = patched(src, records.get(lba, ()))
        require(corrected(old) == old, f'Base patch EDC/ECC mismatch at LBA {lba}')
        dst = old
        if lba in blocks:
            require(len(blocks[lba]) == SECTOR, 'Invalid module sector')
            dst = corrected(src[:HEAD] + blocks[lba] + src[HEAD + SECTOR:])
        if dst == src == old:
            continue
        targets[lba] = dst
        i = HEAD
        while i < RAW:
            if src[i] == dst[i] == old[i]:
                i += 1
                continue
            j = i + 1
            while j < RAW and j - i < 255 and (src[j] != dst[j] or old[j] != dst[j]):
                j += 1
            patch += struct.pack('<QB', lba * RAW + i, j - i) + dst[i:j]
            i = j
    result = parse(patch)
    require(result.keys() == targets.keys(), 'Unexpected output sector set')
    for lba, dst in targets.items():
        require(patched(disc.raw(lba), result[lba]) == dst, f'PPF readback failed at {lba}')
    return bytes(patch)


def full_patch(disc, base, blocks):
    # The published EN patch stays exactly the same outside these modules.
    # In particular, never diff unrelated RU image bytes against EN.
    inner = {l: v for l, v in base.items() if l in blocks}
    diff = assemble(disc, inner, blocks)
    replacement = parse(diff)
    result = bytearray(diff[:60])
    for lba in sorted((base.keys() - blocks.keys()) | replacement.keys()):
        changes = replacement[lba] if lba in blocks else base[lba]
        for k, b in changes:
            result += struct.pack('<QB', lba * RAW + k, len(b)) + b
    final = parse(result)
    external = lambda rec: {l: v for l, v in rec.items() if l not in blocks}
    require(external(final) == external(base), 'Unexpected change outside endings')
    for lba, payload in blocks.items():
        src = disc.raw(lba)
        got = patched(src, final.get(lba, ()))
        old_en = patched(src, base.get(lba, ()))
        require(patched(old_en, final.get(lba, ())) == got, f'Old EN update mismatch at {lba}')
        require(got[HEAD:HEAD + SECTOR] == payload and corrected(got) == got,
                f'Final patch check failed at sector {lba}')
    print(f'Verified {len(blocks)} ending sectors and {len(external(base))} unchanged EN patch sectors.')
    return bytes(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ppf', type=Path, help='original EN PPF from commit 76c7d96, before the ending fix')
    parser.add_argument('--bin', type=Path, help='clean Japanese Disc 1 Rev 1 BIN')
    parser.add_argument('--out', type=Path, help='new full PPF for the clean BIN')
    parser.add_argument('--ru-repo', type=Path, help='only for the known RU BIN, path to the project root')
    parser.add_argument('--mips', action='store_true', help='run 780 optional interpreter tests (requires unicorn)')
    args = parser.parse_args()
    require(__debug__, 'Run without -O. Parser assertions are required.')
    raw = args.ppf.read_bytes()
    require(sha(raw) == BASE, f'Wrong base patch SHA256 {sha(raw)}')
    base = parse(raw)
    table = load_table()
    audit(base, table)
    if args.bin is None:
        require(not (args.out or args.ru_repo or args.mips), 'Build options require --bin')
        return
    with args.bin.open('rb') as f:
        if args.ru_repo:
            check_disc(f, RU_BIN)
            disc = ModuleSource(f, args.ru_repo, table)
        else:
            check_disc(f)
            disc = Disc(f)
        patch = full_patch(disc, base, build_modules(disc, table, args.mips))
    print(f'Rebuilt PPF SHA256 {sha(patch)} ({len(patch)} bytes)')
    if args.out:
        require(args.out.suffix.lower() == '.ppf', 'Use a new .ppf output filename')
        with args.out.open('xb') as f:
            f.write(patch)
        require(args.out.read_bytes() == patch, 'Disk write verification failed')
        print('Saved', args.out)
    else:
        print('Dry run. Supply --out to save the patch.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, AssertionError, OSError, IndexError, ImportError, struct.error) as exc:
        sys.exit(f'FAILED: {type(exc).__name__} {exc}')

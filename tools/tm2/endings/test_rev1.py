"""Offline regression tests. No game files needed."""
import io
import struct
import unittest

import rev1 as R
import tm2_font as font

E = R.E
S = R.SECTOR


def sector(data):
    head = bytes(15) + b'\x02' + b'\0\0\x08\0' * 2
    return R.corrected(head + data + bytes(280))


def fake_module():
    m = bytearray(S * 2)
    # A toy overlay with one speaker, one dialogue pointer and a conditional.
    struct.pack_into('<7I', m, 128, 0x3c04800c, 0x24900800, 0x3c05800c,
                     0x24b40a00, 0x24020066, 0x2402007a, 0x24020067)
    struct.pack_into('<II', m, 512, E.RAM + 1024, E.RAM + 1100)
    m[1024:1034] = b'n01' + 'テスト'.encode('cp932') + b'\0'
    m[1100:1105] = '名前'.encode('cp932') + b'\0'
    m[2048:2058] = b'\x66\x00\x7a\x06\x00' + '明日'.encode('cp932') + b'\0'
    struct.pack_into('<I', m, 2560, E.RAM + 800)
    return bytes(m)


class TestKit(unittest.TestCase):
    def test_tables(self):
        table = R.load_table()
        self.assertEqual(len(table['modules']), 13)
        entries = [e for m in table['modules'] for e in m['entries']]
        self.assertEqual(len(entries), 500)
        self.assertEqual(sum(len(s.splitlines()) for _, _, s in entries), 1093)
        for _, _, s in entries:
            raw = E.encode(s)
            self.assertLessEqual(E.cells(raw), 20)
            self.assertEqual(R.MARKS.findall(s), R.MARKS.findall(E.decode(raw)))
        self.assertEqual(len(table['narration']['entries']), 252)
        for _, _, s in table['narration']['entries']:
            for line in E.wrap(s, 18).splitlines():
                self.assertLessEqual(E._width(line), 18)
        for name in table['ui'].values():
            if name != '{none}':
                self.assertNotIn(b'\0', E.encode(name))

    def test_font(self):
        self.assertEqual(len(font.SYMBOLS), 77)
        for a in font.SYMBOLS:
            for b in font.SYMBOLS:
                code = int.from_bytes(font.pair_code(a, b), 'big')
                self.assertEqual(font.decode_pair(code), (a, b))

    def test_ppf(self):
        hdr = R.SIG + bytes(54)
        rec = struct.pack('<QB', 25, 2) + b'ok'
        self.assertEqual(R.parse(hdr + rec)[0], [(25, b'ok')])
        for bad in [hdr, hdr + rec[:-1], hdr + rec * 2, hdr + rec[:5],
                    hdr + struct.pack('<QB', 15, 2) + b'zz',
                    hdr + struct.pack('<QB', R.SIZE, 2) + b'zz',
                    hdr + struct.pack('<QB', 25, 0), b'bad' + hdr[3:] + rec]:
            with self.assertRaises(ValueError):
                R.parse(bad)

    def test_wrong_image(self):
        with self.assertRaises(ValueError):
            R.check_disc(io.BytesIO(b'not a disc'))

    def test_rebuild(self):
        # Sparse test surface in memory. All module contents here are invented.
        data = bytearray(700 * S)
        data[24 * S:24 * S + 8] = b'PS-X EXE'
        struct.pack_into('<13I', data, 24 * S + 64, *([2 * S] * 13))
        for i in range(13):
            addr = 560 + 2 * i
            struct.pack_into('<II', data, 541 * S + i * 8, 0xc0000, addr)
            data[addr * S:(addr + 2) * S] = fake_module()
        mods = E.find(data)
        self.assertEqual(len(mods), 13)
        nav = E.narration_workbook(mods, '1')
        table = {'modules': [{'key': m.key, 'lba': m.sector,
                              'entries': [[1024, R.sha('テスト'.encode()), 'Hi!']]} for m in mods],
                 'narration': {'key': nav['key'], 'entries':
                               [[mods[0].units[0].id, R.sha('明日'.encode()), 'Tomorrow']]},
                 'ui': {E.ui_id('名前'): 'Name'}}
        raw = b''.join(sector(data[o:o + S]) if 560 <= o // S < 586 or o == S
                       else bytes(24) + data[o:o + S] + bytes(280)
                       for o in range(0, len(data), S))
        disc = R.Disc(io.BytesIO(raw))
        self.assertEqual(disc[559*S+2000:561*S+100], data[559*S+2000:561*S+100])
        blocks = R.build_modules(disc, table)
        self.assertEqual(len(blocks), 26)
        base = {1: [(24, b'A' * 24)],
                560: [(24, sector(b'B' * S)[24:])]}
        patch = R.full_patch(disc, base, blocks)
        new = R.parse(patch)
        self.assertEqual(new[1], base[1])
        self.assertEqual(R.patched(sector(b'B' * S), new[560]), sector(blocks[560]))
        for lba, expected in blocks.items():
            s = R.patched(disc.raw(lba), new.get(lba, []))
            self.assertEqual(s, sector(expected))
        self.assertIn(E.encode('Tomorrow'), blocks[561])
        table['modules'][0]['entries'][0][1] = 'bad'
        with self.assertRaisesRegex(ValueError, 'Source text mismatch'):
            R.build_modules(disc, table)
        table['modules'][0]['lba'] += 1
        with self.assertRaisesRegex(ValueError, 'Bad module boundaries'):
            R.build_modules(disc, table)
        with self.assertRaisesRegex(ValueError, 'EDC/ECC'):
            R.assemble(disc, {1: [(24, b'BAD')]}, blocks)


if __name__ == '__main__':
    unittest.main()

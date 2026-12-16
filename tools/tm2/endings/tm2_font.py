"""Match the EN glyph lookup in andruxaster's Disc 1 PPF."""
import string

SYMBOLS = " " + string.ascii_letters + string.digits + ".,!?-:…\"()«»'/"
N = len(SYMBOLS)
INDEX = {ch: i for i, ch in enumerate(SYMBOLS)}

def pair_code(left, right):
    hi, lo = divmod(INDEX[left] * N + INDEX[right], 192)
    return bytes((0xA0 + hi, 0x40 + lo))

def decode_pair(code):
    lead, trail = divmod(code, 256)
    n = (lead - 0xA0) * 192 + trail - 0x40
    if lead >= 0xA0 and trail >= 0x40 and 0 <= n < N * N:
        return SYMBOLS[n // N], SYMBOLS[n % N]
    return None

def is_supported(ch):
    return ch in INDEX

def wide(ch):
    if '!' <= ch <= '~':
        ch = chr(ord(ch) + 0xFEE0)
    b = ch.encode('cp932')
    if len(b) != 2 or b[0] < 128 or decode_pair(int.from_bytes(b, 'big')):
        raise ValueError(f'Unsupported full-width character {ch!r}')
    return b

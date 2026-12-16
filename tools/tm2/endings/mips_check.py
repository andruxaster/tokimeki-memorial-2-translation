"""Optional MIPS check adapted from jonny-anime/tools/verify_endings.py (Unlicense)."""
import random, struct
import ending_modules as E
from unicorn import Uc, UC_ARCH_MIPS, UC_MODE_MIPS32, UC_MODE_LITTLE_ENDIAN, UC_HOOK_CODE
from unicorn.mips_const import *

STRCPY, STRLEN = 0x8005A074, 0x8005A0C4


def run_interp(m, results, inserts):
    """Run the module's own narration interpreter. results: {n: value} for
    condition functions; inserts: {n: bytes} strings returned by pointer."""
    w = E._words(m)
    i = next(k for k, x in enumerate(w) if x == 0x24020066 and 0x2402007A in w[k:k + 40])
    while (w[i] & 0xFFFF8000) != 0x27BD8000:
        i -= 1
    entry = E.RAM + i * 4
    it = E.find_interpreter(m)
    uc = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 + UC_MODE_LITTLE_ENDIAN)
    uc.mem_map(0, 0x200000)                  # KSEG0 is the low 2 MB
    P = lambda a: a & 0x1FFFFFFF
    uc.mem_write(P(0x800C0000), bytes(m))
    STUB, STRS, OUT, STACK, RET = 0x80100000, 0x80104000, 0x80108000, 0x8011F000, 0x80103000
    nfun = 128
    spos = STRS
    saddr = {}
    for n, b in inserts.items():
        uc.mem_write(P(spos), b + b"\0"); saddr[n] = spos; spos += len(b) + 1
    JR = struct.pack("<II", 0x03E00008, 0)
    for n in range(nfun):
        if n in results or n in inserts:      # the game's own functions; new ones run as they are
            uc.mem_write(P(E.RAM + it["funcs"] + 4 * n), struct.pack("<I", STUB + 16 * n))
        uc.mem_write(P(STUB + 16 * n), JR)
    uc.mem_write(P(STRCPY), JR); uc.mem_write(P(STRLEN), JR)
    calls = []

    def hook(uc, addr, size, ud):
        if STUB <= addr < STUB + 16 * nfun and (addr - STUB) % 16 == 0:
            n = (addr - STUB) // 16
            calls.append(n)
            v = saddr[n] if n in saddr else results.get(n, 0)
            uc.reg_write(UC_MIPS_REG_V0, v)
        elif addr == STRCPY:
            d, s = uc.reg_read(UC_MIPS_REG_A0), uc.reg_read(UC_MIPS_REG_A1)
            b = bytes(uc.mem_read(P(s), 8192)); b = b[:b.index(0) + 1]
            uc.mem_write(P(d), b)
            uc.reg_write(UC_MIPS_REG_V0, d)
        elif addr == STRLEN:
            s = uc.reg_read(UC_MIPS_REG_A0)
            b = bytes(uc.mem_read(P(s), 8192))
            uc.reg_write(UC_MIPS_REG_V0, b.index(0))
    uc.hook_add(UC_HOOK_CODE, hook)
    uc.reg_write(UC_MIPS_REG_SP, STACK)
    uc.reg_write(UC_MIPS_REG_RA, RET)
    uc.reg_write(UC_MIPS_REG_A0, OUT)
    try:
        uc.emu_start(entry, RET, count=2000000)
    except Exception as e:
        raise RuntimeError("%s at pc %x ra %x entry %x" % (e, uc.reg_read(UC_MIPS_REG_PC), uc.reg_read(UC_MIPS_REG_RA), entry))
    assert uc.reg_read(UC_MIPS_REG_PC) == RET, "interpreter did not return"
    out = bytes(uc.mem_read(P(OUT), 0x10000))
    return out[:out.index(0)], calls


def simulate(seq, results, inserts):
    """What the narration script says, read directly from the builder's
    token list (before any phrase is moved out)."""
    at = {o: i for i, (o, _) in enumerate(seq) if o is not None}
    out, last, i = bytearray(), 0, 0
    while True:
        t = seq[i][1]
        i += 1
        if t[0] == "text":
            out += t[1]
        elif t[0] == "call":
            if t[1] in inserts:
                out += inserts[t[1]]; last = 1
            else:
                last = results.get(t[1], 0)
        elif t[0] == "jz":
            if last == 0:
                i = at[t[1]]
        elif t[0] == "jmp":
            i = at[t[1]]
        elif t[0] == "end":
            return bytes(out) + b"\n" * 10



def verify(mod, new, trials=60):
    rng = random.Random(100 + mod.n)
    seq = mod.last["plain_seq"]
    cc = {t[1] for i, (_, t) in enumerate(mod.tokens) if t[0] == "call" and mod.tokens[i + 1][1][0] == "jz"}
    ci = {t[1] for i, (_, t) in enumerate(mod.tokens) if t[0] == "call" and mod.tokens[i + 1][1][0] != "jz"}
    for trial in range(trials):
        p = [0, 1][trial] if trial < 2 else rng.choice([0.1, 0.5, 0.9])
        res = {k: int(rng.random() < p) for k in sorted(cc)}
        ins = {k: E.encode("Name%d" % k) for k in ci}
        got, _ = run_interp(new, res, ins)
        assert got == simulate(seq, res, ins), "%s trial %d: narration differs" % (mod.key, trial)
    print(f'{mod.key} MIPS narration OK x{trials}')

# English endings on Disc 1 Rev 1

The regular scene index omits the 13 ending overlays. Their strings use plain Shift-JIS
with speaker and timing codes. A separate interpreter runs the epilogue. The old English
patch modified labels in these overlays but left all 500 dialogue entries untouched.

The normal English Disc 1 build via `make_d1.sh` now reads the original modules before
the general text pass. It writes the rebuilt sectors after the plain-string pass, so
the packed text and the pointers to it stay together. The Russian build is unchanged.
The source must be a clean Japanese Disc 1 Rev 1 BIN. Use Python 3.10+ without `-O`.

## Rebuild the published PPF

Run these commands from the repository root in a Bash shell. The standalone tool uses
the original English PPF from Git history to preserve all other changes and support
updating an existing English disc. It checks the SHA-256 of that patch before parsing it.
Use a full clone or download the [original PPF](https://github.com/andruxaster/tokimeki-memorial-2-translation/blob/76c7d96fcfb5fbfc67e52a556a6dc8a1a8116585/patches/en/TM2_EN_disc1.ppf)
as `out/base-en1.ppf` if the commit is unavailable locally.

```bash
mkdir -p out
git show 76c7d96fcfb5fbfc67e52a556a6dc8a1a8116585:patches/en/TM2_EN_disc1.ppf > out/base-en1.ppf
python3 tools/tm2/endings/test_rev1.py -v
python3 tools/tm2/endings/rev1.py out/base-en1.ppf --bin "tm2_in/TM 2 CD 1.BIN" --out out/rebuilt-en1.ppf
cmp out/rebuilt-en1.ppf patches/en/TM2_EN_disc1.ppf
```

Omit both `--bin` and `--out` to audit the old patch alone. Omit only `--out` to run a
build without saving. The tool opens the BIN read-only and refuses to overwrite an existing
output. To run the optional MIPS tests, install `unicorn==2.1.4` and add `--mips` to the build.
After editing English text in `en.json`, update the pinned SHA-256 in `rev1.py` using LF
line endings. Preserve the source hashes, line counts and control codes.

## Verification and limitations

The patch was built using the known RU-patched Disc 1 as a source for the ending modules.
For that exact input only (MD5 `4afa78f862f4065c35f67489230d13c7`), use `--ru-repo .`
along with `--bin` pointing to the RU file. This mode checks the RU patch and plain index,
restores the original ending fields in memory and verifies the result by reapplying the RU
records. It checks module IDs, sector locations, source text hashes and control codes
before rebuilding. Outside the modules, all 169 sectors of English patch records are
unchanged. The resulting PPF targets clean Rev 1 or the previous English build only.

- All 500 dialogue entries were read back through the rebuilt pointers.
- All 417 module sectors passed data and EDC/ECC checks for both supported starting states.
- The MIPS narration interpreter matched the expected output for 60 simulated game states
  per module, 780 runs in total. Game-state functions and inserted names were simulated.
- A complete clean BIN and in-game DuckStation testing were unavailable. Screen layout,
  voice synchronization and route-specific behavior still need playtesting.

## Sources

Adapted from [jonny-anime, commit d122155](https://github.com/jonny-anime/tokimeki-memorial-2-english-patch/tree/d122155842267de0527002778d6d523135631d2a)
under the [Unlicense](UNLICENSE.txt). The module parser and MIPS test use
`tools/endings.py` and `tools/verify_endings.py`. English dialogue, narration and labels
come from `translations/endings.json` and `translations/menus.json`. The table stores
source text hashes in place of Japanese dialogue. The codec matches this project's
77-symbol English font. Tildes were removed to fit the character set.
See [section 16 of the format notes](https://github.com/jonny-anime/tokimeki-memorial-2-english-patch/blob/d122155842267de0527002778d6d523135631d2a/docs/game-internals.md).

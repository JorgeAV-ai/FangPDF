# Sangría

The engine of [FangPDF](../README.md): a copy of [Sangría](https://github.com/Nsttt/sangria) whose main changes are in
[UPSTREAM.md](UPSTREAM.md).

A PDF renderer written from scratch in [Blood](https://blood-lang.org), for the [PDF arena](https://pdf-arena.com). It has its own
parser, Deflate, fonts, codecs (JPEG, JPEG 2000, JBIG2, CCITT, LZW, Brotli), rasterizer, transparency and shadings, and links no library.

It opens any PDF you give it. The fast routes for enormous documents check a property of the content that makes them right, and leave
everything else to the general interpreter: [DESIGN.md](DESIGN.md) says which property each one checks.

## Build

You need Blood 0.0.21 and Clang 16 or later (Xcode's command line tools are enough on macOS).

From the root of the project, `tools/build_engine.sh` downloads that Blood and builds the command that FangPDF runs. The original
one, for the arena, is built here:

```sh
blood build app.main --opt 3 -o ./sangria
```

## Use

```sh
fangpdf-engine count FILE.pdf
fangpdf-engine draw FILE.pdf DPI png|jpeg PREFIX [PAGE...]
```

`draw` writes the pages asked for (from 1), or all of them, to `PREFIX-0001.png` and so on. The password, if there is one, comes by
standard input, which has to be closed. The original command is:

```sh
./sangria FILE.pdf SIDE_PX PREFIX PAGE [PAGE...]
```

It draws each page to `PREFIX_pN.ppm` with its longest side `SIDE_PX` pixels long, and prints one JSON line per step, in the arena's
protocol. `SANGRIA_PLAIN=1` draws huge contents by the general route, to compare it with the fast one.

## Layout

| Package | What it does |
|---|---|
| `pkg/cos` | objects, cross-reference tables and their repair, encryption, page tree |
| `pkg/codec`, `pkg/dct`, `pkg/jpx`, `pkg/jbig2` | byte filters and image codecs |
| `pkg/font` | TrueType, CFF, Type 1, CMaps, substitutes |
| `pkg/color`, `pkg/jit` | color spaces, functions and their ARM64 compiler, shadings |
| `pkg/rast` | coverage rasterizer, stroker and dasher |
| `pkg/engine` | content interpreter, display list, band renderer |
| `pkg/png` | PNG, packed by bands while the page is drawn |
| `pkg/geo` | matrices, boxes and paths |
| `render`, `portable` | the command that FangPDF runs, on a Mac and on Linux |
| `app` | the original command, for the arena |
| `jpxt` | JPEG 2000 files by themselves, for `tests/external/jpx.py` |

Tests: `blood test` runs those of every package.

## License

[MIT](LICENSE). Data from others and its licenses are in [THIRD-PARTY.md](THIRD-PARTY.md).

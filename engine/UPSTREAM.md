# Origin

This folder is a copy of [Sangría](https://github.com/Nsttt/sangria) v0.1.1 (commit
`c4540f2f70dba856cee36df2a34fb1b738177ea1`), a PDF engine by Nsttt under the [MIT license](LICENSE).
Third-party data and its licenses are in [THIRD-PARTY.md](THIRD-PARTY.md).

Changes made here:

- `render/`: the command that `fangpdf` runs.
- `app/`: the command for the arena says FangPDF and its version.
- `portable/`: the same command without the code only Macs can build, for Linux.
- `jpxt/`: decodes JPEG 2000 files by themselves, for `tests/external/jpx.py`.
- `workspace.blood`: lists the three; `package.lock` pins Blood's `image` package, which `render` uses.
- `pkg/cos`: `Doc.open_with` opens documents that need a password.
- `pkg/engine/area.blood`: reduced images add up whole rows first, with the same result.
- `pkg/engine/engine.blood`, `pkg/color/shade.blood`: color tables of shadings are filled in parallel.
- `pkg/engine/scan.blood`, `scan_ops.blood`, `flood.blood`: long drawings whose matrix changed after the last `Q` keep the
  fast path, and it is not tried where a stroke rules it out.
- `pkg/engine/strips.blood`: only runs with lines too thin to see become tables of strips; clips no longer force one.
- `pkg/rast/dense.blood`, `dense_order.blood`: the grid of crossings is as long as a power of two and is indexed through a
  mask, without a bounds check per point.
- `pkg/rast/steady.blood`: edges that move up to 2 pixels per row add their areas four pixels at a time, without branches.
- `pkg/rast/merge.blood`, used by `pkg/engine/heap.blood` and `dense.blood`: in huge paths, equal edges count as one with a
  multiplicity, and those walked both ways vanish.
- `pkg/rast/shards.blood`, `shards_paint.blood`, used by `heap.blood`, `lazy.blood`, `fill.blood` and `dense.blood`: huge crowds
  of triangles are painted as runs of bits instead of by their edges.
- `pkg/rast/cell.blood`: pixels with an edge through the top left corner came out half painted now and then.
- `pkg/engine/text.blood`: the box of every glyph is kept instead of being worked out each time it is drawn.
- `pkg/engine/lazy.blood`: the color table of a shading used once is filled with the others, in parallel.
- `pkg/codec/flate.blood`, `flate_par.blood`: buffers that grow take zeroed pages from the system instead of filling them.
- `arena/`, the original's registration in pdf-arena, is left out.
- `pkg/png`: packs pages by bands while they are drawn; `render` used Blood's PNG before.
- `pkg/engine/area.blood`, `band.blood`, `taps.blood`: reduced images keep averages instead of sums and are never copied, only the
  part of a band with something on it is drawn, and upright images reuse the rows and columns already looked up.
- `pkg/codec/brotli.blood`, `pkg/font/hint.blood`, `hint_run.blood`: Brotli streams, and the instructions of the TrueType fonts
  that need them to place their strokes.
- `pkg/dct/flow.blood`, `pkg/jpx/flow.blood`: big photos are handed over a few rows at a time as they are decoded.
- `pkg/engine/photo.blood`: where only a photo is seen, its bytes go straight to the page.
- `pkg/engine/interp.blood`: translucent letters of a text object do not mix with one another unless `/TK` says so, patterns
  stay where they were chosen, and an inline image may be followed by a comment with any byte.
- `pkg/engine/cell.blood`, `fine.blood`, `pkg/rast/stroke.blood`: lines of width 0 are one pixel of the page inside textures too,
  and pattern cells far bigger than their step keep the marks that are far from their corner.
- `pkg/engine/res.blood`, `pkg/color/mesh_paint.blood`: the default color spaces also count under palettes and inks, and the
  colors of Lab meshes are mixed in Lab.
- `pkg/font/cmap.blood`, `pkg/engine/text.blood`: CMaps of the file built one on another, and big `notdef` ranges.
- `pkg/engine/photo.blood`, `blend.blood`, `lazy.blood`: what an opaque color or an axial shading hides is not painted, plain colors
  laid over the same place are painted once, and so are paths painted again.
- `pkg/engine/interp.blood`: a soft mask chosen again in the same place is read once.
- `pkg/engine/text.blood`: a huge font program is unpacked only as far as its tables go.
- `pkg/engine/tape.blood`, `interp.blood`: a long content is read some parts at a time, and not all of it before drawing.
- `pkg/engine/weight.blood`, `app/main.blood`: light pages are drawn with four threads.
- `pkg/engine/area.blood`, `pkg/cos/filter.blood`, `pkg/codec/flate_par.blood`: big images that are encrypted or written as text
  are averaged row by row too, and less is unpacked only to see whether to share the work out.
- `pkg/rast/simple.blood`, `sink.blood`, `stroke.blood`: long outlines that do not cross themselves skip the search for overlaps,
  and a round-capped line that comes back to where it began is stroked as a closed one.
- `pkg/rast/cell.blood`: pieces that meet inside a pixel share their end, so that no stray pixel comes out darker.
- `pkg/codec/flate.blood`, `pkg/engine/engine.blood`, `image.blood`: long contents are unpacked as they are read, and bare photos
  are decoded in parts.
- `pkg/rast/stroke.blood`, `dash.blood`, `pkg/engine/pen.blood`: lines that are there again or go there and back are stroked once, and
  dashes under 1/64 of a pixel are a solid line of partial coverage.
- `pkg/rast/sink.blood`: convex contours that lie one past another need no search for overlaps.
- `pkg/engine/tape.blood`, `reel.blood`: long comments are skipped at once.
- `pkg/engine/band.blood`, `blend.blood`, `knock.blood`: soft masks of a single figure are not painted, and blend modes and knockout
  groups take fewer steps per pixel.
- `pkg/rast/dense.blood`, `steady.blood`, `merge.blood`: edges that count for many are added once in every tile, and windings past
  16 bits no longer fill holes.
- `pkg/font/type2.blood`, `type1_run.blood`: glyphs that go on without drawing are left sooner.
- `pkg/cos/load.blood`: after an object with too many values, the next ones of object streams may have half as many.
- `pkg/engine/interp.blood`, `notes.blood`, `pkg/color/mesh_paint.blood`, `pkg/codec/text_filters.blood`: colors of spot inks are
  remembered, equal lines under a text are drawn 16 times at most, corners of meshes are looked up once a row, and runs of `z` are
  written at once.
- `pkg/engine/notes.blood`, `notes_text.blood`: choice fields with the same options read them once.
- `pkg/engine/fetch.blood`: the content is searched for fonts and images only until all of them are found.
- `pkg/cos/pages.blood`: on the way down to a page every node is counted once.
- `pkg/engine/interp.blood`, `cell.blood`: patterns may be hundreds deep and one inside itself ends, cells much bigger than their step
  keep all that reaches it, and what blends in a small cell blends with the page.
- `pkg/engine/interp.blood`, `text.blood`: letters too small for a pixel to tell add up as ink, strips of pictures thinner than a pixel
  cover those under them, and translucent letters filled with a pattern do not show through one another.
- `pkg/engine/image.blood`, `area.blood`: /Decode is read as the standard says for palettes, Lab and JPEG 2000, and holes of 16 bits
  compare both bytes.
- `pkg/engine/area.blood`, `image.blood`, `pkg/cos/filter.blood`: big pictures, one after another, use the same memory, and inline ones
  are unpacked only as far as their size says.
- `pkg/engine/res.blood`: stitched functions of up to 65,536 pieces, and very long blanks in the content become one.
- `render/main.blood`, `app/main.blood`: light pages begin with one thread, and wake the others only if they go on.
- `pkg/color/press.blood`: the table of a CMYK profile is read two entries at a time, in integers, and is never unpacked.
- `pkg/engine/area.blood`, `image.blood`: samples that two columns share are weighed once, and blocks of samples are added up by rows.
- `render/main.blood`: JPEG files are encoded in bands, several at once, and joined with restart markers.
- `pkg/engine/tape.blood`: long strings are walked from one of the bytes that matter to the next.
- `pkg/engine/taps.blood`, `band.blood`: each worker keeps the weights of the last leaning picture for the bands that follow.
- `pkg/color/shade.blood`: the pixels of a gradient whose colors are not in its table are worked out together, a row at a time.
- `pkg/engine/band.blood`: where pages are drawn big and then averaged, only what was drawn is averaged, eight samples at a time.
- `pkg/engine/tape.blood`, `lex.blood`: endless words of one repeated byte are skipped 64 bytes at a time.
- `pkg/engine/cell.blood`: the texture of a pattern is let go of halfway through softening it.
- `pkg/engine/area.blood`: on pages of up to 33 million pixels, images with four samples or more for each are averaged row by row.
- `pkg/engine/interp.blood`: no more forms are drawn once a page has two million shapes with lines of their own.
- `pkg/color/plate.blood`, `inks_data.blood`, `pkg/engine/proof.blood`, `twin.blood`: pages and groups in CMYK blend in CMYK, drawn as
  a plate of color and one of black that are joined at the end.
- `pkg/engine/area.blood`: two to four rows of a big image are added up at once, and colors with a table are looked up by stretches.
- `pkg/color/calc_kernel.blood`, `ramp.blood`, `shade.blood`, `pkg/engine/interp.blood`: atan takes four points at once, and gradients
  of a few pixels, patterns too, work out each color instead of a table.
- `pkg/cos/cos.blood`, `pkg/engine/res.blood`: the key of a color profile is worked out once per document.
- `pkg/engine/scene.blood`, `band.blood`: only the clips of a scene are planned for it, and soft masks are looked up in order.
- `pkg/engine/image.blood`: small images, JPEG 2000 ones too, take one worker, and only what is seen of a turned photo under a mask is
  unpacked.
- `pkg/engine/cell.blood`: small patterns, and those seen once, are drawn straight on the page.
- `pkg/font/cff.blood`, `names.blood`, `simple.blood`, `pkg/engine/text.blood`: the usual glyphs and widths of a font are found at
  once, and fonts of the system are read by pieces from 128 KB.
- `pkg/codec/fax.blood`: a whole fax has its room from the start.

The list is not complete: `git log -- engine` has every change since the copy.

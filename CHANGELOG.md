# Changelog

## Unreleased

- Pick your printer's tool head count (1, 2, 4, 5 or 8) above the upload box in the web
  app, or with `--tools` on the command line. The web app remembers the choice between
  visits and warns when a file uses more filaments than the printer has tool heads.
  Mixed filaments become virtual extruders numbered after that count instead of always
  after 8.
- Bambu Studio mixed filaments (color mixing) become PrusaSlicer ColorMix virtual
  extruders, written to `Metadata/Prusa_Slicer_full_spectrum.json`. Only the real
  filaments are mapped to tool heads; each mixed filament in use is numbered after
  tool 8 (the most a Prusa printer has) and blends the tool heads its filaments are
  on, with Bambu's ratios. Before, every mixed filament was treated as a filament of its own. A gradient
  mix is converted as an even blend, with a warning. Open the result with File → Open
  Project: PrusaSlicer's Import merges the virtual extruders into the last tool.
  Such a project names its producer `PrusaSlicer-2.9.7+panda2prusa`, because
  PrusaSlicer 2.9.7-extended drops the virtual extruders of a project without print
  settings that another program made.
- Painting with extruder 17 and up is read and written the way PrusaSlicer with ColorMix
  saves it (an escape code and 8 more bits). Before, extruder 17 was written in a way
  that crashed PrusaSlicer, and higher numbers could not be written at all.
- Modifiers, negative parts, support blockers and support enforcers keep their type.
  Before, every part was written as a printed part, so a support blocker printed as a
  solid block.
- The settings of objects and parts (modifiers included) are converted: the Bambu keys and
  values are translated to PrusaSlicer's where both mean the same, e.g. `wall_loops` →
  `perimeters`, `sparse_infill_pattern` `zig-zag` → `fill_pattern` `rectilinear`, line
  widths in % of the nozzle → mm. Tree support styles become Organic, the Contour fuzzy
  skin becomes External. Brim ears and painted brims become no brim. Settings of the Locked
  Zag infill, which Bambu Studio stores with every infill density, are left out quietly.
- The automatic brim is worked out with OrcaSlicer's formula (how likely the object is to
  tip over or warp, from its footprint, height, material and speed) and written as an outer
  brim of that width, or no brim. Like OrcaSlicer, an object with supports or a raft gets
  no brim, as Orca leaves out the brim where support covers the first layer.
- Variable layer height and height range modifiers are converted. An object sunk into
  the bed is measured from the bed up, as in both slicers. A profile that no
  longer fits its object (Bambu ignores it too) is left out with a warning; one made for a
  different first layer height than the project's is kept, with a warning naming the first
  layer height to set in PrusaSlicer.
- Settings that can't be converted are listed as warnings after the conversion, in the
  CLI, the GUI and the web app.
- PrusaSlicer 2.x `.3mf` projects are accepted as input. They are copied as they are
  with their tool heads remapped: object/volume extruders, multi-material painting,
  layer-range extruders and tool changes move, and each filament's preset, color,
  temperatures and purge volumes follow it to the new tool. The CLI, GUI and web app
  detect the format on their own; output is named `*_remapped.3mf`.

## v1.0.0 — 2026-07-11

First public release.

- Reads Bambu Studio / OrcaSlicer project files with their real structure:
  referenced object files, component transforms, build items, plates, and
  per-part extruder assignments.
- Writes PrusaSlicer-native output: one merged mesh per object with
  `firstid`/`lastid` volume ranges, so part names and extruder assignments
  actually survive the import.
- Per-triangle painting carries over. The paint bitstream is decoded and
  re-encoded when filament slots are renumbered, so painted regions follow
  their filament to the new extruder.
- Filament mapping: sparse AMS slots (say, 1 and 3) get compacted to
  sequential extruders so a two-color model prints on a two-tool machine.
  The CLI and GUI both show the file's filaments (with colors) and ask how
  to map them; `--map` and `--keep-extruders` cover scripted use.
- Plate selection (`--plate 1`), file inspection (`--info`), Tkinter GUI,
  and a standalone Windows exe built with PyInstaller.

Known limitations:

- Slicing itself isn't tested end to end (PrusaSlicer `--info` load checks
  only); slice your first converted file with supports/preview on and eyeball
  it before committing a long print.
- Object/volume print settings beyond name and extruder (custom layer
  heights, modifiers, per-part profiles) aren't carried over.

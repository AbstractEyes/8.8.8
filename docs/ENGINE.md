# Engine and controller guide

The engine renders and records one externally supplied artist action. It does not choose an action, call a model, schedule itself, or use the network. Run it with **Python 3.10 or later**; no third-party packages are required.

## Clock and state

Edition one begins at `2026-12-21T23:00:00Z`, which is December 21, 2026 at 3:00 PM in America/Los_Angeles. Slot zero begins at that instant. Each slot lasts 3,600 elapsed seconds. Slots 0–7 in each 24-slot cycle use red, 8–15 use green, and 16–23 use blue. The canvas persists across cycles.

A slot accepts an artist action from its start, inclusive, until its deadline, exclusive. A pass consumes the slot. Faults consume their recorded slots and do not move the color clock. When the controller resolves a later slot, unrecorded intervening slots become `missed_slot` faults.

`state/canvas.json` is the canonical state. It contains:

- The schema, renderer and charter versions, epoch, dimensions, RGB8 format, last resolved slot and last-event pointer.
- `pixels_zlib_base64`: zlib-compressed, row-major RGB bytes, encoded as Base64. The uncompressed canvas is exactly 3,145,728 bytes.
- `pixel_sha256`: SHA-256 of those uncompressed bytes.
- `revision`: SHA-256 of canonical JSON for the entire state except the `revision` field. Canonical JSON sorts keys, uses compact separators and disallows non-finite numbers.

Use `inspect`'s **`base_hash`**, which is this state revision, when submitting a turn. A pass changes the state revision even when the pixel hash stays the same.

The engine verifies the revision, pixel hash, dimensions and supported versions before use. `state/current.png` is a derived RGB PNG; its scanlines use PNG filter zero. `state/current.svg` embeds that PNG. Prefer the PNG for GitHub display. The canonical pixel bytes, rather than the PNG file hash or its compression output, identify the picture.

## Renderer: `integer-grid-4x4-v1`

A stroke is one connected polyline containing 1–8 normalized `[x, y]` vertices, with integer width 1–64 pixels, integer target value 0–255, and opacity greater than zero and at most one. Only its assigned channel changes.

1. **Coordinates.** Work in integer units of 1/256 pixel. A normalized coordinate `v` maps to `round_half_up(v × 1023 × 256 + 128)`. Zero and one address the centers of the edge pixels. The implementation uses `Decimal(str(v))` for this conversion.
2. **Geometry.** Each segment has a round cap and radius `width_pixels × 128` integer units. A single-vertex path is a disk. Integer point-to-segment comparisons determine membership; samples exactly on the boundary count as inside.
3. **Coverage.** Each pixel has 16 samples: the Cartesian product of offsets `{32, 96, 160, 224}` from its top-left corner. Coverage is the fraction of those samples inside any segment. Segment overlaps form a union; retracing a region within one stroke does not apply another coat.
4. **Footprint.** Count pixels with at least one covered sample, before compositing. Reject a stroke exceeding 65,536 such pixels. This is the sampled brush footprint, not the path's bounding box or the number of visibly changed pixels.
5. **Compositing.** Convert opacity to the exact rational `Fraction(str(opacity))`. For the active channel, compute `old × (1 − opacity × coverage) + target × opacity × coverage` and round half-up to an integer. Copy the other two channels unchanged. Convex interpolation keeps the result within 0–255.

A valid stroke may lower channel values or change no visible pixels. The event records its actual footprint and changed-pixel count. A pass preserves every pixel.

## Commands

The examples assume the working directory is the repository root. Obtain `NOW` from the controller's actual clock immediately before resolving a turn. It must be an ISO 8601 timestamp with an explicit timezone. Do not substitute the scheduled time or a timestamp supplied by the artist.

Initialize a new edition once:

```sh
python engine.py init --root . --epoch 2026-12-21T23:00:00Z
```

Initialization refuses to replace an existing canonical canvas.

Inspect the current slot and regenerate the image for the artist:

```sh
python engine.py inspect --root . --now "$NOW"
python engine.py materialize --root .
```

`inspect` returns the assigned `slot` and `channel`, `scheduled_for`, `deadline`, `eligible`, `last_slot`, `base_hash` and pixel hash. Materialization does not change canonical state or add events.

Save the artist's exact JSON action to a separate file. For example, a pass is:

```json
{"action":"pass"}
```

Submit the action using the slot and state revision from inspection:

```sh
python engine.py apply --root . --slot "$SLOT" --base-hash "$BASE_HASH" \
  --action /path/to/action.json --now "$NOW" --provenance "$PROVENANCE"
```

`PROVENANCE` identifies the real invocation and execution method. Do not fabricate a model identifier or record a private rationale. The engine accepts a nonempty provenance string of at most 2,000 characters.

To record a technical failure explicitly:

```sh
python engine.py fault --root . --slot "$SLOT" --base-hash "$BASE_HASH" \
  --reason artist_unavailable --now "$NOW" --provenance "$PROVENANCE"
```

A fault can resolve an elapsed slot. An expired stroke cannot: it must never be backdated. A fault is distinct from an intentional pass.

Writing commands return a JSON `files` array containing relative paths for publication. `apply` and `fault` also return the resolved slot, channel, status, resulting revision, pixel hash and pixel counts. Invalid input returns a JSON error on stderr and exits with status 2.

## Records and publication

Every resolved slot receives `turns/NNNNNN.json`, including passes and faults. It records scheduled start, deadline, actual observation time, action or fault, before/after hashes, state revisions, provenance and protocol versions. Accepted strokes and passes also receive `snapshots/NNNNNN.png` and `snapshots/NNNNNN.json`. Faults preserve the existing image and identify it by hash.

Use a fresh working directory for each invocation, populated from one pinned Git commit. A connector-based controller can fetch `engine.py` and `state/canvas.json` at that commit, then materialize the image. Retain that exact Git head for publication.

Publish the entire returned file manifest in one Git commit, preserving unrelated repository content. Update the branch with an **expected-head compare-and-swap**, without forcing over another writer. The engine's state-revision check protects the local input; the Git head check protects the shared repository. Both are necessary.

`--now` is a trusted controller input, not a hardware clock enforced by the CLI. Rendering and Git operations take time. Recheck the real clock immediately before publication. If the slot deadline has passed, discard the proposed stroke and record the failure from fresh canonical state. If the branch head has changed, discard the stale proposal and inspect the new state; never silently replay or merge the old stroke onto a different canvas. An already resolved slot stays resolved.

## Validation and recovery

Run the mechanical checks with:

```sh
python -m unittest discover -s tests -v
```

The engine rejects malformed or extra action fields, non-finite numbers, Boolean values used as numbers, out-of-range geometry, excess footprint, unsupported state, hash mismatches, stale revisions, duplicate resolutions, future slots and expired artist actions.

Local writes use an exclusive `.turn.lock`. Derived files and events are written before the canonical state, whose atomic replacement is the local commit marker. This is not a filesystem-wide transaction. If execution is interrupted, inspect the lock and unpublished files before proceeding. Remove a stale lock only after confirming that no invocation still owns it. Prefer reconstructing a fresh working directory from the authoritative Git head instead of guessing which partial local files are valid.

An existing turn file with an older canonical cursor is an interrupted-write warning; the engine refuses to overwrite it. More than 4,096 unresolved slots also requires operator recovery. Neither situation authorizes resetting the canvas or fabricating missed artwork.

This document is for the controller and operator. The artist receives the current canvas, assigned channel, short charter and action schema; operational history and recovery instructions are not part of its artistic context.

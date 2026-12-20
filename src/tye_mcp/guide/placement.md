# Placement

World axes: Z is up. Units mm, angles degrees. Facts below come from the ty\e grammar and the
ty\e app build code (client); the /cad/step builder is assumed to behave the same.

## Offsets and axes

- x?, y?, z? move a constructive feature. box: (x, y, z) is the lower corner and the box extends
  +dx, +dy, +dz. cylinder and cone: (x, y, z) is the base centre and the height runs along +axis
  (axis "z" when omitted). sphere and torus: (x, y, z) is the centre.
- axis is always lower case "x", "y" or "z"; any other value is read as "z" (checker: C-AXIS).
- Generators (topic generators) take no axis: they are built about Z. Turn them with transform.

## extrude plane

The profile point [u, v] lands in the world like this, and height pushes it along the last
column. x?, y?, z? move the profile BEFORE the plane turns it, so they turn with it.

| plane | point [u, v] goes to | height pushes along | offsets x, y, z go to |
|---|---|---|---|
| front (default) | X = u, Y = v | +Z | +X, +Y, +Z |
| top | X = u, Z = -v | +Y | +X, -Z, +Y |
| right | Z = -u, Y = v | +X | -Z, +Y, +X |
| vert (same as xz) | X = u, Z = v | -Y | +X, +Z, -Y |

Any other plane name is an error (C-PLANE). For a profile on a face of an existing body, onPlane
is clearer.

## onPlane (extrude, boss, cutExtrude, hole, holeStd)

    onPlane: {origin: [x, y, z], normal: [x, y, z]}

The 2D points (or cx, cy) are laid on the plane through origin, and depth runs ALONG normal
(normal need not be unit length). Local axes for the six face normals:

| normal | local +x is world | local +y is world |
|---|---|---|
| [0, 0, 1] (+Z) | +X | +Y |
| [0, 0, -1] (-Z) | +X | -Y |
| [1, 0, 0] (+X) | -Z | +Y |
| [-1, 0, 0] (-X) | +Z | +Y |
| [0, 1, 0] (+Y) | +X | -Z |
| [0, -1, 0] (-Y) | +X | +Z |

A world point P on the face is origin + cx * (local x) + cy * (local y).

Sign rules (with a face's OUTWARD normal):
- boss: POSITIVE depth grows away from the body.
- cutExtrude: NEGATIVE depth cuts into the body. A positive depth puts the tool outside and
  removes nothing.
- hole: drills along MINUS the normal, so a POSITIVE depth goes INTO the part (no sign flip,
  unlike cutExtrude). cx, cy are the centre in the plane's own 2D coordinates; top is not used.
- holeStd: onPlane works for every type. A TAPPED hole on onPlane is built at origin: ty\e
  ignores cx and cy, so put the hole centre in origin and leave cx = cy = 0 (error
  C-TAP-PLANE otherwise). The thread runs from origin into the part for depth.

Side-face example: an 80 x 50 x 30 block; a hole into the +X face (x = 80) at world y = 25,
z = 15. With normal +X, local x = -Z and local y = +Y, so cx = -15 and cy = 25.

```json
{"features": [{"op": "box", "params": {"dx": 80, "dy": 50, "dz": 30}, "label": "block"}, {"op": "hole", "inputs": [0], "params": {"cx": -15, "cy": 25, "dia": 8, "depth": 20, "onPlane": {"origin": [80, 0, 0], "normal": [1, 0, 0]}}, "label": "side hole"}], "name": "side_hole_block"}
```

## Without onPlane

- hole: drills straight down (-Z) at world (cx, cy). It starts at the HIGHEST surface of the
  input body above (cx, cy); top is used only when nothing of the body is above that point.
  depth counts from that start; a depth of at least the part height drills right through. dia
  and depth are required (C-REQ): without depth ty\e's app build code drills about 1 mm.
- holeStd types clearance, tapdrill, counterbore and countersink drill the same way.
- holeStd type tapped IGNORES top: the thread starts at z (default 0) and runs UP (+Z) for
  depth. For a tapped hole from a top face at height T, set z = T - depth (or use onPlane with
  origin = the hole centre on the face and cx = cy = 0). The checker reports C-TAP-TOP for a
  tapped hole with top and no z.
- boss and cutExtrude: the profile lies in world XY at height z (default 0) and depth runs along
  +Z (a negative depth runs along -Z); depth defaults to 20.

## Turned parts (revolve)

points are [x = radius, y = along the axis], revolved about the y axis with angle 360. Put the
tip at x = 0 and widen for the head. The resulting part's axis is world Y. revolveZ is the
alternative about Z: profile [[R, z], ...].

cutRevolve: the profile lies in z = 0 and the axis must be "x" or "y" (axis "z" is refused).

## transform

{tx, ty, tz, rx, ry, rz, sc}, inputs [body]. Order: scale, then rx, then ry, then rz, then
translate, all about the WORLD ORIGIN. sc > 0. rx / ry / rz are degrees, right-hand rule: a
positive angle turns counter-clockwise when you look from the positive axis toward the origin.
rx +90 sends +Y to +Z, ry +90 sends +Z to +X, rz +90 sends +X to +Y.

## sheetMetal

{thickness, width, segments: [len, ...], bends: [{angle, radius}, ...]}. segments are the FLAT
length of each panel in order; bends[i] is the fold after segment i, so N panels need N-1 bends.
angle is in degrees and its SIGN is the fold direction; radius defaults to the thickness.
L-bracket: segments [40, 30], bends [{angle: 90, radius: 3}]. U-channel: segments [25, 50, 25],
two 90 degree bends. Z-fold: mix the signs. Without segments you get one flat panel.

## inputs, tip and booleans

- inputs are 0-based positions of EARLIER features in the same list; a feature cannot name
  itself or a later one.
- "tip" (or -1) means the previous feature. A numeric string such as "1" is read as 1.
- fuse / cut / common need inputs [a, b]: two earlier features that each build a solid. cut
  removes b from a.
- patternLinear / patternCircular need the INTEGER index of the feature to repeat; "tip" is an
  error.
- After a modifier (hole, boss, cut, ...) the NEW body is that feature's index. A later feature
  that should act on the drilled part must name the hole's index, not the original box. A body
  that no later feature names is not part of the later results and may come out as a separate
  body (checker warning C-UNUSED).

```json
{"features": [{"op": "box", "params": {"dx": 80, "dy": 50, "dz": 10}, "label": "base"}, {"op": "cylinder", "params": {"r": 8, "h": 30, "x": 40, "y": 25, "z": 10, "axis": "z"}, "label": "post"}, {"op": "fuse", "inputs": [0, 1], "label": "base+post"}, {"op": "hole", "inputs": [2], "params": {"cx": 40, "cy": 25, "dia": 6, "depth": 40}, "label": "through bore"}], "name": "post_on_base"}
```

## Bolt circle

Write one hole per bolt (patterns cannot cut). For n bolts on pitch circle diameter PCD centred
at (X, Y): angle a_k = 360 * k / n, cx = X + PCD/2 * cos(a_k), cy = Y + PCD/2 * sin(a_k). Chain
the holes: each hole's inputs is the previous feature.

# Examples

Each block is the arguments object for tye_build_step (features plus a file name). Most come
from ty\e's own grammar and /api page; the source is named under each one.

## Spur gear, module 2, 24 teeth, width 12, bore 10

Source: /api page example request.

```json
{"features": [{"op": "spurGear", "params": {"module": 2, "teeth": 24, "width": 12, "bore": 10}}], "name": "gear"}
```

## M10 hex-head bolt, 50 long (cylinder + hex extrude + fuse)

Adapted from the ty\e grammar example, whose head was 16 mm across corners (too small: ISO M10
is 16 mm across FLATS). Here the hexagon is 16 mm across flats, so its corners are at radius
16 / 2 / cos(30) = 9.238; 7 mm high, placed on top of the shank (z = 50).

```json
{"features": [{"op": "cylinder", "params": {"r": 5, "h": 50, "axis": "z"}, "label": "shank"}, {"op": "extrude", "params": {"points": [[9.238, 0], [4.619, 8], [-4.619, 8], [-9.238, 0], [-4.619, -8], [4.619, -8]], "height": 7, "z": 50}, "label": "head"}, {"op": "fuse", "inputs": [0, 1], "label": "bolt"}], "name": "m10_bolt"}
```

## 100 x 60 x 20 plate, 15 mm centre hole, M6 clearance hole near a corner

Source: ty\e grammar example. The box runs from (0, 0, 0) to (100, 60, 20), so its centre is
(50, 30). The second hole acts on the result of the first (inputs [1]).

```json
{"features": [{"op": "box", "params": {"dx": 100, "dy": 60, "dz": 20}, "label": "plate"}, {"op": "hole", "inputs": [0], "params": {"cx": 50, "cy": 30, "dia": 15, "depth": 20}, "label": "centre"}, {"op": "holeStd", "inputs": [1], "params": {"size": "M6", "type": "clearance", "cx": 12, "cy": 12, "depth": 20}, "label": "corner"}], "name": "plate"}
```

## Turned screw by one revolve

Source: ty\e grammar example ("self-drilling screw: shank d8 x 40, pan head d16, drill point").
Points are [radius, along the axis], revolved 360 degrees about y.

```json
{"features": [{"op": "revolve", "params": {"points": [[0, 0], [4, 10], [4, 50], [8, 50], [8, 55], [0, 55]], "angle": 360, "axis": "y"}, "label": "screw"}], "name": "screw"}
```

## Inline-4 crankshaft, 80 mm stroke

Source: ty\e grammar example. One generator feature builds the whole part.

```json
{"features": [{"op": "crankshaft", "params": {"cylinders": 4, "main_d": 55, "pin_d": 48, "stroke": 80, "counterweight": true}, "label": "Crankshaft"}], "name": "crankshaft"}
```

## L-bracket in sheet metal

Source: ty\e grammar (segments [40, 30], one 90 degree bend, radius 3). Thickness 3 and width 40
are chosen for this example. sheetMetal is a Pro-tier op in the ty\e app.

```json
{"features": [{"op": "sheetMetal", "params": {"thickness": 3, "width": 40, "segments": [40, 30], "bends": [{"angle": 90, "radius": 3}]}, "label": "L-bracket"}], "name": "l_bracket"}
```

## Pocket on the top face with onPlane

Built for this guide from the onPlane rules (topic placement): a 60 x 40 x 15 block with a
20 x 10 pocket, 5 deep, cut down from the top face (outward normal +Z, NEGATIVE depth).

```json
{"features": [{"op": "box", "params": {"dx": 60, "dy": 40, "dz": 15}, "label": "block"}, {"op": "cutExtrude", "inputs": [0], "params": {"points": [[20, 15], [40, 15], [40, 25], [20, 25]], "depth": -5, "onPlane": {"origin": [0, 0, 15], "normal": [0, 0, 1]}}, "label": "pocket"}], "name": "pocket_block"}
```

## Tapped M8 hole from the top face

Built for this guide from the holeStd rules (topic placement): a tapped hole without onPlane runs
UP from z, so on a 20 mm plate a 12 deep thread from the top face starts at z = 20 - 12 = 8.

```json
{"features": [{"op": "box", "params": {"dx": 40, "dy": 40, "dz": 20}, "label": "plate"}, {"op": "holeStd", "inputs": [0], "params": {"size": "M8", "type": "tapped", "cx": 20, "cy": 20, "depth": 12, "z": 8}, "label": "M8 tapped"}], "name": "tapped_plate"}
```

## Four tapped M6 holes on the top face with onPlane

Built for this guide from the holeStd rules (topic placement): a tapped hole on onPlane is
built at onPlane.origin, so each hole has its own origin (the hole centre on the face) and
cx = cy = 0. The holes are chained: each one acts on the previous result.

```json
{"features": [{"op": "box", "params": {"dx": 80, "dy": 60, "dz": 12}, "label": "plate"}, {"op": "holeStd", "inputs": [0], "params": {"size": "M6", "type": "tapped", "depth": 10, "cx": 0, "cy": 0, "onPlane": {"origin": [10, 10, 12], "normal": [0, 0, 1]}}, "label": "M6 1"}, {"op": "holeStd", "inputs": [1], "params": {"size": "M6", "type": "tapped", "depth": 10, "cx": 0, "cy": 0, "onPlane": {"origin": [70, 10, 12], "normal": [0, 0, 1]}}, "label": "M6 2"}, {"op": "holeStd", "inputs": [2], "params": {"size": "M6", "type": "tapped", "depth": 10, "cx": 0, "cy": 0, "onPlane": {"origin": [10, 50, 12], "normal": [0, 0, 1]}}, "label": "M6 3"}, {"op": "holeStd", "inputs": [3], "params": {"size": "M6", "type": "tapped", "depth": 10, "cx": 0, "cy": 0, "onPlane": {"origin": [70, 50, 12], "normal": [0, 0, 1]}}, "label": "M6 4"}], "name": "plate_80x60x12_4xM6"}
```

## Before building

Run tye_check_recipe on the features. Every example above passes with no errors. The two
tapped examples get warning C-HEAVY (real threads are slow); the others get no warnings.

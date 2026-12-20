# Overview

ty\e builds solid CAD parts from a recipe and returns them as STEP files (exact B-rep, AP214).
This guide matches the ty\e client grammar of GUIDE_VERSION 2026-12-08.1. It describes the recipe
as ty\e's own app teaches it to its AI and as the /api page documents POST /cad/step. Anything
marked UNCERTAIN is not proven for the /cad/step build service.

## Workflow

1. Read this topic, then topic operations (or topic generators for gears, bearings, pipe
   fittings, crankshafts, camshafts, impellers and other standard parts).
2. Write the features list.
3. Call tye_check_recipe and fix every error. Read the warnings.
4. Call tye_build_step. It saves a new .step file on this computer and returns its path.
5. Open the file in ty\e with Import STEP in the CAD workspace (File > Import STEP...). It
   opens as one solid feature: the drawing and the feature tree work, but its sizes are not
   editable parameters, and it replaces the part that is open. Dragging the file onto the window
   shows only a display mesh and attaches the file to the chat. Any CAD program that reads STEP
   can open it too.

## Recipe shape

A recipe is a JSON list of features, built in order:

    FEATURE = {"op": NAME, "params": {...}, "inputs": [earlier feature indices], "label": "..."}

- op: the operation name, spelled exactly as in topic operations (case matters).
- params: the operation's parameters.
- inputs: 0-based positions of earlier features in the same list. "tip" means the previous
  feature. Constructive ops (box, cylinder, extrude, revolve, generators) take no inputs.
- label: optional name shown in the ty\e feature tree.

Give the list to the tools as `features` (preferred). You may instead give `recipe`: text that
contains exactly one block `<tye-cmd>{"action":"solid","features":[...]}</tye-cmd>`. This server
parses that block and sends the parsed features to ty\e. vars inside the block are used like
the vars argument; give vars only once (both and different is error C-VARS). mbd (GD&T) in the
block is not sent yet (warning C-MBD).

## Units and axes

- Lengths are millimetres (decimals down to 0.001 mm, 1 micrometre, are accepted). Angles are
  degrees.
- Z is up. A cylinder with no axis stands on Z.
- If the user gives sizes in inches, convert them to millimetres (1 in = 25.4 mm). holeStd sizes are
  ISO metric; for inch screws use hole with the diameter in mm. STEP files carry millimetre units
  and CAD programs convert on import.
- box is placed by its lower corner and cylinder by its base centre (ty\e app build code and the
  grammar's own examples; the /cad/step builder is assumed to match. See topic placement).

## Smallest useful example

```json
{"features": [{"op": "box", "params": {"dx": 100, "dy": 60, "dz": 20}, "label": "plate"}], "name": "plate"}
```

## Rules that matter most

- Decompose the target into the fewest features that reproduce its real geometry.
- A dedicated generator (any gear, bearing, chainSprocket, wheel, impeller, thread, spring,
  crankshaft, camshaft, elbow / tee / cross / reducer / coupling / cap / valveBody) builds the
  complete part in one feature. Emit only that one feature (plus a central bore hole if needed).
  Not supported: teeth, blades or lobes carved by hand onto it.
- Every boolean (fuse, cut, common) needs "inputs": [a, b]: the indices of two earlier features
  that each build a solid. cut is a minus b.
- An op that changes an earlier body (hole, holeStd, boss, cutExtrude, cutRevolve, transform,
  mirror, patterns, threads, ...) needs "inputs": [index]. hole, boss, cutExtrude, cutRevolve,
  extThread, tapThread, fillet, shell and draft fall back to the previous feature when inputs is
  missing (the checker warns); every other modifier must name its input or it is an error.
- Do not use fillet, chamfer or shell: they need interactive edge picking in the app (the
  checker refuses them). Leave edges sharp, or round profile corners with cornerR on extrude,
  boss or cutExtrude (exact tangent arcs; topic operations).
- Patterns copy a solid body; they cannot cut (a pattern of a hole or cut is error
  C-PATTERN-CUT). For a bolt circle write one hole per bolt (see topic operations).
- A tapped holeStd on onPlane is built at onPlane.origin: put the hole centre there, cx = cy = 0.

## Not available through this server

- Editing the part shown in the ty\e app (action solidEdit) and face or edge picking (faceId,
  edgeId, ...): the ids come from the app's on-screen topology readout, which this server cannot
  see.
- Library parts (action render).
- import (needs a file uploaded inside the ty\e app).

## Variables and formulas

A param may be a string formula that starts with "=", using names from `vars` (an object of
named numbers sent next to the features):

```json
{"features": [{"op": "box", "params": {"dx": "=L", "dy": "=W", "dz": 10}, "label": "plate"}], "vars": {"L": 120, "W": 40}, "name": "plate_vars"}
```

Keep formulas to names, numbers and + - * / ( ). The ty\e app evaluator also accepts %, **,
comparisons, ?:, Math.*, std(), gear() and sprocket() (client code); what /cad/step accepts beyond
simple arithmetic is UNCERTAIN. A vars value may be a number, true or false, or a formula that
uses other vars ("W": "=L/3"). vars names must be plain identifiers (letters, digits and _, not
starting with a digit; error C-VARS-KEY otherwise).

## Limits

- ty\e rejects more than 300 features (HTTP 422).
- This server: request body up to 512 KiB; one build at a time (for all AI apps that use the same
  state folder); at least 3 s between builds; at most 20 builds per 10 minutes; building pauses for 10 minutes after 3 failed
  builds in a row or 5 failed builds among the last 10, and each further pause doubles (up to 5
  hours) until a build succeeds (two in a row after a 5-of-10 pause). Failed requests also stay
  at or below 40% of the requests of the last 24 hours (10 failures are always allowed).
- This server stops waiting for a build after 55 seconds (many AI apps give up on a tool call
  after 60 s); the user can allow up to 120 s with TYE_BUILD_TIMEOUT_S. Keep recipes lean.
  crownGear, herringbone, internalGear, bevelGear and thread can take minutes in ty\e (warning
  C-HEAVY): prefer spurGear or helicalGear when the exact form is not needed. Real cut threads
  (tapped holeStd, tapThread, extThread) are slow too: keep to one or two per build.
- Each build uses the user's ty\e API key, which needs a Pro or Max plan, or an organisation
  account with API access (Business, Science or Security).
- After 30 builds in a row that failed at ty\e, building stops for up to 7 days (error code
  PAUSED_LOCAL). Fix the cause; topic errors lists the codes.

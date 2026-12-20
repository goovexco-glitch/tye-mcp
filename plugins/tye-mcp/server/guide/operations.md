# Operations

One line per op, params exactly as the ty\e grammar writes them (`?` = optional). Units mm,
angles degrees. For standard parts (gears, bearings, fittings, crankshaft, camshaft, impeller,
thread, spring, sprocket, wheel) see topic generators. Placement rules: topic placement.

## Constructive (no inputs)

    box       {dx, dy, dz, x?, y?, z?}            corner at (x, y, z), extends +dx, +dy, +dz
    cylinder  {r, h, x?, y?, z?, axis?: "x"|"y"|"z"}   base centre at (x, y, z), height along +axis
    sphere    {r, x?, y?, z?}
    cone      {r1, r2, h, axis?: "x"|"y"|"z", x?, y?, z?}
              frustum: r1 = base radius, r2 = top radius, r2: 0 = a sharp point
    torus     {R, r1, x?, y?, z?}   R = ring centre radius, r1 = tube radius
              NOTE: in the ty\e app build code the tube radius is read from rt (or r2) and r1 is
              used only when R is missing (default tube radius 3). Give rt too: {R, r1, rt}.
    extrude   {points: [[x,y]... closed loop, at least 3 corners], height, x?, y?, z?,
               plane?: "front"|"top"|"right"|"vert", onPlane?: {origin: [x,y,z], normal: [x,y,z]},
               holes?: [[[x,y]...]]}
              plane "front" (default): profile in world XY, pushed along +Z; "top": along +Y;
              "right": along +X; "vert" (or "xz"): along -Y. Where the 2D points land: topic
              placement. Anything else needs onPlane.
              Profile sugar for extrude, boss and cutExtrude (expanded by ty\e before the build):
              mirror: "x" | "y"   points are a HALF profile with both ends on the axis; it is
                        reflected (x -> -x, or y -> -y) and closed; 2 points are enough
              offset: d           grows the closed profile outwards by d mm (negative shrinks)
              cornerR: r | [r...] rounds every corner (or corner i = points[i]; 0 or a missing
                        entry stays sharp) with an exact tangent arc. ty\e cuts r so the arc
                        uses at most 49% of the shorter edge next to the corner (C-CORNER-R)
              Order: mirror, then offset, then cornerR. Not combined with wire.
    revolve   {points: [[x,y]...], angle, axis?: "x"|"y"|"z", x?, y?, z?}
              turned parts: points are [x = radius, y = along the axis], axis "y", angle 360
    loft      {sections: [{points: [[x,y,z]...]}, ...], ruled?: true}
              twist or helix: rotate each section about Z and raise z
    revolveZ  {profile: [[R,z], ...], facets?: 48}
              solid of revolution about Z from a meridional profile (radius, height); smoother
              than revolve for a curved silhouette (hub, vase)
    gearInvolute {module, teeth, width, bore}   true involute flank; finer than spurGear
    sweepPath {profile: [[x,y]... closed], path: [[x,y,z]...], scaleEnd?: 1, twist?: 0}
              pipes, ducts, cooling channels; scaleEnd tapers, twist in degrees over the length
    freeformLoft {sections: [{spline: [[x,y]... closed control points], z, scale?, rot?}, ...],
               samples?: 48, ruled?: false}
              smooth spline sections; 5-12 control points per section, 3-6 sections. Not for a
              whole impeller or fan wheel (use impeller).
    latticeFill {cell: 10, strut?, clip?: true}  inputs: ["tip" or body index] (optional)
              grid strut lattice clipped to the input body; without an input give
              params.bbox: {min: [x,y,z], max: [x,y,z]}. Grid struts only, no TPMS or gyroid.

## Freeform surfaces (Pro tier, no input body)

    nurbsSurf  {grid: [[[x,y,z]...one row...], ...more rows...], thickness, thickenDir?: 1|-1}
               B-spline surface through 3-6 rows x 3-6 columns, thickened into a shell
    sheetMetal {thickness, width, segments: [len, len, ...], bends: [{angle, radius}, ...]}
               N panels need N-1 bends; angle sign = fold direction; see topic placement
    boundaryBoss {dir1: [[[x,y,z]...], [[x,y,z]...]], dir2: [[[x,y,z]...], [[x,y,z]...]],
               thickness, rows?: 12, cols?: 12}
               dir1 = two curves one way, dir2 = two curves across them; all four must MEET AT
               THE CORNERS (a gap is refused with the measured distance)
    boundaryCut  {same params as boundaryBoss}  inputs: [body]   subtracts that solid
    fillPatch  {boundary: [[x,y,z]... closed 3D loop], thickness?}
               omit thickness to keep a bare surface for sewSolid
    guidedLoft {points: [[x,y]... closed profile], path: [[x,y,z]... spine],
               guide: [[x,y,z]... rail]}

## Add or cut on an earlier body (inputs: [bodyIndex])

    boss       {points: [[x,y]...], depth, x?, y?, z?, onPlane?: {origin, normal}}   raised pad
               without onPlane: profile in world XY at height z (default 0), depth along +Z
               (negative = -Z), default 20; the same holds for cutExtrude
    rib        {profile: [[x,y]...], thickness, height, plane?: "front"|"top"|"right"}
               stiffening web: the profile is an OPEN centre line widened by thickness
    cutExtrude {points: [[x,y]...], depth, x?, y?, z?, onPlane?: {origin, normal}}   pocket
    cutRevolve {points: [[x,y]...], angle, axis}   profile in z = 0; axis "x" or "y" only
    transform  {tx?, ty?, tz?, rx?, ry?, rz?, sc?}  inputs: [body]
               move / rotate (degrees, about axes through the origin, right-hand rule: rz +90
               sends +X to +Y) / scale (about the origin, sc > 0). The only way to reposition
               a finished body or turn a generator.
    tapThread  {D, L, pitch, x, y, z?}  inputs: [body]   real cut internal thread in a hole
    extThread  {D, L, pitch, x, y, z?}  inputs: [body]   real cut external thread on a shaft
               axis +Z through (x, y), from z (default 0) up for L; without x and y the thread
               is cut at the world origin. For a tapped hole prefer holeStd type tapped (C-HEAVY)
    splitBody  {axis: "x"|"y"|"z", at, gap}  inputs: [body]   cut in two, halves gap apart
               (gap 0 is refused)
    filletEdgeVar {edgeId, r1, r2}  inputs: [body]   needs an edge id: not usable from here
    sweepCut   {profile: [[x,y]... closed], path: [[x,y,z]...], scaleEnd?: 1, twist?: 0}
               inputs: [body]   groove that follows a curve
    loftCut    {sections: [{points: [[x,y,z]...]}, ...], ruled?: true}  inputs: [body]
    hole       {cx, cy, dia, depth, top?, cboreDia?, cboreDepth?, cskDia?,
               onPlane?: {origin, normal}}   dia and depth are required
               without onPlane: drills straight down (-Z) at (cx, cy) from the highest surface
               of the body above that point (top only when nothing is above); topic placement
    holeStd    {size: "M8", type: "clearance"|"tapdrill"|"tapped"|"counterbore"|"countersink",
               depth, cx?, cy?, top?, z?, onPlane?: {origin, normal}}  inputs: [body]
               size: M2 M2.5 M3 M4 M5 M6 M8 M10 M12 M14 M16 M20 M24 M30 M36 (ISO coarse);
               other sizes: use hole with dia. type aliases: through = clearance, drill =
               tapdrill, tap = tapped, cbore = counterbore, csk = countersink. depth is
               required. clearance M6 = 6.6 (not 6.0); tapdrill = drill for a thread; tapped =
               a real cut thread (slow); counterbore = clearance + socket-head counterbore;
               countersink also needs cskDia. Prefer holeStd whenever a thread size is named.
               tapped WITHOUT onPlane ignores top: the thread runs from z (default 0) UP for
               depth, so set z = top - depth. tapped ON onPlane ignores cx and cy: origin is
               the hole centre, cx = cy = 0 (C-TAP-PLANE). Threads are slow (C-HEAVY).
    draft      {angle, from?: "bottom"|"top"}
    patternLinear   {count, dx, dy, dz}               inputs: [INTEGER index]
    patternCircular {count, angle, cx?, cy?, cz?, ax?, ay?, az?}   inputs: [INTEGER index]
    mirror     {axis: "x"|"y"|"z", cx?, cy?, cz?, keep?: true}   inputs: [body]
               mirrors across the plane normal to axis through (cx, cy, cz). keep true (the
               default) fuses the original and the copy into one body; keep false gives the
               copy only. A body that crosses the mirror plane is refused (a failed build): put
               the plane at the body's face, e.g. cx = the x of the face to mirror about.

Patterns duplicate a solid body; they cannot subtract. A pattern of a holeStd, cut, cutRevolve,
sweepCut, loftCut or boundaryCut, and a patternLinear of a hole or cutExtrude, copy the drilled
body and fill the cuts back in (error C-PATTERN-CUT). The ty\e app rewrites a patternCircular
of a hole or cutExtrude into separate cuts turned about the world Z axis (warning
C-PATTERN-REWRITE); whether /cad/step does the same is UNCERTAIN. For a bolt circle, write one
hole or holeStd feature per bolt, each with inputs [previous feature], and compute cx, cy
yourself: cx = PCD/2 * cos(a), cy = PCD/2 * sin(a).

## Combine two earlier bodies (inputs: [a, b])

    fuse     union of a and b
    cut      a minus b
    common   intersection of a and b
    sewSolid    inputs: [patch, patch, ...]  {solid?: true, tol?}   (Pro) stitch fillPatch /
                nurbsSurf patches that share edges into one shell or solid
    moldTooling inputs: [part]  {parting: "x"|"y"|"z", margin}   (Pro) core and cavity plates

## Edit-only ops (need face or edge ids; the checker refuses them: C-NOPICK, C-SELECTOR)

For a round on a new part use cornerR on the extrude, boss or cutExtrude profile (exact
tangent arcs); for a chamfer, cut the corner off in the profile points.


    filletEdge {edgeId, radius}, chamferEdge {edgeId, distance}, fillet {faceId, radius},
    shell {faceId, thickness}
These exist for editing the part on screen in the ty\e app. Ids from this server's point of view
are guesses. Do not use them in new parts.

## Ops that are not in the guide (the checker warns or refuses)

- import: needs a file uploaded inside the ty\e app; refused by the checker.
- gearHelical: use helicalGear (gearHelical timed out in ty\e's tests).
- union: ty\e's pipe-union fitting generator (ID, OD, length, hexAF), not a boolean. Use fuse to
  combine bodies.
- blade, slice, sweep: not described here; check the result if you use them.
- sci* and sec* ops and cfdDomain: limited to authorised organisations; expect a refusal.

## Rules (from the ty\e grammar)

- Decompose the target into the fewest features that reproduce its real geometry.
- Reference earlier features by their array index in "inputs".
- fillet / chamfer / shell need interactive edge picking: do not emit them; leave edges sharp
  or round profile corners with cornerR.
- A dedicated generator already builds the complete part (teeth, rolling elements, blades,
  thread, lobes). Emit only that one feature, plus a central bore hole if needed.
- Every boolean needs "inputs": [a, b] where a and b are indices of two earlier features that each
  already build a real solid. Not supported: a missing, empty, out-of-range or not-yet-built input.

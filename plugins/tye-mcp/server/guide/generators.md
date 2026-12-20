# Generators

One feature builds a whole standard part. Preferred: these generators, not a part faked from
primitives (a stack of cylinders is wrong). Emit only the one generator feature, plus a central
bore hole if the part needs one. x?, y?, z? place it. Not supported: an axis param: ty\e's app build
code passes no axis to any generator, so axis is ignored (checker error C-GEN-AXIS). To turn a
generator, add a transform after it (rx / ry / rz in degrees, inputs [its index]).
Params are written exactly as the ty\e grammar writes them; units mm, angles degrees.

## Where each generator sits (ty\e app build code)

- Built about the Z axis at (x, y, z): gears, worm, bearings, chainSprocket, wheel, coupling,
  cap, reducer, thread, spring, crankshaft, camshaft, impeller.
- spurGear: the gear is a prism from z to z + width. keyway?: true (width 0.25 x bore) or a
  width in mm cuts a key slot in the bore on the +Y side, so do not cut one by hand.
  pressureAngle? (degrees) sets the tooth flank angle.
- rack: runs along X, teeth point +Z, width along +Y.
- tee, cross, valveBody: the run lies along X centred on (x, y); the tee branch points +Z.
- elbow: bends in the XZ plane.
- tee and reducer also take thread?: true for threaded ends (threadPitch?, threadLen?); the
  client passes these on, the result is not checked here.
- herringbone ignores x, y, z (built at the origin): move it with transform.
- internalGear ignores z (the build code reads pz): give pz, or move it with transform.

## Engine parts

    crankshaft {cylinders, main_d, pin_d, stroke, web_t?, counterweight?: true, ends?: true}
      N main journals coaxial on Z, N crank pins offset by stroke/2 and clocked to the firing
      order, webs and counterweights, one solid. Use it for ANY inline or V engine crankshaft.
    camshaft {lobes, cylinders, journal_d, base_d, lift, lobe_w, flange?: true}
      base-circle shaft, bearing journals, N cam lobes clocked to the valve timing, optional front
      flange, one solid. Give the lobe count, or cylinders for 2 lobes each.

## Gears (module and teeth set the tooth size; bore = shaft hole)

    spurGear     {module, teeth, width, bore}
    rack         {module, teeth, width, length}
    helicalGear  {module, teeth, width, bore, helix}
    bevelGear    {module, teeth, width, bore, coneAngle}
    internalGear {module, teeth, width, rim}
    herringbone  {module, teeth, width, helix}
    worm         {module, starts, length}
    wormWheel    {module, teeth, starts, wormDia, width}
    crownGear    {module, teeth, width, bore, spiralAngle}
      face gear: teeth on the flat annular face, driven by a spur pinion at 90 degrees;
      spiralAngle 0 = straight teeth; hand: "left" | "right" for a curved crown wheel
    gearInvolute {module, teeth, width, bore}   (see topic operations; true involute flank)

## Rolling bearings (od = outside diameter, bore = shaft diameter)

    thrustBearing {od, bore, height}
    needleBearing {od, bore, width}
    taperedRoller {od, bore, width, coneAngle}

## Pipe fittings (od = outside diameter, id = bore)

    elbow     {od, id, bendR, angle}
    tee       {od, id, runL, branchL}
    cross     {od, id, runL}
    reducer   {OD1, OD2, ID1, ID2, length}   upper case: lower-case od1 etc. are ignored
    coupling  {od, id, length}
    cap       {od, id, length}
    valveBody {od, id, length}

## Other machine parts

    chainSprocket {teeth, pitch, roller, bore, width}   pitch = chain pitch, roller = roller dia
    wheel  {dia, width, boltN, boltPCD, boreDia, spokes}   road / vehicle wheel
    thread {dia, length, pitch}                          external screw thread
    spring {od, wire, length, pitch}                     helical coil spring

## Impeller (turbomachinery, condensed)

    impeller {style, hubStyle, OD, blades, height, backsweep, twist, hand?, hubR, thickness,
              boreD, bossD, bossH, boltCount, boltPCD, boltD, rootHeight?, tipHeight?, trimOD?}

A whole fan, pump, turbine or compressor wheel in one feature. Not supported: blades built by hand
from extrude + pattern, straight fins or loft ribbons.

- Required: thickness (blade thickness, mm). The default is 6% of the tip radius, far too fat
  on a big wheel; blades then overlap and the build aborts. Blades must fit:
  thickness < 2*PI*hubR/blades.
- boreD, bossD, boltPCD, boltD are diameters. bore and hubR are radii. Preferred: the D-names.
- blades = blade count; backsweep = spiral wrap in degrees (0 = straight radial paddle, negative
  = forward-curved); twist = blade lean in degrees; rootHeight / tipHeight = blade height at hub /
  rim. hand: "left" mirrors the sweep; only pass it when asked for the opposite hand.
- trimOD: true clips blade tips back to OD (a large twist otherwise throws tips outside OD).
- style: "centrifugal" (default: cone hub, backswept twisted blades) | "radial" / "fan" /
  "backward" (flat back-plate, raised boss, bolt circle, constant-height backswept blades) |
  "paddle" / "straight" | "forward" / "sirocco" (squirrel cage) | "pump" (shrouded
  backward-curved) | "turbine" | "axial" / "propeller" | "compressor" / "turbo".
- hubStyle: "cone" | "dome" | "disc". On any hubStyle: bossD / bossH = raised flat mounting face
  (boss: false to omit); boltCircle: {count, pcd, d} or boltCount / boltPCD / boltD; boreD =
  central through bore. A radial-turbine wheel with a bolted face = hubStyle "dome" + bossD /
  bossH + bolt circle (not style "turbine", whose preset is a flat back plate).
- Flat-plate extras: discT, bladeStart (0-1 of the radius), frontRing + ringW / ringT, shroud +
  shroudT, splitters.
- Blade angles: beta1 / beta2 (degrees) = metal angles at hub and rim; pass them instead of
  backsweep when blade angles are stated. thicknessTip tapers the blade; leRound: true rounds the
  leading edge.
- Meridional contour: hubProfile: [[radius, z], ...] replaces hubStyle (then height = blade
  height); shroudProfile does the same for the front cover. One z per radius; a bad contour is
  refused.
- Blade root fillets are automatic (radius max(0.8, 0.6*thickness)); rootFilletR changes it,
  rootFilletR: 0 removes it, rootWrap: false stops the wrap.
- Axial extras: hubD / hubHeight, chord / tipChord, pitch / pitchTip (degrees from the disc
  plane), skew, thickness / thicknessTip.
- Turbo / jet compressor wheel: style "compressor": {OD, blades, wrap, bore, eyeTipR?, eyeHubR?,
  height?, exitHeight?, beta1?, beta2?, thickness?, splitters?}. No bolt circle, derived boss,
  ignores twist (uses lean). For a bolted face use hubStyle "dome" instead.

```json
{"features": [{"op": "impeller", "params": {"style": "radial", "OD": 160, "blades": 8, "height": 20, "backsweep": 30, "twist": 0, "hubR": 30, "thickness": 3, "boreD": 12, "bossD": 40, "bossH": 6, "boltCount": 4, "boltPCD": 28, "boltD": 4}, "label": "cooling fan"}], "name": "cooling_fan"}
```
(Example values chosen for illustration; 3 < 2*PI*30/8 = 23.6, so the blades fit.)

## Pro tier

In the ty\e app these need the Pro tier: helicalGear, bevelGear, internalGear, crownGear,
boundaryBoss, boundaryCut, sheetMetal, herringbone, worm, wormWheel, thread, spring, crankshaft,
camshaft (grammar text). The ty\e API itself needs a Pro or Max plan, or an organisation
account with API access (Business, Science or Security). /cad/step can also refuse a single op
for this account (an HTTP 403 that names a tier or an authorised organisation, topic errors);
which ops each account may build is not listed here.

# Errors

## HTTP answers from ty\e (POST /cad/step) and what to do

| status | meaning (the /api page; 401 and 403 as ty\e answers since 2026-12-03) | what to do |
|---|---|---|
| 200 | STEP file (application/step); headers X-Tye-Faces, X-Tye-Bodies, X-Tye-Build-Ms (this server also keeps X-Tye-Engine and X-Tye-Valid when sent) | open the saved file. A DXF reply (sheetMetal with dxf true) is not saved |
| 400 | bad request (no recipe/features, bad JSON) | run tye_check_recipe; fix the request |
| 401 | missing or invalid API key: wrong, regenerated, or the account is not active (rarely, ty\e could not check the key at that moment; never the plan) | put the current key from ty\e Settings > API in the key file (only TYE_API_KEY set: in TYE_API_KEY, then restart the app; extension: Configure); a regenerated key replaces the old one at once |
| 403 | the key is real but the account has no API access now (message "Plan downgraded to Free"; another message or an error page may come from the network or a proxy); or, when the message names a tier or an authorised organisation, an operation this account may not use | access: the ty\e API needs a Pro or Max plan, or an organisation account with API access (Business, Science or Security); the same key works again once access is restored, no new key needed (this server waits 10 minutes before it sends that key again). Operation: remove it; the key is fine and is not refused |
| 413 | request larger than ty\e accepts | use fewer or simpler features |
| 422 | the recipe failed to build (or, with a list of fields, a field had the wrong type) | fix the most likely feature (list below) before building again |
| 429 | rate limit, daily limit or a block (key or address); Retry-After says how long to wait | wait; this server retries once only for short waits |
| 500 | internal error, transient | try again later |
| 503 | build service busy | wait a minute; this server retries once for short waits |
| 507 | ty\e is short of storage | try again later |

The 422 detail is often generic ("build failed", since July 2026), so the cause is not named. The
checker already passed, so the cause is usually geometric: a boolean whose bodies do not overlap, a
hole or cut that misses the body, a self-intersecting profile, or sizes a generator cannot make.
Fix the most likely feature (list below) before the next build. Do not probe by building again:
after 3 failed builds in a row this server pauses (see below).

ty\e counts failed requests per API key when it accepts the key, else per network address. If many
fail, ty\e blocks the key, or ty\e blocks that address for a while, which also stops the ty\e web
app for everyone on that address. This server's limits are meant to avoid both; they cannot see
other programs that use the key or other computers.

## Error codes

Every error result starts with a code in square brackets, for example [RATE_LIMITED]. Tool results
are written in English. One action per code:

| code | what happened | what to do |
|---|---|---|
| RECIPE_INVALID | the recipe has checker errors, or ty\e refused its shape (HTTP 400, 413, a 422 field list, a DXF reply) | run tye_check_recipe, fix what it reports, then build again |
| BUILD_FAILED | ty\e could not build the geometry (HTTP 422) | fix the most likely feature (list below) before building again |
| OP_NOT_ALLOWED | ty\e refused one operation for this account (HTTP 403); the key is fine | remove the operation the message names |
| ACCOUNT_NOT_ELIGIBLE | the account has no API access now (HTTP 403) | the user restores API access; the same key then works again |
| AUTH_EXPIRED | ty\e did not accept the key (HTTP 401) | the user puts the current key from ty\e Settings > API where the message says |
| NO_KEY | no API key is set | the user sets the key where the message says; the AI app never needs to see the key |
| KEY_FORMAT | the key does not look like gx_..., or the key file cannot be read | the user fixes the key file or setting |
| BUSY | another build is running, ty\e is busy (HTTP 503), or the checker queue is full | wait, then try again |
| RATE_LIMITED | the local limit (20 builds in 10 minutes) or ty\e's rate limit (HTTP 429) | wait the stated time |
| QUOTA_DAILY | ty\e's daily limit (HTTP 429) | try again after the stated time |
| ADDRESS_BLOCKED | ty\e has blocked this network address for a while (HTTP 429) | do not retry before the stated time |
| KEY_BLOCKED | ty\e has blocked this API key for a while (HTTP 429) | do not retry before the stated time; fix the cause first |
| CONFIG_INVALID | a setting is not valid: base URL, proxy, CA file or output folder | the user fixes the setting the message names |
| INVALID_ARGUMENT | the tool arguments are not valid (also an unknown guide topic, or a build inside a JSON-RPC batch) | fix the call; the same call gives the same answer |
| INSTALL_BROKEN | a file of the installed package is missing | reinstall tye-mcp |
| PAUSED_LOCAL | this server paused building: failed builds in a row, the 24-hour error budget, or the long-run stop after 30 builds in a row failed | fix the recipe with tye_check_recipe and this guide; building resumes at the stated time |
| UNREACHABLE | the request could not reach ty\e (DNS, connection, proxy or certificate); the key was not sent | the user checks the network as the message says |
| TIMEOUT | the build took longer than the build budget | try a simpler recipe or try again later |
| OUTPUT_UNWRITABLE | the output folder cannot be written | the user allows writing or picks another folder |
| DISK_LIMIT | too little free disk space, or the daily 2 GiB of STEP files was reached | the user frees space; the daily limit ends tomorrow |
| UPSTREAM_ERROR | any other answer from ty\e (HTTP 500, 507 and others), a reply that is not a STEP file, or a reply that is too big | try again later |

## Refusals by this server (nothing was sent)

- Not sent: the recipe has errors. Fix what tye_check_recipe reports.
- No ty\e API key is configured / the key does not look like a ty\e key. The user must save the
  key in a file and set TYE_API_KEY_FILE in the host configuration, or, for the Claude Desktop
  extension, paste it in Settings > Extensions > tye CAD (local) > Configure.
- Another build is running. Wait for it, then call tye_build_step again.
- Build limit reached (20 builds in 10 minutes). Wait the stated seconds.
- Building is paused until HH:MM: after 3 failed builds in a row, after 5 failures among the last
  10 builds, or because ty\e asked to wait (HTTP 429 or 503). The first pause is 10 minutes;
  each further pause without a successful build in between doubles (20, 40 ... up to 5 hours).
  A successful build resets it; after a 5-of-10 pause it takes two successful builds in a row.
  The checker and this guide still work; use the pause to fix the recipe.
  A build cancelled by the AI app after it was sent still counts (its answer is recorded).
- Building is paused because N of the last M requests in 24 hours failed: the error budget.
  Failed requests must stay at or below 40% of the requests sent in 24 hours (10 failures are
  always allowed); it opens again as old requests leave the window.
- This API key was refused: after a 401 or 403 the same key is not resent for 10 minutes, also
  by other apps on this computer that use the same state folder. A changed key file is used at
  once (TYE_API_KEY: after a restart of the app). After a 403 the same key works again once the
  account's API access is restored.
- Not enough free disk space: checked before anything is sent. A reply that could not be saved
  counts as a failed build.
- Daily limit: this server saves at most 2 GiB of STEP files per day and keeps 1 GB of the disk
  free.
- 30 builds in a row failed at ty\e: building stops until 7 days after the last failure (or until
  a person ends the stop after fixing the cause). Fix the recipe, the key or the plan first.
- Could not reach ty\e (UNREACHABLE): nothing was sent and nothing is counted. After 3 in a row
  this server waits 60 seconds before trying again.

## Checker codes (tye_check_recipe)

Errors (must be fixed): C-BLOCK (recipe text needs exactly one tye-cmd block), C-JSON (block is
not valid JSON), C-ACTION (action must be solid), C-EMPTY (no features), C-MAX (over 300
features), C-FEAT (item is not an object), C-OP (no op name), C-OP-UNKNOWN (op not known),
C-OP-IMPORT (import cannot be used), C-PARAMS (params not an object), C-NUM (NaN or Infinity),
C-REQ (required param missing), C-INPUTS (inputs not an array), C-INPUT-TYPE (input names no
feature), C-INPUT-RANGE (index out of range), C-INPUT-FWD (index not built yet), C-BOOL-2
(boolean without two inputs), C-MOD-FIRST (modifier as the first feature), C-MOD-SEL (face or
edge id without inputs), C-MOD-NOINPUT (modifier must name its input), C-PATTERN-TIP (pattern
with "tip"), C-SHEET-BENDS (N panels need N-1 bends), C-SIZE (body over 512 KiB), C-VARS (vars
not an object), C-FORMULA (formula uses a name that is not in vars), C-IMPELLER-FIT (blades do
not fit), C-GEN-AXIS (axis on a generator), C-AXIS (axis not "x", "y" or "z"), C-PLANE
(unknown extrude plane), C-POINTS (profile points are not 3 or more [x, y] pairs),
C-HOLESTD-SIZE (size not in the ISO table), C-HOLESTD-TYPE (unknown holeStd type),
C-HOLESTD-CSK (countersink without cskDia), C-TAP-TOP (tapped holeStd placed by top),
C-TAP-PLANE (tapped holeStd on onPlane with cx or cy: it is built at origin),
C-HOLESTD-CBORE (counterbore for a size without socket-head data; only M3-M12, M16, M20; use hole
with cboreDia and cboreDepth), C-POS-SIZE (a size such as box dx, cylinder r or h, hole dia or
depth, holeStd depth or a count is 0 or less), C-SHEET-DXF (sheetMetal dxf true returns DXF, not
STEP), C-VARS-KEY (a vars name that is not a plain identifier while formulas are used),
C-PATTERN-CUT (a pattern of a hole or cut copies the drilled body), C-SELECTOR (face or edge
id), C-NOPICK (fillet, chamfer or shell).

Warnings (may be fine): C-OP-UNDOC (op not in this guide), C-EXTRA-KEY (ignored feature key),
C-REQ-HINT (a param the guide normally gives; a thread without x and y), C-POS (value should be
> 0), C-LARGE (value over 10000 mm), C-MOD-TIP (modifier applied to the previous feature),
C-TORUS-RT (torus tube radius given only as r1), C-VARS (a
vars value that is not a number), C-PARAM-UNKNOWN (a param the op does not read, often a
misspelling such as radius for r), C-UNUSED (a body that no later feature uses), C-HEAVY (an op
that can take minutes in ty\e: crownGear, herringbone, internalGear, bevelGear, thread,
gearHelical, and real cut threads), C-MBD (mbd in the block is not sent), C-PATTERN-REWRITE
(ty\e turns a patterned hole about the world Z axis), C-CORNER-R (cornerR cut to fit),
C-CUT-SIGN (cutExtrude on onPlane with a positive depth).

## Common build failures

- Boolean inputs: fuse / cut / common without inputs [a, b], or an input that is not a solid.
- Modifier without inputs: transform, mirror, patterns, holeStd and others must name the body.
- Forward reference: an input index equal to or after the feature's own index.
- Acting on a stale body: after a hole or cut the new body is that feature's index; a later
  feature that names the original box ignores the hole.
- Unknown op names, or params under the wrong key (for example "radius" where the op wants "r").
- mirror of a body that crosses the mirror plane: put the plane at the body's face.
- Impeller: blades too thick (thickness must be < 2*PI*hubR/blades) or no thickness given.
- sheetMetal: the number of bends is not one less than the number of segments.
- boundaryBoss / boundaryCut: the four curves must meet at the corners; a gap is refused.
- cutExtrude on a face with a positive depth along the outward normal removes nothing.
- A build that returns more than 1 body: a feature is not joined to the rest (C-UNUSED).
- Clearance holes: use holeStd type "clearance" for ISO sizes (M6 = 6.6) instead of guessing.
- Generators decorated with extra extrude / loft features to carve teeth or blades: they fail.
  Emit the generator alone.
- Very large values: lengths are millimetres (a 2 m part is 2000, not 2).

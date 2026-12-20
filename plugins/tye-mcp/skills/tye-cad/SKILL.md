---
name: tye-cad
description: Use when the user asks for a 3D CAD part, a solid model or a STEP file and the tye tools (tye_recipe_guide, tye_check_recipe, tye_build_step) are available.
---

# Designing parts with the tye tools

## The four tools

- `tye_recipe_guide`: one topic of the recipe guide (overview, operations, generators, placement,
  examples, errors). No network.
- `tye_check_recipe`: checks a features list on this computer. No network.
- `tye_build_step`: sends a checked recipe to ty\e and saves the STEP file. This is the only tool
  that uses the network.
- `tye_list_builds`: lists the saved STEP files. No network.

## Flow

1. Call `tye_recipe_guide` with the topic overview. Read other topics when the part needs them.
2. Write the features list.
3. Check it with `tye_check_recipe`.
4. Fix every error and check again.
5. Build it with `tye_build_step`.
6. Report the saved file path, its size, and how to open it: in ty\e with Import STEP in the CAD
   workspace, or in another CAD program with its STEP import.

## Units

Lengths are millimetres. If the user gives sizes in inches, convert them to millimetres
(1 in = 25.4 mm). holeStd sizes are ISO metric; for inch screws, use hole with the diameter in mm.

## Names

Use Latin letters in the part name. Transliterate names in other scripts. Other characters become _.

## Error codes

Error results start with a code in square brackets.

- `[PAUSED_LOCAL]`, `[ADDRESS_BLOCKED]`, `[KEY_BLOCKED]`, `[RATE_LIMITED]` or `[UNREACHABLE]`: do not
  retry. Give the user the time from the message.
- `[OP_NOT_ALLOWED]`: remove the operation that the message names, then check and build again.
- `[NO_KEY]` or `[AUTH_EXPIRED]`: ask the user to run `/plugin configure tye-mcp@tye`, enter
  the key, and restart Claude Code.
- Other codes: the recipe guide topic errors gives one action for each code.

## The API key

The AI app never needs to see the key; do not paste it into the chat. Do not ask the user for the
key, and do not handle it. The user enters it in the plugin settings.

## When the tools are absent

In claude.ai chat and in Cowork the tye tools are not available. Building needs Claude Code or
Claude Desktop with tye-mcp. Say so; do not promise a build.

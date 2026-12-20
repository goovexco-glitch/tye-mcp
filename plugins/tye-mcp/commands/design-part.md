---
description: Design a solid CAD part with the tye tools and save it as a STEP file
argument-hint: <the part to design, with sizes in mm>
---

Design this part with the tye tools: $ARGUMENTS

1. Read the recipe guide with tye_recipe_guide (topic overview first, other topics when needed).
2. Write the features list in millimetres. Convert inches to millimetres (1 in = 25.4 mm).
3. Check it with tye_check_recipe and fix every error.
4. Build it with tye_build_step. Use a short part name in Latin letters.
5. Report the saved file path, its size, and how to open it.

If a result starts with [PAUSED_LOCAL], [ADDRESS_BLOCKED], [KEY_BLOCKED], [RATE_LIMITED] or
[UNREACHABLE], do not retry. Tell the user the time from the message.

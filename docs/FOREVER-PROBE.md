# What the Forever client was measured to do

Measured with `Tools/LibForeverRecipesProbe` (a ForeverProbe module, `/fp steps lfr yield`). It
never ships: consumers' `.pkgmeta` ignores `Tools/` (README).

## How many items a recipe makes (#11), 1.60.1.71309, 2026-12-08

`C_TradeSkillUI.GetRecipeSchematic(spell, false)` was read for each of the 2,211 recipes, once
with no profession window open and once with Enchanting's open. Its `quantityMin`,
`quantityMax`, `outputItemID` and `recipeType` were compared with SpellEffect 71309 (effect 24,
Create Item) and `forever-recipes-2026-12-08.tsv`.

- **It answers for every recipe, with or without a profession window.** 2,211 schematics, no
  nil, no error, and the two passes are identical, for recipes of professions the character
  doesn't have as well.
- **Base points are the count made.** All 1,920 recipes with base points of 1 or more and no
  Variance have `quantityMin == quantityMax ==` base points (1,832 make 1; Crafted Light Shot,
  3920, makes 200).
- **Base points 0 make 1.** All 73 recipes with base points 0 (43 Engineering, 29 Enchanting
  such as Minor Wizard Oil 25124, 1 Cooking) have `quantityMin == quantityMax == 1`.
- **A Variance is a range around the base:** from base × (1 − Variance / 2) to
  base × (1 + Variance / 2). All 7 such recipes are Engineering:

  | Base | Variance | Client's min to max | Recipes |
  |---|---|---|---|
  | 2 | 1 | 1 to 3 | 3931, 3941, 8339 |
  | 3 | 0.667 | 2 to 4 | 3937, 3950, 3962 |
  | 3 | 1.333 | 1 to 5 | 3946 |

  The schematic gives the bounds only, not how the count is drawn between them.
- **The item matches.** For all 2,000 recipes whose TSV row names an item, `outputItemID` is
  that item.
- **The TSV misses 9 items the client gives,** each made 1 at a time:

  | Spell | Profession | Client's item |
  |---|---|---|
  | 2365 | Alchemy | 2460 |
  | 1250775 | Alchemy | 250326 |
  | 28461 | Blacksmithing | 22762 |
  | 28462 | Blacksmithing | 22763 |
  | 28463 | Blacksmithing | 22764 |
  | 1255241 | Cooking | 252683 |
  | 1270632 | Cooking | 263507 |
  | 1308182 | Engineering | 280309 (the TSV's `items` column says 280324) |
  | 1213638 | Mining | 234003 |

  Each has a Create Item effect for that item in SpellEffect 71309. The other 202 recipes the
  TSV lists with no item (33, and the 169 enchantments) have no `outputItemID`. Their
  quantities are 0, 1 or unrelated numbers (276, 65, 16, ...), so a quantity means a count only
  beside an item.
- `recipeType` is 1 for the 2,042 recipes that aren't enchantments and 3 for the 169
  enchantments, which are the library's 169 `enchant` records.

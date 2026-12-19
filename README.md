# LibForeverRecipes-1.0

The profession recipes of **World of Warcraft: Forever** (1.60.1, Interface 16001), as an
embedded LibStub library: one table every addon can share instead of each shipping its own copy.

For each recipe spell it holds:

| Field | What it is |
|---|---|
| `line` | the skill line id (171 Alchemy, 164 Blacksmithing, 333 Enchanting, ...) |
| `learn` | the skill it's learned at (nil when unknown) |
| `orange`, `yellow`, `green`, `grey` | the four difficulty thresholds |
| `makes` | the item it makes, or nil |
| `level` | that item's required level, or nil |
| `reagents` | `{ item, count, item, count, ... }` |
| `src` | where it's learned: letters from `t` trainer, `v` vendor, `d` drop, `q` quest, `f` fished, `p` pickpocketed, `c` crafted |
| `enchant` | true when the spell enchants an item |
| `station` | the spell focus it needs (1 Anvil, 2 Loom, 3 Forge, ...), or nil |
| `tools` | `{ category, ... }`: the totem categories of the tools it needs (Blacksmith Hammer, Arclight Spanner, the Runed rods, ...), or nil |
| `toolitems` | `{ item, ... }`: the items it needs as a tool (Flint and Tinder), or nil |
| `yield` | how many of `makes` one craft makes (1, 5, 200, ...), or nil when the count varies |
| `yieldrange` | `{ min, max }` when the count varies (Coarse Dynamite: `{ 1, 3 }`), or nil |
| `items` | `{ item, ... }`: the recipe items that teach it, or nil |
| `ilearn` | `{ item, skill, item, skill, ... }`: those of `items` that ask for another skill than `learn`, each with the skill it asks for, or nil |
| `favor` | its price in Merchant's Favor (currency 3402), or nil; `src` then has `v` |
| `cd` | the key of the cooldown it's on: `"Transmutes"`, `"Iron to Gold"`, `"Mithril to Truesilver"` or `"Mooncloth"`, or nil when none is recorded (see below) |

Ids and numbers only, no names: the client gives those in the player's own language
(`C_Item.GetItemNameByID`, `C_Spell.GetSpellName`). A station's and a tool category's names are
in the client's `SpellFocusObject` and `TotemCategory` tables (wago.tools, one per locale).

**`cd` is a key, not a name**, though it reads like one. It's the same in every language, and its
spellings never change within 1.0, so an addon can save or sync it. What to show is the addon's
own choice. For a cooldown only one recipe has, `C_Spell.GetSpellName(recipe.spell)` gives that
recipe's name in the player's language (11479: "Transmute: Iron to Gold" in English). Pass the
spell id, never the key. `"Transmutes"` covers several recipes, so it needs a text of your own.
- Recipes with the same `cd` share one cooldown, but not its length: from 10 minutes to 47 hours
  for the transmutes.
- Only cooldowns of 10 minutes or more are recorded, so nil doesn't mean the recipe has none.
- The time left comes from the client.

## Embedding it

In your `.pkgmeta`:

```yaml
externals:
  Libs/LibForeverRecipes-1.0:
    url: https://github.com/Spotnick2/LibForeverRecipes
    tag: r10

ignore:
  - Libs/LibForeverRecipes-1.0/tests
  - Libs/LibForeverRecipes-1.0/Tools
  - Libs/LibForeverRecipes-1.0/docs
  - Libs/LibForeverRecipes-1.0/CLAUDE.md
  - Libs/LibForeverRecipes-1.0/README.md
```

CurseForge's packager doesn't apply the library's own ignore list, so repeat it. Pin a tag: a
`commit:` pin builds nothing on CurseForge. Then, in your TOC, before your own files:

```
Libs\LibForeverRecipes-1.0\LibForeverRecipes-1.0.xml
```

## The API

```lua
local Recipes = LibStub("LibForeverRecipes-1.0")

local r = Recipes:Recipe(3308)       -- { spell = 3308, line = 186, makes = 3577, reagents = {2776, 1}, ... }
local spells = Recipes:Makers(3577)  -- { 3308, 11479 }: Gold Bar, smelted or transmuted
for spell, recipe in Recipes:Recipes() do ... end   -- every recipe, in spell order
Recipes:Source()                     -- { tsv = "2026-12-19", spellEffect = "1.60.1.71542", itemSparse = ...,
                                     --   spellEffectHotfix = 115195, itemSparseHotfix = 115169 }
Recipes:Revision()                   -- the active revision
```

- `Recipe`, `Makers` and `Source` return fresh tables: change them as you like.
- **Results are valid for one revision.** When another addon loads a newer copy, `Revision()`
  changes and the data with it: rebuild anything you derived from it.
- An item several recipes make has several makers, each with its own reagents and profession.
- Every call errors if the newest loaded copy didn't finish loading.
- Within 1.0 the API only grows: a newer revision is newer data, or a new function or field.

## Where the data comes from

`Tools/gen.py` writes everything below the marker line of `LibForeverRecipes.lua`, from the shared
references on the owner's machine (`C:\Projects\WoW\References\Forever`):
- `recipes\forever-recipes-<date>.tsv`, AltStable's recipe list (from Wowhead's Forever database
  and the client's own tables), stations and tools included. Its `ilearn` and `cd` columns came
  with 2026-12-19 (AltStable#719), so an older TSV stops `gen.py`;
- `db\forever-spelleffect-<build>.csv` (which spells enchant an item: effect 53; how many items
  a recipe makes: effect 24, Create Item) and `db\forever-itemsparse-<build>.csv` (required
  levels), the client's own tables from wago.tools, both at one build (`--build`, else the
  newest that has both). The TSV names no build, so the newest TSV goes with the newest tables,
  and `--build` needs `--tsv`, the TSV generated at that build.

**With Blizzard's server hotfixes** (#18). A build file is the table as the build shipped. The
server changes rows after that, and the client keeps those changes in its `DBCache.bin`: at
71427 a hotfix gave 71 made items their required level. So for each table `gen.py` asks the
shared tool which file to read, `wago.py where <table> --hotfix --build <build>`: the hotfix file
where a hotfix changed the table, else the build file. `Source()` names the push it read
(`spellEffectHotfix`, `itemSparseHotfix`); a key is absent when no hotfix file was read.

It stops (exit 2, nothing written) when a table has no hotfix check at that build, when the
client's cache, at that build, was written after the last check, or when the cache is there but
can't be read. Either way a hotfix could be missing. A check's time is `wago.py`'s `cacheMtime`
where its answer has it, else its `cacheWritten`, to the second. `gen.py` never runs the check itself; the error names the command, for example:

```
python -I C:\Projects\WoW\References\Tools\Wago\wago.py hotfixes spelleffect itemsparse --build 1.60.1.71427
```

`--no-hotfixes` reads the build files alone, and a table given by path (`--spelleffect`,
`--itemsparse`) is read as given.

A recipe's count comes from its Create Item effect for the item it makes, by the rule the
client's own `C_TradeSkillUI.GetRecipeSchematic` gave for all 2,000 such recipes on 71309
(`docs/FOREVER-PROBE.md`):
- no Variance: `yield` is the base points, and base points 0 make 1;
- a Variance: `yield` is nil, and `yieldrange` is base × (1 − Variance / 2) to
  base × (1 + Variance / 2): 7 Engineering recipes, such as Coarse Dynamite, 1 to 3. The client
  gives the bounds, not how the count falls between them, so the library doesn't pick one.

A recipe with neither makes no item, or has no Create Item effect for it.

```
python Tools/gen.py            # regenerate from the newest references
python Tools/gen.py --check    # exit 1 when the newest references change a record
pwsh tests/run.ps1             # syntax, the Lua and Python tests, and --check
```

## Licence

MIT. See `LICENSE`.

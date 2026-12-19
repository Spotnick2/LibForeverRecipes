# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

LibForeverRecipes-1.0: WoW Forever 1.60.1's profession recipes (Interface `16001`, Lua 5.1), as
an **embedded LibStub library** with no TOC. Single owner (Spotnick). It was made for Parse
Partout's guild crafters (ParsePartout #8, `docs/CRAFTERS.md` there, §3 is this library's plan,
reviewed with Codex to consensus); AltStable and Skilled move onto it later, each in its own issue,
comparing its old table with this one.

`README.md` is the contract. The library rules are `C:\Projects\WoW\References\Docs\EMBEDDED-LIBRARIES.md`
(LibGlass, `..\LibGlass`, is the model for this repo's layout).

## Layout

- `LibForeverRecipes-1.0.xml`: the entry point, `LibStub\LibStub.lua` then `LibForeverRecipes.lua`.
- `LibForeverRecipes.lua`: the code, then, below the marker line, the data `Tools\gen.py` writes.
  Never edit below the marker by hand.
- `Tools\gen.py`: the generator. Inputs are the shared references: the newest
  `References\Forever\recipes\forever-recipes-*.tsv` (AltStable's generator writes it), and
  `References\Forever\db\forever-spelleffect-<build>.csv` and `forever-itemsparse-<build>.csv`
  (the `wago-tools` skill) at one build, the newest with both, read with Blizzard's server
  hotfixes through `wago.py where <table> --hotfix --build <build>` (#18). An unknown profession,
  source word or malformed field stops it, and so does a missing or stale hotfix check (exit 2,
  with the `wago.py hotfixes` command to run). `gen.py` never runs that command itself.
- `Tools\LibForeverRecipesProbe`: the ForeverProbe module (`/fp steps lfr yield`, each recipe's
  `GetRecipeSchematic`); what it measured is in `docs\FOREVER-PROBE.md`, with the build.
- `tests\test_lib.lua` (plain Lua 5.1, no WoW mock: the library calls no client API),
  `Tools\tests\test_gen.py`, `tests\run.ps1` (both, and `gen.py --check`).

## Rules

- **The upgrade contract** (CRAFTERS.md §3, Codex F9): a newer copy refills `lib.data` in place,
  removes ids it no longer has, resets the `Makers` index, and sets `lib.ready = MINOR` on the
  file's last line. Every call checks `lib.ready` equals LibStub's active MINOR. Results are fresh
  tables, valid for one `Revision()`.
- **Record positions are only appended** within 1.0 (`FIELDS`). A new field is a new MINOR.
- **Each release is a tag `rN`** whose N is the file's MINOR. A data refresh is a new MINOR too.
- Facts only: ids and numbers (`src` is letter codes), never names. The one exception is `cd`
  (r10, #20): fixed English keys that AltStable saves and syncs. Never change a released spelling
  within 1.0.
- Mutation-test every new test.
- Every change goes through an issue and a PR. The owner merges.

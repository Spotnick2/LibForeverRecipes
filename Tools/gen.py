#!/usr/bin/env python
r"""Write LibForeverRecipes.lua's data from the shared references.

Inputs, under C:\Projects\WoW\References\Forever:
  recipes\forever-recipes-<date>.tsv  the recipe list AltStable's generator writes
                                      from Wowhead's Forever database and the
                                      client's own tables (id, profession, learn,
                                      colors, makes, source, ..., items, reagents,
                                      station, tools, toolitems, ilearn, cd); the
                                      newest. ilearn and cd came with 2026-12-19:
                                      an older TSV stops it
  db\forever-spelleffect-<build>.csv  the client's SpellEffect table (wago.py):
                                      which spells enchant an item (effect 53),
                                      and how many items a recipe makes
                                      (effect 24, Create Item)
  db\forever-itemsparse-<build>.csv   the client's ItemSparse table: the required
                                      level of the item a recipe makes

Both tables come from one build: --build, else the newest build that has both.
The TSV names no build, so the newest TSV goes with the newest tables, and
--build needs --tsv, the TSV generated at that build (Codex on #19). A recipe
spell missing from SpellEffect is no sign of another build: a TSV of
2026-12-08 lists 27 recipes the client never had (1252979, ...).

Blizzard's server hotfixes (#18). The build files are the tables as the build
shipped them; the server changes rows after that, and the client keeps those
changes in its DBCache.bin (71427's ItemSparse hotfix gave 71 made items their
level). For each table, gen.py asks the shared tool which file to read,
`wago.py where <table> --hotfix --build <build>`, and reads it: the hotfix file
where a hotfix changed the table, else the build file. A table no hotfix check
has looked at, at that build, stops it, and so does a client cache at that build
written after the last check, or one that is there but can't be read: either way
a hotfix could be missing. The check's time is wago.py's cacheMtime where its
answer has it, else its cacheWritten, to the second. gen.py never runs the check
itself; the error names the command. --no-hotfixes reads the
build files alone. A table given by path (--spelleffect, --itemsparse) is read
as given.

    python Tools/gen.py            # rewrite the data below the marker line
    python Tools/gen.py --check    # exit 1 when the data would change; write nothing

Exit 2 is an input that stops it (a malformed field, a missing table, a hotfix
check to run): nothing is written. A newer reference that changes no record
changes only the Source() line: --check notes it and passes, since a release for
it would carry nothing new. A real refresh (plain gen.py) still writes the new
Source() line.

Facts only: ids and numbers, no names; a cooldown's label is a fixed key (#20).
A value the generator doesn't know (a new profession, a new source word, a new
cooldown, a malformed field) stops it: nothing is written, so a surprise in the
reference never ships quietly.
"""
import argparse
import csv
import json
import os
import re
import struct
import subprocess
import sys
import time
from pathlib import Path

REFERENCES = Path(r"C:\Projects\WoW\References\Forever")
WAGO = Path(r"C:\Projects\WoW\References\Tools\Wago\wago.py")
# The client's hotfix cache, the one `wago.py hotfixes` reads by default. gen.py
# reads only its header (the build) and its write time, never its rows.
CLIENT_CACHE = Path(r"C:\Program Files (x86)\World of Warcraft\_forever_\Cache\ADB\enUS\DBCache.bin")
# The client tables gen.py reads: Source()'s key, then the shared store's name.
TABLES = (("spellEffect", "spelleffect"), ("itemSparse", "itemsparse"))
LIB = Path(__file__).resolve().parent.parent / "LibForeverRecipes.lua"
MARKER = "-- GENERATED DATA: everything below this line is written by Tools/gen.py."

# The TSV names professions in English; the library keys them by skill line.
SKILL_LINES = {
    "Alchemy": 171, "Blacksmithing": 164, "Enchanting": 333, "Engineering": 202,
    "Herbalism": 182, "Leatherworking": 165, "Mining": 186, "Skinning": 393,
    "Tailoring": 197, "Cooking": 185, "First Aid": 129, "Fishing": 356,
}
# Where a recipe is learned, one letter each, in this order.
SOURCES = {"trainer": "t", "vendor": "v", "drop": "d", "quest": "q", "fished": "f",
           "pickpocketed": "p", "crafted": "c"}
# Bought with a currency: a vendor, and the price is the record's favor.
FAVOR = re.compile(r"([1-9]\d*) Merchant's Favor")
# The cooldowns a recipe can share. Addons sync these as ids (AltStable), so the
# spelling is part of the contract: a label not listed here stops the generator.
COOLDOWNS = {"Transmutes", "Iron to Gold", "Mithril to Truesilver", "Mooncloth"}
ENCHANT_ITEM = 53                                # SpellEffect.Effect
CREATE_ITEM = 24                                 # SpellEffect.Effect
# The TSV's columns this generator reads: a TSV without one stops it.
COLUMNS = ("id", "profession", "learn", "colors", "makes", "source", "items", "reagents",
           "station", "tools", "toolitems", "ilearn", "cd")
# The line render() writes for Source(), which opens the records' table.
SOURCE_LINE = re.compile(r'^refill\(\{ tsv = "[^"]*", spellEffect = "[^"]*", '
                         r'itemSparse = "[^"]*"(, spellEffectHotfix = \d+)?'
                         r'(, itemSparseHotfix = \d+)? \}, \{$', re.M)
CHECKED = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$")   # wago.py's cacheWritten


class DataError(Exception):
    pass


def newest(folder, pattern):
    files = sorted(Path(folder).glob(pattern), key=lambda p: [int(x) if x.isdigit() else x
                                                             for x in re.split(r"(\d+)", p.name)])
    if not files:
        raise DataError("no %s in %s" % (pattern, folder))
    return files[-1]


def stamp(path, prefix):
    """The date or build in a reference's file name."""
    return path.stem[len(prefix):]


def build_key(build):
    return tuple(int(p) for p in build.split("."))


def pick_build(folder, tables, want=None):
    """The build to read `tables` at: `want`, which each must have, else the newest
    build they all have. Never an older one when the newest misses its hotfix check:
    that would quietly leave out a client update (Codex on #18)."""
    have = None
    for table in tables:
        pattern = re.compile(r"^forever-%s-(\d+(?:\.\d+)+)\.csv$" % table)
        builds = {m.group(1) for m in (pattern.match(p.name) for p in Path(folder).iterdir()) if m}
        have = builds if have is None else have & builds
    if want:
        if want not in have:
            raise DataError("no %s at build %s in %s" % (" and ".join(tables), want, folder))
        return want
    if not have:
        raise DataError("no build in %s has all of %s" % (folder, ", ".join(tables)))
    return max(have, key=build_key)


def wago_where(table, build, run=subprocess.run):
    """The shared tool's one answer for a table at a build (wow-dev-tools#157, #159):
    {"table", "build", "outcome", "path", "push", "cacheWritten", ...}."""
    proc = run([sys.executable, "-I", str(WAGO), "where", table, "--hotfix", "--build", build],
               capture_output=True, text=True, encoding="utf-8")
    try:
        answer = json.loads(proc.stdout)
        results = answer["results"]
    except (ValueError, KeyError, TypeError):
        answer, results = None, None
    if proc.returncode or not isinstance(answer, dict) or answer.get("ok") is not True \
            or not isinstance(results, list) or len(results) != 1 or not isinstance(results[0], dict):
        raise DataError("wago.py where %s --hotfix --build %s gave no one answer (exit %s): %s"
                        % (table, build, proc.returncode, (proc.stderr or proc.stdout).strip()[:300]))
    return results[0]


def refresh_command(tables, build):
    return "python -I %s hotfixes %s --build %s" % (WAGO, " ".join(tables), build)


def resolve(table, build, base, answer):
    """(the path to read, the push or None, the check's checked_at) from the shared
    tool's answer for `table` at `build`. `unchanged` reads the build file `base`."""
    if str(answer.get("table", "")).lower() != table or answer.get("build") != build:
        raise DataError("wago.py, asked for %s at %s, answered for %s at %s"
                        % (table, build, answer.get("table"), answer.get("build")))
    outcome = answer.get("outcome")
    if outcome == "changed":
        push = answer.get("push")
        if not isinstance(push, int) or isinstance(push, bool) or push < 0 or not answer.get("path"):
            raise DataError("wago.py where %s --hotfix: a changed table with push %r and path %r"
                            % (table, push, answer.get("path")))
        return Path(answer["path"]), push, checked_at(answer)
    if outcome == "unchanged":
        return base, None, checked_at(answer)
    if outcome == "unchecked":
        raise DataError("no hotfix check at %s for %s: run %s (with --cache <that build's "
                        "DBCache.bin> when the client is at another build), or pass --no-hotfixes"
                        % (build, table, refresh_command([table], build)))
    raise DataError("wago.py where %s --hotfix: outcome %r" % (table, outcome))


def cache_state(path=CLIENT_CACHE):
    """(build number, write time as st_mtime) of the client's DBCache.bin, from its
    header and its file time, read only; None only when there is no such file. A
    cache that is there but can't be read, or isn't one, stops gen.py: taking it for
    none would accept the last check against a newer cache (Codex on #19)."""
    try:
        with open(path, "rb") as f:
            head = f.read(12)
            mtime = os.fstat(f.fileno()).st_mtime
    except FileNotFoundError:
        return None
    except OSError as e:
        raise DataError("the client's hotfix cache %s can't be read: %s" % (path, e))
    if len(head) < 12 or head[:4] != b"XFTH":
        raise DataError("%s is no client hotfix cache (no XFTH header)" % path)
    return str(struct.unpack_from("<I", head, 8)[0]), mtime


def checked_at(answer):
    """When a check read the cache: (its cache's write time, whole seconds only).
    wago.py records cacheMtime, the cache's st_mtime, and answers cacheWritten, the
    same time to the second in local time. cacheMtime is compared exactly; a
    cacheWritten alone (an answer without cacheMtime) to the second, as wago.py's
    own check_rank does. None when the answer has neither."""
    mtime = answer.get("cacheMtime")
    if isinstance(mtime, (int, float)) and not isinstance(mtime, bool):
        return float(mtime), False
    written = answer.get("cacheWritten")
    if isinstance(written, str) and CHECKED.match(written):
        return time.mktime(time.strptime(written, "%Y-%m-%d %H:%M:%S")), True
    return None


def check_fresh(build, checked, tables, cache=cache_state):
    """Read only, in both modes: the client's cache at `build`, written after the
    oldest of `checked` (each table's checked_at), may hold a hotfix the checks have
    not seen, which stops gen.py with the command to run. Each table needs its own
    time: one table's newer check says nothing of the other's (Codex on #18). At
    another build, or with no cache, the checks stand as recorded. Returns the log line."""
    state = cache()
    if state is None or state[0] != build.rsplit(".", 1)[-1]:
        return "hotfixes: as last checked; the client's cache is %s" % (
            "not there" if state is None else "build %s" % state[0])
    if not all(checked):
        raise DataError("a hotfix check at %s has no time: run %s" % (build, refresh_command(tables, build)))
    written = state[1]
    stale = [at for at, seconds in checked if (int(written) if seconds else written) > at]
    if stale:
        raise DataError("the client's hotfix cache (written %s) is newer than the last hotfix check "
                        "(%s): run %s" % (stamp_time(written), stamp_time(min(stale)),
                                          refresh_command(tables, build)))
    return "hotfixes: the last check (%s) has the client's cache as it is" % stamp_time(
        min(at for at, _ in checked))


def stamp_time(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def describe(source, key, name):
    """ "SpellEffect 1.60.1.71427 + hotfix 115028": a table's build, and its push when read."""
    push = source.get(key + "Hotfix")
    return "%s %s%s" % (name, source[key], " + hotfix %d" % push if push is not None else "")


def inputs(source):
    return "tsv %s, %s, %s" % (source["tsv"], describe(source, "spellEffect", "SpellEffect"),
                               describe(source, "itemSparse", "ItemSparse"))


def table_rows(path, columns):
    """A client table's rows, as dicts. A header without one of columns stops it, and so
    does a row with fewer or more cells than the header: a short row's missing cells read
    as None, which would drop the row or read a missing Variance as none (Codex on #10).
    A present, empty cell is kept as ""."""
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in columns if c not in (reader.fieldnames or [])]
        if missing:
            raise DataError("%s lacks the column(s) %s" % (Path(path).name, ", ".join(missing)))
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise DataError("%s line %d: not one cell per column"
                                % (Path(path).name, reader.line_num))
            yield row


def read_enchants(path):
    out = set()
    for row in table_rows(path, ("SpellID", "Effect")):
        if row["Effect"] == str(ENCHANT_ITEM):
            out.add(int(row["SpellID"]))
    return out


def number(text, what):
    try:
        value = float(text)
    except ValueError:
        raise DataError("%s %r" % (what, text))
    if not 0 <= value < float("inf"):
        raise DataError("%s %r" % (what, text))
    return value


def read_yields(path):
    """{(spell, item): [(base, variance), ...]} from the Create Item effects, one entry
    per effect. recipe_yield reads them for the recipes only."""
    out = {}
    for row in table_rows(path, ("SpellID", "Effect", "EffectItemType", "EffectBasePointsF",
                                 "Variance")):
        if row["Effect"] != str(CREATE_ITEM):
            continue
        key = (int(row["SpellID"]), int(row["EffectItemType"]))
        base = number(row["EffectBasePointsF"], "spell %d: base points" % key[0])
        variance = number(row["Variance"] or "0", "spell %d: variance" % key[0])
        if base != int(base):
            raise DataError("spell %d: base points %r" % (key[0], row["EffectBasePointsF"]))
        out.setdefault(key, []).append((int(base), variance))
    return out


def whole(value, spell):
    """A range bound: the client gives whole counts, so a bound far from one stops it."""
    n = round(value)
    if abs(value - n) > 1e-3 or n < 1:
        raise DataError("spell %d: a range bound of %r" % (spell, value))
    return int(n)


def recipe_yield(yields, spell, makes):
    """(yield, yieldrange) for a recipe: how many of its item one craft makes, and
    [min, max] when that varies, as GetRecipeSchematic gave them for every recipe on
    71309 (docs/FOREVER-PROBE.md):
      - no Variance: base points are the count, and base points 0 make 1;
      - a Variance: no yield, and the range base x (1 -/+ Variance / 2).
    (None, None) when the recipe makes no item or has no Create Item effect for it.
    Two effects creating a recipe's item stop the generator: which one counts is not
    known (spell 423212, no recipe, has two on 71309). So does a range that was never
    measured: a bound that isn't a whole count, below 1 (base points 0 with a
    Variance), or bounds that round to one count (a tiny Variance; Codex on #10)."""
    effects = yields.get((spell, makes), []) if makes else []
    if len(effects) > 1:
        raise DataError("spell %d creates item %d in %d effects" % (spell, makes, len(effects)))
    if not effects:
        return None, None
    base, variance = effects[0]
    if variance == 0:
        return max(base, 1), None
    low, high = whole(base * (1 - variance / 2), spell), whole(base * (1 + variance / 2), spell)
    if low >= high:
        raise DataError("spell %d: a Variance of %r makes no range (%d to %d)"
                        % (spell, variance, low, high))
    return None, [low, high]


def read_levels(path):
    out = {}
    for row in table_rows(path, ("ID", "RequiredLevel")):
        out[int(row["ID"])] = int(row["RequiredLevel"] or 0)
    return out


def sources(text, spell):
    """(the source letters, the price in Merchant's Favor), each None when there is none."""
    letters, favor = set(), None
    for word in (w.strip() for w in text.split(",")):
        if not word:
            continue
        price = FAVOR.fullmatch(word)
        if price:
            if favor is not None:
                raise DataError("spell %d: two Merchant's Favor prices in %r" % (spell, text))
            favor = int(price.group(1))
            letters.add("v")
        elif word in SOURCES:
            letters.add(SOURCES[word])
        else:
            raise DataError("spell %d: unknown source %r" % (spell, word))
    order = "".join(SOURCES.values())
    return "".join(c for c in order if c in letters) or None, favor


def ids(text, spell, column, one=False, sep=" "):
    """Ids separated by single `sep`s, or None when empty. one: at most one id."""
    parts = text.split(sep) if text else []
    if not all(re.fullmatch(r"[1-9]\d*", p) for p in parts) or (one and len(parts) > 1):
        raise DataError("spell %d: %s %r" % (spell, column, text))
    values = [int(p) for p in parts]
    if one:
        return values[0] if values else None
    return values or None


def item_ranks(text, spell, items):
    """[item, rank, ...] from "item:rank" pairs separated by single spaces, or None when
    empty: the skill a recipe item itself asks for. Each must be one of the recipe's items."""
    out = []
    for part in text.split(" ") if text else []:
        m = re.fullmatch(r"([1-9]\d*):([1-9]\d*)", part)
        if not m:
            raise DataError("spell %d: ilearn %r" % (spell, text))
        item = int(m.group(1))
        if item not in (items or []) or item in out[::2]:
            raise DataError("spell %d: ilearn %r: item %d is listed twice or is not in items"
                            % (spell, text, item))
        out += [item, int(m.group(2))]
    return out or None


def parse(tsv, enchants, levels, yields):
    records = {}
    with open(tsv, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise DataError("%s lacks the column(s) %s" % (Path(tsv).name, ", ".join(missing)))
        for row in reader:
            # A short row's missing cells read as None, a long row's extras under None:
            # either would shift or drop fields without a word.
            if None in row or any(v is None for v in row.values()):
                raise DataError("%s line %d: not one cell per column"
                                % (Path(tsv).name, reader.line_num))
            spell = int(row["id"])
            if spell in records:
                raise DataError("spell %d listed twice" % spell)
            prof = row["profession"]
            if prof not in SKILL_LINES:
                raise DataError("spell %d: unknown profession %r" % (spell, prof))
            learn = row["learn"].strip()
            if learn == "?":
                learn = None
            elif re.fullmatch(r"\d+", learn):
                learn = int(learn)
            else:
                raise DataError("spell %d: learn %r" % (spell, learn))
            colors = row["colors"].strip()
            if colors:
                if not re.fullmatch(r"\d+/\d+/\d+/\d+", colors):
                    raise DataError("spell %d: colors %r" % (spell, colors))
                colors = [int(x) for x in colors.split("/")]
            else:
                colors = [None] * 4
            makes = row["makes"].strip()
            if makes and not re.fullmatch(r"\d+", makes):
                raise DataError("spell %d: makes %r" % (spell, makes))
            makes = int(makes) if makes else None
            reagents = []
            for part in row["reagents"].split():
                m = re.fullmatch(r"(\d+)x(\d+)", part)
                if not m:
                    raise DataError("spell %d: reagent %r" % (spell, part))
                reagents += [int(m.group(1)), int(m.group(2))]
            level = levels.get(makes) if makes else None
            src, favor = sources(row["source"], spell)
            items = ids(row["items"], spell, "items", sep=",")
            cooldown = row["cd"] or None
            if cooldown and cooldown not in COOLDOWNS:
                raise DataError("spell %d: unknown cooldown %r" % (spell, cooldown))
            records[spell] = [SKILL_LINES[prof], learn] + colors + [
                makes, level or None, reagents or None, src,
                1 if spell in enchants else None,
                ids(row["station"], spell, "station", one=True),
                ids(row["tools"], spell, "tools"),
                ids(row["toolitems"], spell, "toolitems")] + list(recipe_yield(yields, spell, makes)) + [
                items, item_ranks(row["ilearn"], spell, items), favor, cooldown]
    return records


def lua(value):
    if value is None:
        return "nil"
    if isinstance(value, list):
        return "{" + ",".join(lua(v) for v in value) + "}"
    if isinstance(value, str):
        return '"%s"' % value
    return str(value)


def render(records, source):
    pushes = "".join(", %sHotfix = %d" % (key, source[key + "Hotfix"])
                     for key, _ in TABLES if source.get(key + "Hotfix") is not None)
    lines = [MARKER,
             'refill({ tsv = "%s", spellEffect = "%s", itemSparse = "%s"%s }, {'
             % (source["tsv"], source["spellEffect"], source["itemSparse"], pushes)]
    for spell in sorted(records):
        r = list(records[spell])
        while r and r[-1] is None:          # trailing nils say nothing
            r.pop()
        lines.append("[%d]=%s," % (spell, lua(r)))
    lines += ["})", "", "lib.ready = MINOR", ""]
    return "\n".join(lines)


def build(tsv, spelleffect, itemsparse, builds=None, pushes=None):
    """`builds` and `pushes` ({Source() key: value}) name a table read from a hotfix
    file: its build, not the file's name, and its push (Codex on #18)."""
    builds, pushes = builds or {}, pushes or {}
    records = parse(tsv, read_enchants(spelleffect), read_levels(itemsparse),
                    read_yields(spelleffect))
    source = {"tsv": stamp(tsv, "forever-recipes-"),
              "spellEffect": builds.get("spellEffect") or stamp(spelleffect, "forever-spelleffect-"),
              "itemSparse": builds.get("itemSparse") or stamp(itemsparse, "forever-itemsparse-")}
    for key, push in pushes.items():
        source[key + "Hotfix"] = push
    return records, source


def tables_to_read(a, db, lookup, cache):
    """({Source() key: path}, builds, pushes, log lines) for the two client tables."""
    paths, builds, pushes, log = {}, {}, {}, []
    given = {"spellEffect": a.spelleffect, "itemSparse": a.itemsparse}
    auto = [(key, table) for key, table in TABLES if not given[key]]
    for key, _ in TABLES:
        if given[key]:
            paths[key] = Path(given[key])
            log.append("%s: %s, as given" % (key, paths[key]))
    if not auto:
        if a.build:
            raise DataError("--build names no table to read: both are given by path")
        return paths, builds, pushes, log
    build = pick_build(db, [t for _, t in auto], a.build)
    checked = []
    for key, table in auto:
        base = Path(db) / ("forever-%s-%s.csv" % (table, build))
        builds[key] = build
        if a.no_hotfixes:
            paths[key] = base
            continue
        paths[key], push, written = resolve(table, build, base, lookup(table, build))
        if push is not None:
            pushes[key] = push
        checked.append(written)
    if a.no_hotfixes:
        log.append("hotfixes: NOT READ (--no-hotfixes), the build files alone")
    else:
        log.append(check_fresh(build, checked, [t for _, t in auto], cache))
    return paths, builds, pushes, log


def splice(text, data):
    head, sep, _ = text.partition(MARKER)
    if not sep:
        raise DataError("the marker line is missing from %s" % LIB.name)
    return head + data


def records_only(text):
    """The file without its Source() line: what --check compares."""
    return SOURCE_LINE.sub("refill(SOURCE, {", text, count=1)


def main(argv=None, lookup=wago_where, cache=cache_state, db=REFERENCES / "db"):
    """`lookup`, `cache` and `db` are the shared tool, the client's cache and the
    shared store; the tests pass their own."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="exit 1 when the data would change")
    ap.add_argument("--tsv")
    ap.add_argument("--build", help="the client build to read both tables at (default: the newest with both)")
    ap.add_argument("--no-hotfixes", action="store_true",
                    help="read the build files alone, without Blizzard's server hotfixes (#18)")
    ap.add_argument("--spelleffect", help="read this SpellEffect file as given")
    ap.add_argument("--itemsparse", help="read this ItemSparse file as given")
    ap.add_argument("--lib", default=str(LIB))
    a = ap.parse_args(argv)
    try:
        if a.build and not a.tsv:
            # The TSV names no build: the newest one goes with the newest tables, and
            # an older build needs the TSV generated at it (Codex on #19).
            raise DataError("--build %s needs --tsv: the TSV generated at that build" % a.build)
        tsv = Path(a.tsv) if a.tsv else newest(REFERENCES / "recipes", "forever-recipes-*.tsv")
        paths, builds, pushes, log = tables_to_read(a, db, lookup, cache)
        for line in log:
            print(line)
        records, source = build(tsv, paths["spellEffect"], paths["itemSparse"], builds, pushes)
        lib = Path(a.lib)
        old = lib.read_text(encoding="utf-8")
        new = splice(old, render(records, source))
    except (DataError, OSError, KeyError, ValueError) as e:
        print("gen.py: %s" % e, file=sys.stderr)
        return 2
    makes = sum(1 for r in records.values() if r[6])
    enchants = sum(1 for r in records.values() if r[10])
    stations = sum(1 for r in records.values() if r[11])
    tools = sum(1 for r in records.values() if r[12] or r[13])
    yields = sum(1 for r in records.values() if r[14])
    ranges = sum(1 for r in records.values() if r[15])
    print("%d recipes (%d make an item: %d a known count, %d a range; %d enchant, %d need a "
          "station, %d a tool), from %s"
          % (len(records), makes, yields, ranges, enchants, stations, tools, inputs(source)))
    print("%d taught by an item, %d by one with its own skill, %d sold for Merchant's Favor, "
          "%d on a shared cooldown" % tuple(sum(1 for r in records.values() if r[i])
                                            for i in (16, 17, 18, 19)))
    if a.check:
        if records_only(new) != records_only(old):
            print("gen.py --check: %s's data would change" % lib.name, file=sys.stderr)
            return 1
        if new != old:
            print("gen.py --check: data unchanged; only Source() would change, to %s"
                  % inputs(source))
        return 0
    if new != old:
        lib.write_text(new, encoding="utf-8", newline="\n")
        print("wrote %s" % lib.name)
    else:
        print("%s unchanged" % lib.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())

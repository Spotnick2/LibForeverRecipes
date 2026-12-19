"""Tests for Tools/gen.py, on small invented inputs (python -m unittest discover Tools/tests)."""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import gen  # noqa: E402

SE_HEAD = "ID,SpellID,Effect,EffectItemType,EffectBasePointsF,Variance\n"
TSV_HEAD = ("id\tprofession\tlearn\tcolors\tmakes\tsource\tstatus\titems\treagents"
            "\tstation\ttools\ttoolitems\tilearn\tcd\tname\n")


def row(spell, prof="Mining", learn="1", colors="1/2/3/4", makes="100", source="trainer",
        reagents="200x2 201x1", station="", tools="", toolitems="", items="", ilearn="", cd=""):
    return "\t".join([str(spell), prof, learn, colors, makes, source, "new", items, reagents,
                      station, tools, toolitems, ilearn, cd, "x"]) + "\n"


class Inputs(unittest.TestCase):
    """Small invented inputs: a SpellEffect and an ItemSparse at 1.0.0.1, and a TSV."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.se = self.dir / "forever-spelleffect-1.0.0.1.csv"
        self.effects()
        self.isp = self.dir / "forever-itemsparse-1.0.0.1.csv"
        self.isp.write_text("ID,RequiredLevel\n100,25\n101,0\n", encoding="utf-8")

    def effects(self, *lines):
        """The SpellEffect table: spell 7 enchants, spell 8 creates item 300, then lines,
        each "spell,effect,item,base,variance"."""
        body = ["7,53,0,0,0", "8,24,300,1,0"] + list(lines)
        self.se.write_text(SE_HEAD + "".join("%d,%s\n" % (i, l) for i, l in enumerate(body, 1)),
                           encoding="utf-8")

    def tsv(self, *rows):
        p = self.dir / "forever-recipes-2026-01-01.tsv"
        p.write_text(TSV_HEAD + "".join(rows), encoding="utf-8")
        return p

    def build(self, *rows):
        return gen.build(self.tsv(*rows), self.se, self.isp)


class Gen(Inputs):
    def test_record(self):
        records, source = self.build(row(5))
        self.assertEqual(records[5], [186, 1, 1, 2, 3, 4, 100, 25, [200, 2, 201, 1], "t", None,
                                      None, None, None, None, None, None, None, None, None])
        self.assertEqual(source, {"tsv": "2026-01-01", "spellEffect": "1.0.0.1", "itemSparse": "1.0.0.1"})

    def test_station_and_tools(self):
        records, source = self.build(row(5, station="3", tools="162 14", toolitems="4471"),
                                     row(6, station="1"))
        self.assertEqual(records[5][11:14], [3, [162, 14], [4471]])
        self.assertEqual(records[6][11:14], [1, None, None])
        out = gen.render(records, source)
        self.assertIn("[5]={186,1,1,2,3,4,100,25,{200,2,201,1},\"t\",nil,3,{162,14},{4471}},", out)
        self.assertIn("[6]={186,1,1,2,3,4,100,25,{200,2,201,1},\"t\",nil,1},", out)

    def test_a_short_or_long_row_stops(self):
        full = row(5, station="1", tools="162 14")
        short = "\t".join(full.split("\t")[:9]) + "\n"       # cut after reagents
        long = full.rstrip("\n") + "\textra\n"
        for bad in (short, long):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(gen.DataError, "one cell per column"):
                    self.build(bad)

    def test_a_missing_column_stops(self):
        p = self.dir / "forever-recipes-2026-01-01.tsv"
        # ilearn and cd: a TSV older than 2026-12-19 has neither (#20).
        for column in ("items", "toolitems", "ilearn", "cd"):
            with self.subTest(column=column):
                at = TSV_HEAD.rstrip("\n").split("\t").index(column)
                lines = [TSV_HEAD, row(5)]
                cut = ["\t".join(c for i, c in enumerate(l.split("\t")) if i != at) for l in lines]
                p.write_text("".join(cut), encoding="utf-8")
                with self.assertRaisesRegex(gen.DataError, r"lacks the column\(s\) %s$" % column):
                    gen.build(p, self.se, self.isp)

    def test_enchant_from_spelleffect(self):
        records, _ = self.build(row(7, prof="Enchanting", makes=""), row(8, prof="Enchanting", makes=""))
        self.assertEqual(records[7][10], 1)
        self.assertIsNone(records[8][10])      # no item made is not enough

    def test_yield_from_create_item(self):
        # The rule GetRecipeSchematic gave for every recipe on 71309 (docs/FOREVER-PROBE.md).
        self.effects("10,24,100,5,0", "11,24,100,2,1", "12,24,100,0,0", "13,24,100,4,0",
                     "15,24,100,3,0", "16,24,100,1,0", "17,24,100,200.0,0.0", "18,24,100,2,",
                     "19,24,100,3,0.66666668653", "20,24,100,3,1.33333337307")
        records, source = self.build(
            row(10), row(11), row(12), row(13, makes="101"), row(14), row(15, makes=""),
            row(16), row(17), row(18), row(19), row(20))
        y = {spell: tuple(r[14:16]) for spell, r in records.items()}
        self.assertEqual(y[10], (5, None))
        self.assertEqual(y[11], (None, [1, 3]))  # a Variance: base x (1 -/+ V/2), no count
        self.assertEqual(y[12], (1, None))       # base points 0 make 1
        self.assertEqual(y[13], (None, None))    # the effect creates another item
        self.assertEqual(y[14], (None, None))    # no Create Item effect
        self.assertEqual(y[15], (None, None))    # the recipe makes no item
        self.assertEqual(y[16], (1, None))
        self.assertEqual(y[17], (200, None))
        self.assertEqual(y[18], (2, None))       # an empty Variance is none
        self.assertEqual(y[19], (None, [2, 4]))  # the client's float rounds to whole counts
        self.assertEqual(y[20], (None, [1, 5]))
        out = gen.render(records, source)
        self.assertIn("[10]={186,1,1,2,3,4,100,25,{200,2,201,1},\"t\",nil,nil,nil,nil,5},", out)
        self.assertIn("[11]={186,1,1,2,3,4,100,25,{200,2,201,1},\"t\",nil,nil,nil,nil,nil,{1,3}},", out)
        self.assertIn("[14]={186,1,1,2,3,4,100,25,{200,2,201,1},\"t\"},", out)

    def test_an_unmeasured_range_stops(self):
        # Never measured: base points 0 with a Variance, a bound that isn't a whole count,
        # a range reaching below one item, and bounds that round to one count (Codex on #10).
        for bad in ("10,24,100,0,1", "10,24,100,3,0.5", "10,24,100,2,2", "10,24,100,1,3",
                    "10,24,100,2,0.0001"):
            with self.subTest(bad=bad):
                self.effects(bad)
                with self.assertRaises(gen.DataError):
                    self.build(row(10))
        self.effects("20,24,100,0,1", "21,24,100,3,0.5")  # not recipes: they don't matter
        self.build(row(5))

    def test_two_effects_creating_a_recipes_item_stop(self):
        self.effects("10,24,100,5,0", "10,24,100,5,0", "20,24,100,1,0", "20,24,100,2,0")
        with self.assertRaisesRegex(gen.DataError, "spell 10 creates item 100 in 2 effects"):
            self.build(row(10))
        records, _ = self.build(row(5))       # spell 20 is no recipe: it doesn't matter
        self.assertEqual(records[5][14:16], [None, None])

    def test_a_short_or_long_table_row_stops(self):
        # Codex on #10: a row cut before Effect vanished, and one cut before its Variance
        # read as a fixed count. A present, empty Variance cell is still none (above).
        for bad in ("10", "10,24,100,2", "10,24,100,2,1,extra"):
            with self.subTest(bad=bad):
                self.effects(bad)
                with self.assertRaisesRegex(gen.DataError, "line 4: not one cell per column"):
                    self.build(row(10))
        self.effects()
        self.isp.write_text("ID,RequiredLevel\n100,25\n101\n", encoding="utf-8")
        with self.assertRaisesRegex(gen.DataError, "itemsparse.*line 3: not one cell"):
            self.build(row(5))

    def test_a_table_without_a_column_it_reads_stops(self):
        self.se.write_text("ID,SpellID,Effect,EffectItemType,EffectBasePointsF\n1,10,24,100,2\n",
                           encoding="utf-8")
        with self.assertRaisesRegex(gen.DataError, "lacks the column.*Variance"):
            self.build(row(10))
        self.effects()
        self.isp.write_text("ID\n100\n", encoding="utf-8")
        with self.assertRaisesRegex(gen.DataError, "lacks the column.*RequiredLevel"):
            self.build(row(5))

    def test_a_malformed_create_item_stops(self):
        for bad in ("10,24,100,1.5,0", "10,24,100,-1,0", "10,24,100,x,0", "10,24,100,,0",
                    "10,24,100,1,x", "10,24,100,1,-1", "10,24,100,inf,0", "10,24,100,1,nan"):
            with self.subTest(bad=bad):
                self.effects(bad)
                with self.assertRaises(gen.DataError):
                    self.build(row(5))

    def test_level_zero_and_unknown_are_nil(self):
        records, _ = self.build(row(5, makes="101"), row(6, makes="999"))
        self.assertIsNone(records[5][7])
        self.assertIsNone(records[6][7])

    def test_unknown_learn_and_blank_colors(self):
        records, _ = self.build(row(5, learn="?", colors=""))
        self.assertIsNone(records[5][1])
        self.assertEqual(records[5][2:6], [None] * 4)

    def test_sources(self):
        records, _ = self.build(row(5, source="drop, 30 Merchant's Favor, trainer"))
        self.assertEqual(records[5][9], "tvd")

    def test_items_ilearn_favor_and_cooldown(self):
        # #20: the four fields r10 appends, in this order.
        records, source = self.build(
            row(5, items="4295,5974", ilearn="5974:160 4295:150", source="vendor, 45 Merchant's Favor",
                cd="Iron to Gold"),
            row(6, items="6345"), row(9, cd="Transmutes"))
        self.assertEqual(records[5][9], "v")
        self.assertEqual(records[5][16:], [[4295, 5974], [5974, 160, 4295, 150], 45, "Iron to Gold"])
        self.assertEqual(records[6][16:], [[6345], None, None, None])
        self.assertEqual(records[9][16:], [None, None, None, "Transmutes"])
        out = gen.render(records, source)
        self.assertIn('[5]={186,1,1,2,3,4,100,25,{200,2,201,1},"v",nil,nil,nil,nil,nil,nil,'
                      '{4295,5974},{5974,160,4295,150},45,"Iron to Gold"},', out)
        self.assertIn('"t",nil,nil,nil,nil,nil,nil,{6345}},', out)

    def test_malformed_items_ilearn_favor_and_cooldown_stop(self):
        two = "vendor, 45 Merchant's Favor, 60 Merchant's Favor"
        for bad, why in ((dict(items="4295, 5974"), "items"), (dict(items="4295 5974"), "items"),
                         (dict(items="0"), "items"), (dict(items="4295,"), "items"),
                         (dict(items="1,2", ilearn="1:5  2:6"), "ilearn"),
                         (dict(items="1", ilearn="1"), "ilearn"),
                         (dict(items="1", ilearn="1:0"), "ilearn"),
                         (dict(items="1", ilearn="1x5"), "ilearn"),
                         (dict(items="1", ilearn="2:5"), "item 2 is"),
                         (dict(ilearn="2:5"), "item 2 is"),
                         (dict(items="1", ilearn="1:5 1:6"), "item 1 is"),
                         (dict(source=two), "two Merchant's Favor"),
                         (dict(source="0 Merchant's Favor"), "unknown source"),
                         (dict(source="45 Merchant's Favors"), "unknown source"),
                         (dict(cd="transmutes"), "unknown cooldown"),
                         (dict(cd="Transmutes "), "unknown cooldown")):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(gen.DataError, why):
                    self.build(row(5, **bad))

    def test_surprises_stop(self):
        for bad in (row(5, prof="Jewelcrafting"), row(5, source="auction"), row(5, learn="ten"),
                    row(5, colors="1/2/3"), row(5, makes="x1"), row(5, reagents="200*2"),
                    row(5, station="1 3"), row(5, station="0"), row(5, station="x"),
                    row(5, tools="162  14"), row(5, tools="162,14"), row(5, tools="0"),
                    row(5, toolitems=" 4471"), row(5, toolitems="4471x1"),
                    row(5) + row(5)):
            with self.subTest(bad=bad):
                with self.assertRaises(gen.DataError):
                    self.build(bad)

    def test_render_trims_trailing_nils_and_sorts(self):
        records, source = self.build(row(9, makes="", reagents="", source=""), row(5))
        out = gen.render(records, source)
        self.assertIn("[9]={186,1,1,2,3,4},", out)
        self.assertLess(out.index("[5]="), out.index("[9]="))
        self.assertTrue(out.startswith(gen.MARKER))
        self.assertTrue(out.endswith("lib.ready = MINOR\n"))

    def test_splice_keeps_head_and_needs_marker(self):
        self.assertEqual(gen.splice("head\n" + gen.MARKER + "\nold", gen.MARKER + "\nnew"),
                         "head\n" + gen.MARKER + "\nnew")
        with self.assertRaises(gen.DataError):
            gen.splice("no marker", "x")

    def test_check_mode(self):
        lib = self.dir / "Lib.lua"
        lib.write_text("head\n" + gen.MARKER + "\n", encoding="utf-8")
        args = ["--tsv", str(self.tsv(row(5))), "--spelleffect", str(self.se),
                "--itemsparse", str(self.isp), "--lib", str(lib)]
        self.assertEqual(gen.main(args + ["--check"]), 1)
        self.assertEqual(gen.main(args), 0)
        self.assertEqual(gen.main(args + ["--check"]), 0)

    def check_args(self, lib, se, tsv_row=None):
        return ["--tsv", str(self.tsv(tsv_row or row(5))), "--spelleffect", str(se),
                "--itemsparse", str(self.isp), "--lib", str(lib)]

    def written(self):
        """A library file written from the inputs at 1.0.0.1."""
        lib = self.dir / "Lib.lua"
        lib.write_text("head\n" + gen.MARKER + "\n", encoding="utf-8")
        self.assertEqual(gen.main(self.check_args(lib, self.se)), 0)
        return lib

    def test_check_passes_when_only_the_source_is_newer(self):
        lib = self.written()
        newer = self.dir / "forever-spelleffect-1.0.0.2.csv"
        newer.write_text(self.se.read_text(encoding="utf-8"), encoding="utf-8")
        before = lib.read_text(encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(gen.main(self.check_args(lib, newer) + ["--check"]), 0)
        self.assertIn("only Source() would change", out.getvalue())
        self.assertIn("SpellEffect 1.0.0.2", out.getvalue())
        self.assertEqual(lib.read_text(encoding="utf-8"), before)   # --check writes nothing
        self.assertEqual(gen.main(self.check_args(lib, newer)), 0)  # a refresh still writes it
        self.assertIn('spellEffect = "1.0.0.2"', lib.read_text(encoding="utf-8"))

    def test_check_fails_when_a_record_changes_with_the_source(self):
        lib = self.written()
        newer = self.dir / "forever-spelleffect-1.0.0.2.csv"
        newer.write_text(self.se.read_text(encoding="utf-8"), encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(gen.main(self.check_args(lib, newer, row(5, reagents="200x1"))
                                      + ["--check"]), 1)
        self.assertIn("data would change", err.getvalue())

    def test_check_fails_when_a_record_changes_alone(self):
        lib = self.written()
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(gen.main(self.check_args(lib, self.se, row(5, reagents="200x1"))
                                      + ["--check"]), 1)

    def test_newest_sorts_builds_numerically(self):
        for b in ("1.60.1.9999", "1.60.1.71139"):
            (self.dir / ("forever-spelleffect-%s.csv" % b)).write_text("", encoding="utf-8")
        self.assertEqual(gen.newest(self.dir, "forever-spelleffect-1.60*.csv").name,
                         "forever-spelleffect-1.60.1.71139.csv")


BUILD = "1.0.0.1"
CHECKED = "2026-01-01 10:00:00"


def at(text):
    """A local time "YYYY-MM-DD HH:MM:SS" as an st_mtime."""
    return time.mktime(time.strptime(text, "%Y-%m-%d %H:%M:%S"))


def answer(table, outcome="unchanged", path=None, push=None, build=BUILD, checked=CHECKED, mtime=None):
    a = {"table": table, "build": build, "outcome": outcome, "cacheWritten": checked}
    if path is not None:
        a["path"] = str(path)
    if push is not None:
        a["push"] = push
    if mtime is not None:
        a["cacheMtime"] = mtime
    return a


class Hotfixes(Inputs):
    """The two client tables read from the shared store, with Blizzard's server
    hotfixes (#18): the shared tool's answer and the client's cache are stand-ins."""

    def setUp(self):
        super().setUp()
        self.answers = {"spelleffect": answer("spelleffect"), "itemsparse": answer("itemsparse")}
        self.asked = []
        self.cache_state = None          # no client cache
        self.cache_read = 0
        self.lib = self.dir / "Lib.lua"
        self.lib.write_text("head\n" + gen.MARKER + "\n", encoding="utf-8")
        self.hot = self.dir / "hotfix"
        self.hot.mkdir()

    def lookup(self, table, build):
        self.asked.append((table, build))
        return self.answers[table]

    def cache(self):
        self.cache_read += 1
        return self.cache_state

    def run_gen(self, *extra, tsv_row=None):
        """gen.main on the shared store self.dir: (exit, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        args = ["--tsv", str(self.tsv(tsv_row or row(5))), "--lib", str(self.lib)] + list(extra)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = gen.main(args, lookup=self.lookup, cache=self.cache, db=self.dir)
        return code, out.getvalue(), err.getvalue()

    def hotfix(self, table, text, push):
        p = self.hot / ("forever-%s-%s-hotfix-%d.csv" % (table, BUILD, push))
        p.write_text(text, encoding="utf-8")
        self.answers[table] = answer(table, "changed", p, push)
        return p

    def source_line(self):
        return next(l for l in self.lib.read_text(encoding="utf-8").splitlines()
                    if l.startswith("refill("))

    def test_pick_build(self):
        for table in ("spelleffect", "itemsparse"):
            for b in ("1.60.1.9999", "1.60.1.71139"):
                (self.dir / ("forever-%s-%s.csv" % (table, b))).write_text("", encoding="utf-8")
        (self.dir / "forever-itemsparse-1.60.1.80000.csv").write_text("", encoding="utf-8")
        both = ["spelleffect", "itemsparse"]
        self.assertEqual(gen.pick_build(self.dir, both), "1.60.1.71139")      # numeric, both
        self.assertEqual(gen.pick_build(self.dir, ["itemsparse"]), "1.60.1.80000")
        self.assertEqual(gen.pick_build(self.dir, both, "1.60.1.9999"), "1.60.1.9999")
        with self.assertRaisesRegex(gen.DataError, "at build 1.60.1.80000"):
            gen.pick_build(self.dir, both, "1.60.1.80000")                    # one table lacks it
        with self.assertRaisesRegex(gen.DataError, "no build"):
            gen.pick_build(self.dir, ["spellreagents"])

    def test_wago_where_asks_the_table_at_the_build(self):
        calls = []

        def run(cmd, **_):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, code, stdout, "")
        code, stdout = 0, json.dumps({"ok": True, "results": [answer("itemsparse")]})
        self.assertEqual(gen.wago_where("itemsparse", BUILD, run), answer("itemsparse"))
        self.assertEqual(calls[0][-5:], ["where", "itemsparse", "--hotfix", "--build", BUILD])
        bad = [(1, stdout),                                                  # an exit despite JSON
               (0, json.dumps({"ok": False, "results": [answer("itemsparse")]})),
               (0, json.dumps({"ok": True, "results": []})),                 # an unknown build
               (0, json.dumps({"ok": True, "results": [answer("itemsparse")] * 2})),
               (0, json.dumps({"ok": True, "results": ["x"]})),
               (0, json.dumps([])), (0, "not json")]
        for code, stdout in bad:
            with self.subTest(code=code, stdout=stdout):
                with self.assertRaises(gen.DataError):
                    gen.wago_where("itemsparse", BUILD, run)

    def test_resolve(self):
        base = self.dir / "base.csv"
        self.assertEqual(gen.resolve("itemsparse", BUILD, base, answer("itemsparse")),
                         (base, None, (at(CHECKED), True)))                  # unchanged: the build file
        self.assertEqual(gen.resolve("itemsparse", BUILD, base,
                                     answer("ItemSparse", "changed", "h.csv", 7, mtime=12.5)),
                         (Path("h.csv"), 7, (12.5, False)))
        self.assertEqual(gen.resolve("itemsparse", BUILD, base,
                                     answer("itemsparse", "changed", "h.csv", 0))[1], 0)
        with self.assertRaisesRegex(gen.DataError, "hotfixes itemsparse --build 1.0.0.1"):
            gen.resolve("itemsparse", BUILD, base, answer("itemsparse", "unchecked"))
        for bad in (answer("itemsparse", "changed", "h.csv", True),
                    answer("itemsparse", "changed", "h.csv", "7"),
                    answer("itemsparse", "changed", "h.csv", -1),
                    answer("itemsparse", "changed", None, 7),
                    answer("itemsparse", "skipped"),
                    answer("spelleffect"),                                   # another table
                    answer("itemsparse", build="1.0.0.2")):                  # another build
            with self.subTest(bad=bad):
                with self.assertRaises(gen.DataError):
                    gen.resolve("itemsparse", BUILD, base, bad)

    def test_hotfixed_tables_are_read(self):
        # Invented hotfixes: ItemSparse gives item 100 another level; SpellEffect makes
        # spell 5 an enchant and makes it create 3 of item 100. SpellEffect matters
        # though 71427's push changes no record: an implementation ignoring it would pass.
        self.hotfix("itemsparse", "ID,RequiredLevel\n100,42\n", 114994)
        self.hotfix("spelleffect", SE_HEAD + "1,5,53,0,0,0\n2,5,24,100,3,0\n", 115028)
        code, out, _ = self.run_gen()
        self.assertEqual(code, 0)
        text = self.lib.read_text(encoding="utf-8")
        self.assertIn('[5]={186,1,1,2,3,4,100,42,{200,2,201,1},"t",1,nil,nil,nil,3},', text)
        self.assertEqual(self.source_line(),
                         'refill({ tsv = "2026-01-01", spellEffect = "1.0.0.1", itemSparse = "1.0.0.1", '
                         'spellEffectHotfix = 115028, itemSparseHotfix = 114994 }, {')
        self.assertEqual(sorted(self.asked), [("itemsparse", BUILD), ("spelleffect", BUILD)])
        self.assertIn("SpellEffect 1.0.0.1 + hotfix 115028, ItemSparse 1.0.0.1 + hotfix 114994", out)

    def test_unchanged_reads_the_build_file_and_names_no_push(self):
        code, _, _ = self.run_gen()
        self.assertEqual(code, 0)
        self.assertIn('[5]={186,1,1,2,3,4,100,25,', self.lib.read_text(encoding="utf-8"))
        self.assertEqual(self.source_line(),
                         'refill({ tsv = "2026-01-01", spellEffect = "1.0.0.1", itemSparse = "1.0.0.1" }, {')

    def test_one_push_alone(self):
        self.hotfix("itemsparse", "ID,RequiredLevel\n100,42\n", 0)            # push 0 is a push
        self.assertEqual(self.run_gen()[0], 0)
        self.assertTrue(self.source_line().endswith('itemSparse = "1.0.0.1", itemSparseHotfix = 0 }, {'))

    def test_freshness(self):
        # The client's cache at the build, written after a table's last check: a
        # hotfix the check hasn't seen may be there. Each table needs its own time.
        self.answers["itemsparse"] = answer("itemsparse", checked="2026-01-01 12:00:00")
        self.assertEqual(self.run_gen()[0], 0)       # no cache: written as last checked
        ten = at(CHECKED)
        cases = [(("1", at("2026-01-01 11:00:00")), 2),   # between the two checks
                 (("1", ten), 0),                         # equal to the oldest
                 (("1", ten + 0.6), 0),                   # cacheWritten alone: to the second
                 (("1", ten + 1), 2),
                 (("2", at("2026-01-02 00:00:00")), 0),   # another build: as last checked
                 (None, 0)]                               # no cache
        for state, want in cases:
            with self.subTest(state=state):
                self.cache_state = state
                code, out, err = self.run_gen("--check")
                self.assertEqual(code, want, err)
                if want:
                    self.assertIn("hotfixes spelleffect itemsparse --build 1.0.0.1", err)
        # cacheMtime, where the answer has it, is compared exactly, and before
        # cacheWritten (Codex on #19: a write in the same second).
        self.answers["spelleffect"] = answer("spelleffect", mtime=ten + 0.2)
        for state, want in ((ten + 0.2, 0), (ten + 0.6, 2), (ten - 1, 0)):
            with self.subTest(mtime=state):
                self.cache_state = ("1", state)
                self.assertEqual(self.run_gen("--check")[0], want)
        self.answers["spelleffect"] = answer("spelleffect", checked="2026-01-02 00:00:00", mtime=ten)
        self.cache_state = ("1", ten + 1)
        self.assertEqual(self.run_gen("--check")[0], 2)          # cacheMtime wins over cacheWritten
        self.cache_state = ("1", ten)
        self.answers["spelleffect"] = answer("spelleffect", mtime=True)   # no number: cacheWritten
        self.assertEqual(self.run_gen("--check")[0], 0)
        for missing in (dict(checked=None), dict(checked=""), dict(checked="yesterday"),
                        dict(checked=None, mtime=True)):
            with self.subTest(missing=missing):
                self.answers["spelleffect"] = answer("spelleffect", **missing)
                self.assertEqual(self.run_gen("--check")[0], 2)

    def test_cache_state(self):
        self.assertIsNone(gen.cache_state(self.dir / "none.bin"))              # no cache
        cache = self.dir / "DBCache.bin"
        cache.write_bytes(b"XFTH" + b"\0" * 4 + (71427).to_bytes(4, "little") + b"rows")
        build, mtime = gen.cache_state(cache)
        self.assertEqual((build, mtime), ("71427", cache.stat().st_mtime))
        for bad in (b"XFTH\0\0", b"WDC5" + b"\0" * 8):
            with self.subTest(bad=bad):
                cache.write_bytes(bad)
                with self.assertRaisesRegex(gen.DataError, "no client hotfix cache"):
                    gen.cache_state(cache)
        # There but unreadable (Codex on #19): a folder stands in for a locked file.
        with self.assertRaisesRegex(gen.DataError, "can't be read"):
            gen.cache_state(self.dir)

    def test_build_needs_its_tsv(self):
        # The TSV names no build: a pinned build with the newest TSV could mix two
        # builds (Codex on #19), so --build needs --tsv. A recipe spell SpellEffect
        # lacks is no sign of that (27 on the matching 2026-12-08 / 71309 inputs).
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = gen.main(["--build", BUILD, "--lib", str(self.lib)],
                            lookup=self.lookup, cache=self.cache, db=self.dir)
        self.assertEqual((code, self.asked), (2, []))
        self.assertIn("--build 1.0.0.1 needs --tsv", err.getvalue())
        self.assertEqual(self.lib.read_text(encoding="utf-8"), "head\n" + gen.MARKER + "\n")
        self.assertEqual(self.run_gen("--build", BUILD, tsv_row=row(5) + row(6))[0], 0)

    def test_a_failure_writes_nothing(self):
        self.assertEqual(self.run_gen()[0], 0)
        before = self.lib.read_text(encoding="utf-8")
        stale = ("1", "2026-01-02 00:00:00")
        for setup in (lambda: self.answers.update(itemsparse=answer("itemsparse", "unchecked")),
                      lambda: setattr(self, "cache_state", stale)):
            for mode in ((), ("--check",)):
                with self.subTest(mode=mode):
                    self.answers = {"spelleffect": answer("spelleffect"), "itemsparse": answer("itemsparse")}
                    self.cache_state = None
                    setup()
                    self.assertEqual(self.run_gen(*mode, tsv_row=row(5, reagents="200x9"))[0], 2)
                    self.assertEqual(self.lib.read_text(encoding="utf-8"), before)

    def test_a_table_given_by_path_skips_its_lookup(self):
        code, out, _ = self.run_gen("--itemsparse", str(self.isp))
        self.assertEqual((code, self.asked), (0, [("spelleffect", BUILD)]))
        self.assertIn("as given", out)
        self.asked, self.cache_read = [], 0
        code, _, _ = self.run_gen("--itemsparse", str(self.isp), "--spelleffect", str(self.se))
        self.assertEqual((code, self.asked, self.cache_read), (0, [], 0))
        code, _, err = self.run_gen("--itemsparse", str(self.isp), "--spelleffect", str(self.se),
                                    "--build", BUILD)
        self.assertEqual(code, 2)
        self.assertIn("--build names no table", err)

    def test_no_hotfixes_reads_the_build_files_alone(self):
        self.hotfix("itemsparse", "ID,RequiredLevel\n100,42\n", 114994)
        code, out, _ = self.run_gen("--no-hotfixes")
        self.assertEqual((code, self.asked, self.cache_read), (0, [], 0))
        self.assertIn("NOT READ (--no-hotfixes)", out)
        self.assertIn('[5]={186,1,1,2,3,4,100,25,', self.lib.read_text(encoding="utf-8"))
        self.assertNotIn("Hotfix", self.source_line())

    def test_check_compares_records_not_pushes(self):
        self.assertEqual(self.run_gen()[0], 0)                       # r8's form: no push
        same = self.isp.read_text(encoding="utf-8")
        self.hotfix("itemsparse", same, 114994)                       # a push that changes no record
        code, out, _ = self.run_gen("--check")
        self.assertEqual(code, 0)
        self.assertIn("only Source() would change", out)
        self.assertIn("ItemSparse 1.0.0.1 + hotfix 114994", out)
        self.assertEqual(self.run_gen()[0], 0)
        self.assertIn("itemSparseHotfix = 114994", self.source_line())
        self.answers["itemsparse"] = answer("itemsparse")             # the push rolled back
        self.assertEqual(self.run_gen("--check")[0], 0)
        self.hotfix("itemsparse", "ID,RequiredLevel\n100,42\n", 114995)   # a push with a record
        self.assertEqual(self.run_gen("--check")[0], 1)

    def test_source_line_forms(self):
        head = 'refill({ tsv = "t", spellEffect = "1", itemSparse = "1"'
        for tail, ok in ((" }, {", True), (", spellEffectHotfix = 2 }, {", True),
                         (", itemSparseHotfix = 3 }, {", True),
                         (", spellEffectHotfix = 2, itemSparseHotfix = 3 }, {", True),
                         (", itemSparseHotfix = 3, spellEffectHotfix = 2 }, {", False),
                         (", itemSparseHotfix = x }, {", False)):
            with self.subTest(tail=tail):
                self.assertEqual(bool(gen.SOURCE_LINE.search(head + tail)), ok)


if __name__ == "__main__":
    unittest.main()

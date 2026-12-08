"""Tests for Tools/gen.py, on small invented inputs (python -m unittest discover Tools/tests)."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import gen  # noqa: E402

SE_HEAD = "ID,SpellID,Effect,EffectItemType,EffectBasePointsF,Variance\n"
TSV_HEAD = ("id\tprofession\tlearn\tcolors\tmakes\tsource\tstatus\titems\treagents"
            "\tstation\ttools\ttoolitems\tname\n")


def row(spell, prof="Mining", learn="1", colors="1/2/3/4", makes="100", source="trainer",
        reagents="200x2 201x1", station="", tools="", toolitems=""):
    return "\t".join([str(spell), prof, learn, colors, makes, source, "new", "", reagents,
                      station, tools, toolitems, "x"]) + "\n"


class Gen(unittest.TestCase):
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

    def test_record(self):
        records, source = self.build(row(5))
        self.assertEqual(records[5], [186, 1, 1, 2, 3, 4, 100, 25, [200, 2, 201, 1], "t", None,
                                      None, None, None, None, None])
        self.assertEqual(source, {"tsv": "2026-01-01", "spellEffect": "1.0.0.1", "itemSparse": "1.0.0.1"})

    def test_station_and_tools(self):
        records, source = self.build(row(5, station="3", tools="162 14", toolitems="4471"),
                                     row(6, station="1"))
        self.assertEqual(records[5][11:], [3, [162, 14], [4471], None, None])
        self.assertEqual(records[6][11:], [1, None, None, None, None])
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
        p.write_text(TSV_HEAD.replace("\ttoolitems", "") + "5\tMining\t1\t1/2/3/4\t100\ttrainer"
                     "\tnew\t\t200x2\t\t\tx\n", encoding="utf-8")
        with self.assertRaisesRegex(gen.DataError, "toolitems"):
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
        y = {spell: tuple(r[14:]) for spell, r in records.items()}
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
        self.assertEqual(records[5][14:], [None, None])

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


if __name__ == "__main__":
    unittest.main()

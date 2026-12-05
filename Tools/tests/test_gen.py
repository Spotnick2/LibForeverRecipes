"""Tests for Tools/gen.py, on small invented inputs (python -m unittest discover Tools/tests)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import gen  # noqa: E402

TSV_HEAD = "id\tprofession\tlearn\tcolors\tmakes\tsource\tstatus\titems\treagents\tname\n"


def row(spell, prof="Mining", learn="1", colors="1/2/3/4", makes="100", source="trainer",
        reagents="200x2 201x1"):
    return "\t".join([str(spell), prof, learn, colors, makes, source, "new", "", reagents, "x"]) + "\n"


class Gen(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.se = self.dir / "forever-spelleffect-1.0.0.1.csv"
        self.se.write_text("ID,Effect,SpellID\n1,53,7\n2,24,8\n", encoding="utf-8")
        self.isp = self.dir / "forever-itemsparse-1.0.0.1.csv"
        self.isp.write_text("ID,RequiredLevel\n100,25\n101,0\n", encoding="utf-8")

    def tsv(self, *rows):
        p = self.dir / "forever-recipes-2026-01-01.tsv"
        p.write_text(TSV_HEAD + "".join(rows), encoding="utf-8")
        return p

    def build(self, *rows):
        return gen.build(self.tsv(*rows), self.se, self.isp)

    def test_record(self):
        records, source = self.build(row(5))
        self.assertEqual(records[5], [186, 1, 1, 2, 3, 4, 100, 25, [200, 2, 201, 1], "t", None])
        self.assertEqual(source, {"tsv": "2026-01-01", "spellEffect": "1.0.0.1", "itemSparse": "1.0.0.1"})

    def test_enchant_from_spelleffect(self):
        records, _ = self.build(row(7, prof="Enchanting", makes=""), row(8, prof="Enchanting", makes=""))
        self.assertEqual(records[7][10], 1)
        self.assertIsNone(records[8][10])      # no item made is not enough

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

    def test_newest_sorts_builds_numerically(self):
        for b in ("1.60.1.9999", "1.60.1.71139"):
            (self.dir / ("forever-spelleffect-%s.csv" % b)).write_text("", encoding="utf-8")
        self.assertEqual(gen.newest(self.dir, "forever-spelleffect-1.60*.csv").name,
                         "forever-spelleffect-1.60.1.71139.csv")


if __name__ == "__main__":
    unittest.main()

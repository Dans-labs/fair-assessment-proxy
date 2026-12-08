from types import SimpleNamespace
from unittest import TestCase

from fair_assessment_proxy.plugins.fuji import score_percentages
from fair_assessment_proxy.reporting import CELLS, combine, serialize_result


class ReportingTest(TestCase):
    def test_serializes_cells_and_excludes_parent_cells_from_scores(self):
        values = dict.fromkeys(CELLS, "pass")
        values["f2"] = "partial"
        values["r1_3"] = "not_applicable"
        row = SimpleNamespace(
            assessor="fair_champion",
            assessor_version="0.5.8",
            timestamp=None,
            **values,
        )

        result = serialize_result(row)

        self.assertEqual("indeterminate", result["cells"]["r1_3"])
        self.assertEqual(87.5, result["scores"]["f"])
        self.assertEqual(2, result["scored"]["r"])
        self.assertEqual("cell_average", result["score_method"])
        self.assertEqual(["a1", "r1"], result["derived"])
        self.assertEqual([], result.get("guidance"))

    def test_uses_fuji_percentages_as_fuji_scores(self):
        row = SimpleNamespace(
            assessor="fuji",
            assessor_version="4.0.1",
            timestamp=None,
            **dict.fromkeys(CELLS, "partial"),
        )
        raw = {
            "summary": {
                "score_percent": {
                    "F": 42.86,
                    "A": 42.86,
                    "I": 33.33,
                    "R": 50.0,
                    "FAIR": 42.31,
                }
            }
        }

        result = serialize_result(row, assessor_scores=score_percentages(raw))

        self.assertEqual(
            {"f": 42.86, "a": 42.86, "i": 33.33, "r": 50.0, "overall": 42.31},
            result["scores"],
        )
        self.assertEqual("assessor", result["score_method"])
        self.assertEqual(
            {"f": 4, "a": 4, "i": 3, "r": 4, "overall": 15}, result["scored"]
        )
        self.assertIsNone(score_percentages({}))

    def test_combines_measured_outcomes(self):
        self.assertEqual("pass", combine(["pass", "indeterminate"]))
        self.assertEqual("fail", combine(["pass", "fail"]))
        self.assertEqual("partial", combine(["pass", "partial"]))
        self.assertEqual("indeterminate", combine(["indeterminate"]))

    def test_derives_parent_cells_instead_of_trusting_legacy_columns(self):
        values = dict.fromkeys(CELLS, "indeterminate")
        values.update(
            {
                "a1": "fail",
                "a1_1": "pass",
                "a1_2": "pass",
                "a2": "fail",
                "r1": "pass",
                "r1_1": "pass",
                "r1_2": "partial",
            }
        )
        row = SimpleNamespace(
            assessor="fair_champion",
            assessor_version="0.5.8",
            timestamp=None,
            **values,
        )

        result = serialize_result(row)

        self.assertEqual("pass", result["cells"]["a1"])
        self.assertEqual("partial", result["cells"]["r1"])

    def test_keeps_parent_cells_that_fuji_measures(self):
        values = dict.fromkeys(CELLS, "indeterminate")
        values.update({"a1": "fail", "a1_1": "pass", "r1": "partial", "r1_1": "fail"})
        row = SimpleNamespace(
            assessor="fuji", assessor_version="3.5.1", timestamp=None, **values
        )

        result = serialize_result(row)

        self.assertEqual("fail", result["cells"]["a1"])
        self.assertEqual("partial", result["cells"]["r1"])
        self.assertEqual(50.0, result["scores"]["a"])
        self.assertEqual(25.0, result["scores"]["r"])
        self.assertEqual([], result["derived"])

from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from fastapi import HTTPException

from fair_assessment_proxy.api import assessments
from fair_assessment_proxy.reporting import CELLS

CREATED_AT = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
ASSESSED_AT = datetime(2026, 12, 1, 9, 5, tzinfo=timezone.utc)


class ScalarResult:
    def __init__(self, rows):
        self.rows = rows

    def scalars(self):
        return self

    def all(self):
        return self.rows

    def scalar_one_or_none(self):
        return self.rows[0] if self.rows else None


class FakeSession:
    def __init__(self, assessment, query_rows):
        self.assessment = assessment
        self.query_rows = iter(query_rows)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def get(self, *_):
        return self.assessment

    async def execute(self, _):
        return ScalarResult(next(self.query_rows))


class ResultEndpointTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.assessment = SimpleNamespace(
            id="id",
            pid="10/example",
            status="completed",
            created_at=CREATED_AT,
            completed_at=ASSESSED_AT,
        )
        self.row = SimpleNamespace(
            assessor="fuji",
            assessor_version="3.5.1",
            timestamp=ASSESSED_AT,
            **dict.fromkeys(CELLS, "pass"),
        )
        self.raw_row = SimpleNamespace(
            assessor="fuji",
            raw={
                "results": [
                    {
                        "metric_identifier": "FsF-R1.1-01M",
                        "metric_name": "License information",
                        "test_status": "fail",
                        "score": {"earned": 0, "total": 1},
                        "metric_tests": {},
                        "test_debug": ["WARNING: No licence found"],
                    }
                ]
            },
        )

    async def test_results_returns_toolkit_grid(self):
        champion = SimpleNamespace(
            assessor="fair_champion",
            assessor_version="0.5.8",
            timestamp=ASSESSED_AT,
            **dict.fromkeys(CELLS, "pass"),
        )
        champion_raw = SimpleNamespace(
            assessor="fair_champion",
            raw={
                "tests": [{"reference": "DiscoverableInBing"}],
                "test_results": {},
                "conditions": [{"guidance": "Publish metadata"}],
            },
        )
        session = FakeSession(
            self.assessment,
            [[self.row, champion], [champion_raw, self.raw_row]],
        )

        with patch.object(assessments, "AsyncSessionLocal", return_value=session):
            response = await assessments.get_results("id")

        self.assertEqual(CREATED_AT, response["created_at"])
        self.assertEqual(ASSESSED_AT, response["completed_at"])
        self.assertEqual("fuji", response["results"][0]["assessor"])
        self.assertEqual(ASSESSED_AT, response["results"][0]["assessed_at"])
        self.assertEqual(100.0, response["results"][0]["scores"]["overall"])
        self.assertEqual(
            [
                {
                    "assessor": "fuji",
                    "cell": "r1_1",
                    "test": "FsF-R1.1-01M",
                    "description": "License information",
                    "outcome": "fail",
                    "message": "No licence found",
                    "guidance": [],
                }
            ],
            response["results"][0].get("guidance"),
        )
        self.assertEqual(
            [
                {
                    "assessor": "fair_champion",
                    "cell": None,
                    "test": "DiscoverableInBing",
                    "description": None,
                    "outcome": "indeterminate",
                    "message": None,
                    "guidance": ["Publish metadata"],
                }
            ],
            response["results"][1].get("guidance"),
        )
        for result in response["results"]:
            self.assertNotIn("raw", result)

    async def test_results_without_raw_data_have_empty_guidance(self):
        session = FakeSession(self.assessment, [[self.row], []])

        with patch.object(assessments, "AsyncSessionLocal", return_value=session):
            response = await assessments.get_results("id")

        self.assertEqual([], response["results"][0].get("guidance"))

    async def test_single_assessor_result_includes_raw_response(self):
        original_raw = deepcopy(self.raw_row.raw)
        session = FakeSession(self.assessment, [[self.row], [self.raw_row]])

        with patch.object(assessments, "AsyncSessionLocal", return_value=session):
            response = await assessments.get_result_for_assessor("id", "fuji")

        self.assertEqual(original_raw, response["raw"])
        self.assertIn("guidance", response)
        self.assertEqual("No licence found", response["guidance"][0]["message"])
        self.assertEqual([], response["guidance"][0]["guidance"])

    async def test_results_combine_assessors_per_cell(self):
        champion = SimpleNamespace(
            assessor="fair_champion",
            assessor_version="0.5.8",
            timestamp=ASSESSED_AT,
            **{**dict.fromkeys(CELLS, "pass"), "f1": "fail"},
        )
        session = FakeSession(self.assessment, [[self.row, champion], []])

        with patch.object(assessments, "AsyncSessionLocal", return_value=session):
            response = await assessments.get_results("id")

        self.assertEqual(list(CELLS), [cell["cell"] for cell in response["cells"]])
        self.assertEqual(
            {
                "cell": "f1",
                "consensus": "fail",
                "by_assessor": {"fuji": "pass", "fair_champion": "fail"},
            },
            response["cells"][0],
        )
        self.assertEqual("pass", response["cells"][1]["consensus"])

    async def test_missing_assessment_is_404(self):
        session = FakeSession(None, [])

        with patch.object(assessments, "AsyncSessionLocal", return_value=session):
            with self.assertRaises(HTTPException) as raised:
                await assessments.get_results("missing")

        self.assertEqual(404, raised.exception.status_code)

    async def test_missing_assessor_result_is_404(self):
        session = FakeSession(self.assessment, [[]])

        with patch.object(assessments, "AsyncSessionLocal", return_value=session):
            with self.assertRaises(HTTPException) as raised:
                await assessments.get_result_for_assessor("id", "missing")

        self.assertEqual(404, raised.exception.status_code)

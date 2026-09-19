"""Browser pagination regression checks for record-level rejection totals."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest


APP_JS = (
    Path(__file__).resolve().parents[1]
    / "app"
    / "static"
    / "app.js"
)


def _pagination_helper() -> str:
    javascript = APP_JS.read_text(encoding="utf-8")
    start = javascript.index("function getRejectionPageSummary(")
    end = javascript.index(
        "\n\nfunction renderRejections(", start
    )
    return javascript[start:end]


def test_rejection_ui_uses_record_based_page_summary():
    javascript = APP_JS.read_text(encoding="utf-8")

    assert "const page = getRejectionPageSummary(" in javascript
    assert "${page.firstRecord}-${page.lastRecord}" in javascript
    assert "!page.hasPrevious" in javascript
    assert "!page.hasNext" in javascript
    assert "rejectionOffset\n      + rejections.length" not in javascript


@pytest.mark.parametrize(
    ("rejections", "total", "offset", "expected"),
    [
        (
            [
                {"record_index": 5, "reason_code": "INVALID_TYPE"},
                {"record_index": 5, "reason_code": "MAXIMUM_VALUE"},
            ],
            1,
            0,
            {
                "firstRecord": 1,
                "lastRecord": 1,
                "hasPrevious": False,
                "hasNext": False,
            },
        ),
        (
            [
                {"record_index": 5, "reason_code": "INVALID_TYPE"},
                {"record_index": 5, "reason_code": "MAXIMUM_VALUE"},
                {"record_index": 6, "reason_code": "MISSING_FIELD"},
            ],
            2,
            0,
            {
                "firstRecord": 1,
                "lastRecord": 2,
                "hasPrevious": False,
                "hasNext": False,
            },
        ),
        (
            [
                {"record_index": index, "reason_code": "INVALID_TYPE"}
                for index in range(1, 21)
            ]
            + [{"record_index": 1, "reason_code": "MAXIMUM_VALUE"}],
            21,
            0,
            {
                "firstRecord": 1,
                "lastRecord": 20,
                "hasPrevious": False,
                "hasNext": True,
            },
        ),
        (
            [
                {"record_index": 21, "reason_code": "INVALID_TYPE"},
                {"record_index": 21, "reason_code": "MAXIMUM_VALUE"},
            ],
            21,
            20,
            {
                "firstRecord": 21,
                "lastRecord": 21,
                "hasPrevious": True,
                "hasNext": False,
            },
        ),
        (
            [],
            0,
            0,
            {
                "firstRecord": 0,
                "lastRecord": 0,
                "hasPrevious": False,
                "hasNext": False,
            },
        ),
    ],
)
def test_rejection_pages_count_records_not_validation_reasons(
    rejections, total, offset, expected
):
    """Execute the actual browser pagination helper, when Node is available."""
    if shutil.which("node") is None:
        pytest.skip("Node.js unavailable: browser helper execution skipped")

    script = (
        _pagination_helper()
        + "\nconst input = JSON.parse(process.argv[1]);\n"
        + "console.log(JSON.stringify(getRejectionPageSummary("
        + "input.rejections, input.total, input.offset, 20)));"
    )
    result = subprocess.run(
        [
            "node",
            "-e",
            script,
            json.dumps(
                {
                    "rejections": rejections,
                    "total": total,
                    "offset": offset,
                }
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    assert json.loads(result.stdout) == expected

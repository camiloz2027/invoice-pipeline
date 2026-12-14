from decimal import Decimal

import pytest
from anthropic.lib._parse._transform import transformed_json_schema
from pydantic import TypeAdapter

from invoice_pipeline.schema import Amount, ExtractionResult

MAX_UNIONS = 16


def count_unions_and_optionals(node):
    unions = optionals = 0
    if isinstance(node, dict):
        if "anyOf" in node or isinstance(node.get("type"), list):
            unions += 1
        properties = node.get("properties")
        if isinstance(properties, dict):
            optionals += len(set(properties) - set(node.get("required", [])))
        children = list(node.values())
    elif isinstance(node, list):
        children = node
    else:
        return 0, 0
    for child in children:
        u, o = count_unions_and_optionals(child)
        unions += u
        optionals += o
    return unions, optionals


def test_schema_is_within_claude_api_limits():
    schema = transformed_json_schema(TypeAdapter(ExtractionResult))
    unions, optionals = count_unions_and_optionals(schema)
    assert unions <= MAX_UNIONS
    assert optionals == 0


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1,234.50", Decimal("1234.50")),
        ("$10", Decimal("10")),
        (" 7.25 ", Decimal("7.25")),
        ("", None),
        ("-5.00", Decimal("-5.00")),
    ],
)
def test_amount_parsing(raw, expected):
    assert TypeAdapter(Amount).validate_python(raw) == expected

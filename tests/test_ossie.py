"""Carrying a block on Apache Ossie 0.1.1 fields and metrics."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from jsonschema import Draft202012Validator, ValidationError

from s_layer_semantic_formats import (
    KIND_MEMBER_TYPES,
    OSSIE_EXTENSION_KEY,
    OSSIE_VENDOR,
    OSSIE_VERSION,
    SLayerValidationError,
    normalize,
    ossie_extension,
    parse_block,
    read_ossie,
    write_ossie,
)
from tests.strategies import blocks

OSSIE_SCHEMA = json.loads(
    (Path(__file__).parent / "data" / "ossie-0.1.1.schema.json").read_text(encoding="utf-8")
)
OSSIE_VALIDATOR = Draft202012Validator(OSSIE_SCHEMA)

CURRENCY = {"value": {"kind": "currency", "currency": "USD"}, "label": "Revenue"}
COUNT = {"value": {"kind": "count"}}


def _expression(sql: str) -> dict[str, Any]:
    return {"dialects": [{"dialect": "ANSI_SQL", "expression": sql}]}


def _field(**extra: Any) -> dict[str, Any]:
    return {"name": "amount", "expression": _expression("amount"), **extra}


def _metric(**extra: Any) -> dict[str, Any]:
    return {"name": "revenue", "expression": _expression("SUM(orders.amount)"), **extra}


def _document(field: dict[str, Any], metric: dict[str, Any]) -> dict[str, Any]:
    return {
        "version": OSSIE_VERSION,
        "semantic_model": [
            {
                "name": "sales",
                "datasets": [{"name": "orders", "source": "db.s.orders", "fields": [field]}],
                "metrics": [metric],
            }
        ],
    }


def _validate_ossie(document: dict[str, Any]) -> None:
    OSSIE_VALIDATOR.validate(document)  # pyright: ignore[reportUnknownMemberType]


def _ours(member: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        entry
        for entry in member.get("custom_extensions", [])
        if entry["vendor_name"] == OSSIE_VENDOR and OSSIE_EXTENSION_KEY in json.loads(entry["data"])
    ]


class TestRoundTrip:
    @given(blocks)
    def test_a_written_block_reads_back_equal(self, data: dict[str, Any]) -> None:
        block = parse_block(data)
        for member in (_field(), _metric()):
            read = read_ossie(write_ossie(member, block))
            assert read == block
            assert read is not None
            assert normalize(read) == normalize(block)

    @given(blocks)
    def test_written_members_are_valid_ossie_0_1_1(self, data: dict[str, Any]) -> None:
        field = write_ossie(_field(dimension={"is_time": False}), data)
        metric = write_ossie(_metric(), data)
        _validate_ossie(_document(field, metric))

    @given(blocks)
    def test_writing_twice_keeps_one_entry_and_is_stable(self, data: dict[str, Any]) -> None:
        once = write_ossie(_field(), data)
        twice = write_ossie(once, data)
        assert twice == once
        assert len(_ours(twice)) == 1

    @given(blocks, blocks)
    def test_a_rewritten_block_reads_back_equal(
        self, first: dict[str, Any], second: dict[str, Any]
    ) -> None:
        rewritten = write_ossie(write_ossie(_metric(), first), second)
        assert read_ossie(rewritten) == parse_block(second)
        assert len(_ours(rewritten)) == 1

    @given(blocks)
    def test_member_type_check_matches_validate_block(self, data: dict[str, Any]) -> None:
        block = parse_block(data)
        member = write_ossie(_metric(), block)
        for member_type in ("metric", "fact", "dimension"):
            fits = member_type in KIND_MEMBER_TYPES[block.kind] and (
                member_type == "metric" or block.aggregation is None
            )
            if fits:
                assert read_ossie(member, member_type=member_type) == block
            else:
                with pytest.raises(SLayerValidationError):
                    read_ossie(member, member_type=member_type)


class TestExtensionEntry:
    def test_entry_is_common_with_sorted_compact_json(self) -> None:
        assert ossie_extension(CURRENCY) == {
            "vendor_name": "COMMON",
            "data": '{"s_layer":{"display":{"grouping":true,"negative":"minus"},'
            '"label":"Revenue","value":{"currency":"USD","kind":"currency"}}}',
        }

    def test_synonyms_are_not_in_the_entry(self) -> None:
        entry = ossie_extension({**COUNT, "synonyms": ["orders"]})
        assert "synonyms" not in json.loads(entry["data"])[OSSIE_EXTENSION_KEY]

    def test_ossie_0_1_1_refuses_a_custom_vendor_name(self) -> None:
        # Why the block rides on COMMON: 0.1.1 has a closed vendor list.
        field = _field(custom_extensions=[{"vendor_name": "S_LAYER", "data": "{}"}])
        with pytest.raises(ValidationError):
            _validate_ossie(_document(field, _metric()))

    def test_invalid_block_is_refused(self) -> None:
        with pytest.raises(SLayerValidationError) as raised:
            ossie_extension({"value": {"kind": "currency", "currency": "usd"}})
        assert raised.value.issues[0].path == "value.currency"


class TestWrite:
    def test_member_is_not_changed(self) -> None:
        member = _field(ai_context={"synonyms": ["old"], "examples": ["x"]})
        before = copy.deepcopy(member)
        write_ossie(member, {**COUNT, "synonyms": ["orders"]})
        assert member == before

    def test_synonyms_go_to_ai_context(self) -> None:
        written = write_ossie(_metric(), {**COUNT, "synonyms": ["orders", "sales"]})
        assert written["ai_context"] == {"synonyms": ["orders", "sales"]}

    def test_synonyms_replace_existing_ones_and_keep_other_ai_context_keys(self) -> None:
        member = _metric(ai_context={"synonyms": ["old"], "instructions": "Use for KPIs"})
        written = write_ossie(member, {**COUNT, "synonyms": ["orders"]})
        assert written["ai_context"] == {"synonyms": ["orders"], "instructions": "Use for KPIs"}

    def test_no_synonyms_keeps_synonyms_another_tool_wrote(self) -> None:
        # Another tool filled ai_context.synonyms and the block added later has none (as a
        # block rebuilt from an S_LAYER_SPEC tag does); adding the block must not lose them.
        context = {"synonyms": ["sales", "turnover"], "examples": ["How much did we sell?"]}
        written = write_ossie(_metric(ai_context=context), COUNT)
        assert written["ai_context"] == context
        block = read_ossie(written)
        assert block is not None
        assert block.synonyms == ["sales", "turnover"]

    def test_rewrite_without_synonyms_removes_the_old_blocks_synonyms(self) -> None:
        first = write_ossie(
            _metric(ai_context={"examples": ["How many orders?"]}),
            {**COUNT, "synonyms": ["orders"]},
        )
        rewritten = write_ossie(first, COUNT)
        assert rewritten["ai_context"] == {"examples": ["How many orders?"]}
        assert read_ossie(rewritten) == parse_block(COUNT)

    def test_rewrite_without_synonyms_drops_an_ai_context_left_empty(self) -> None:
        first = write_ossie(_metric(), {**COUNT, "synonyms": ["orders"]})
        assert "ai_context" not in write_ossie(first, CURRENCY)

    def test_no_synonyms_adds_no_ai_context(self) -> None:
        assert "ai_context" not in write_ossie(_metric(), COUNT)

    def test_block_synonyms_replace_another_tools_list(self) -> None:
        member = _metric(ai_context={"synonyms": ["sales"]})
        written = write_ossie(member, {**COUNT, "synonyms": ["orders"]})
        assert written["ai_context"] == {"synonyms": ["orders"]}

    def test_string_ai_context_kept_without_synonyms(self) -> None:
        assert write_ossie(_metric(ai_context="KPI"), COUNT)["ai_context"] == "KPI"

    def test_string_ai_context_becomes_instructions_with_synonyms(self) -> None:
        written = write_ossie(_metric(ai_context="KPI"), {**COUNT, "synonyms": ["orders"]})
        assert written["ai_context"] == {"instructions": "KPI", "synonyms": ["orders"]}
        _validate_ossie(_document(_field(), written))

    def test_ossie_label_is_left_alone(self) -> None:
        written = write_ossie(_field(label="Finance"), CURRENCY)
        assert written["label"] == "Finance"
        assert read_ossie(written) == parse_block(CURRENCY)

    def test_other_entries_are_kept_in_place(self) -> None:
        snowflake = {"vendor_name": "SNOWFLAKE", "data": '{"sample_values":["a"]}'}
        other_common = {"vendor_name": "COMMON", "data": '{"owner":"finance"}'}
        not_json = {"vendor_name": "COMMON", "data": "owner=finance"}
        member = _field(custom_extensions=[snowflake, other_common, not_json])
        written = write_ossie(member, CURRENCY)
        assert written["custom_extensions"] == [
            snowflake,
            other_common,
            not_json,
            ossie_extension(CURRENCY),
        ]

    def test_a_new_block_replaces_the_old_entry_in_place(self) -> None:
        snowflake = {"vendor_name": "SNOWFLAKE", "data": "{}"}
        member = write_ossie(_field(custom_extensions=[snowflake]), CURRENCY)
        member["custom_extensions"].append({"vendor_name": "DBT", "data": "{}"})
        rewritten = write_ossie(member, COUNT)
        assert [entry["vendor_name"] for entry in rewritten["custom_extensions"]] == [
            "SNOWFLAKE",
            "COMMON",
            "DBT",
        ]
        assert read_ossie(rewritten) == parse_block(COUNT)

    def test_two_block_entries_are_refused(self) -> None:
        entry = ossie_extension(COUNT)
        with pytest.raises(SLayerValidationError, match="more than one s_layer entry"):
            write_ossie(_field(custom_extensions=[entry, entry]), COUNT)

    @pytest.mark.parametrize("block", [COUNT, {**COUNT, "synonyms": ["orders"]}])
    @pytest.mark.parametrize(
        ("key", "value"),
        [("custom_extensions", {"vendor_name": "COMMON"}), ("ai_context", 3)],
    )
    def test_malformed_member_is_refused(
        self, key: str, value: object, block: dict[str, Any]
    ) -> None:
        with pytest.raises(SLayerValidationError) as raised:
            write_ossie(_field(**{key: value}), block)
        assert raised.value.issues[0].path == key


class TestRead:
    def test_member_without_a_block_reads_none(self) -> None:
        assert read_ossie(_metric()) is None

    def test_synonyms_alone_are_not_a_block(self) -> None:
        assert read_ossie(_metric(ai_context={"synonyms": ["orders"]})) is None

    def test_other_tools_common_entries_are_ignored(self) -> None:
        member = _field(
            custom_extensions=[
                {"vendor_name": "COMMON", "data": "not json"},
                {"vendor_name": "COMMON", "data": '["a list"]'},
                {"vendor_name": "COMMON", "data": '{"owner":"finance"}'},
                {"vendor_name": "SNOWFLAKE", "data": '{"s_layer":{"value":{"kind":"count"}}}'},
            ]
        )
        assert read_ossie(member) is None

    def test_synonyms_come_from_ai_context(self) -> None:
        member = _metric(
            custom_extensions=[ossie_extension(COUNT)], ai_context={"synonyms": ["orders"]}
        )
        assert read_ossie(member) == parse_block({**COUNT, "synonyms": ["orders"]})

    def test_synonyms_in_the_entry_are_refused(self) -> None:
        entry = {
            "vendor_name": "COMMON",
            "data": json.dumps({"s_layer": {**COUNT, "synonyms": []}}),
        }
        with pytest.raises(SLayerValidationError) as raised:
            read_ossie(_metric(custom_extensions=[entry]))
        assert raised.value.issues[0].path == "synonyms"

    def test_invalid_block_in_the_entry_is_refused_with_its_path(self) -> None:
        entry = {"vendor_name": "COMMON", "data": '{"s_layer":{"value":{"kind":"money"}}}'}
        with pytest.raises(SLayerValidationError) as raised:
            read_ossie(_metric(custom_extensions=[entry]))
        assert raised.value.issues[0].path == "value.kind"

    def test_entry_that_is_not_an_object_is_refused(self) -> None:
        entry = {"vendor_name": "COMMON", "data": '{"s_layer":"count"}'}
        with pytest.raises(SLayerValidationError, match="JSON object"):
            read_ossie(_metric(custom_extensions=[entry]))

    def test_two_block_entries_are_refused(self) -> None:
        entries = [ossie_extension(COUNT), ossie_extension(CURRENCY)]
        with pytest.raises(SLayerValidationError, match="more than one s_layer entry"):
            read_ossie(_metric(custom_extensions=entries))

    @pytest.mark.parametrize("synonyms", ["orders", [1, 2]])
    def test_bad_synonyms_are_refused(self, synonyms: object) -> None:
        member = _metric(
            custom_extensions=[ossie_extension(COUNT)], ai_context={"synonyms": synonyms}
        )
        with pytest.raises(SLayerValidationError) as raised:
            read_ossie(member)
        assert raised.value.issues[0].path == "ai_context.synonyms"

    @pytest.mark.parametrize(
        ("key", "value"),
        [("custom_extensions", {"vendor_name": "COMMON"}), ("ai_context", 3)],
    )
    def test_malformed_member_is_refused(self, key: str, value: object) -> None:
        member = _metric(custom_extensions=[ossie_extension(COUNT)])
        member[key] = value
        with pytest.raises(SLayerValidationError) as raised:
            read_ossie(member)
        assert raised.value.issues[0].path == key

    def test_string_ai_context_has_no_synonyms(self) -> None:
        member = _metric(custom_extensions=[ossie_extension(COUNT)], ai_context="Orders placed.")
        assert read_ossie(member) == parse_block(COUNT)

    @pytest.mark.parametrize(
        ("synonyms", "expected"),
        [
            (["orders", "sales", "orders"], ["orders", "sales"]),
            (["", "orders", ""], ["orders"]),
            (["sales", "", "orders", "sales"], ["sales", "orders"]),
            ([""], None),
            ([], None),
        ],
    )
    def test_repeated_and_empty_synonyms_are_dropped(
        self, synonyms: list[str], expected: list[str] | None
    ) -> None:
        member = _metric(
            custom_extensions=[ossie_extension(COUNT)], ai_context={"synonyms": synonyms}
        )
        _validate_ossie(_document(_field(), member))  # Ossie itself allows these lists
        block = read_ossie(member)
        assert block is not None
        assert block.synonyms == expected

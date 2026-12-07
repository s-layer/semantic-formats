"""Carry a block on an Apache Ossie (formerly OSI) field or metric."""

from __future__ import annotations

import copy
import json
from typing import TYPE_CHECKING, Any, Final, cast

from s_layer_semantic_formats._api import parse_block, validate_block
from s_layer_semantic_formats._errors import Issue, SLayerValidationError
from s_layer_semantic_formats._models import SemanticFormat, canonical_json

if TYPE_CHECKING:
    from collections.abc import Mapping

    from pydantic import JsonValue

    from s_layer_semantic_formats._models import MemberType

__all__ = [
    "OSSIE_EXTENSION_KEY",
    "OSSIE_VENDOR",
    "OSSIE_VERSION",
    "ossie_extension",
    "read_ossie",
    "write_ossie",
]

OSSIE_VERSION: Final = "0.1.1"
"""The Ossie specification version these functions write."""

OSSIE_VENDOR: Final = "COMMON"
"""
The ``vendor_name`` of the extension entry that carries the block.

Ossie 0.1.1 allows only ``COMMON``, ``SNOWFLAKE``, ``SALESFORCE``, ``DBT``, ``DATABRICKS``
and ``GOODDATA``, so the block goes under ``COMMON`` with its own key.
"""

OSSIE_EXTENSION_KEY: Final = "s_layer"
"""The key of the block inside the extension entry's JSON ``data``."""

_EXTENSIONS = "custom_extensions"
_AI_CONTEXT = "ai_context"
_SYNONYMS = "synonyms"


def _payload(block: SemanticFormat) -> dict[str, JsonValue]:
    data = block.normal_form()
    data.pop(_SYNONYMS, None)  # synonyms travel in ai_context.synonyms
    return data


def ossie_extension(block: Mapping[str, Any] | SemanticFormat) -> dict[str, str]:
    """
    Return the Ossie ``custom_extensions`` entry that carries a block.

    The entry's ``vendor_name`` is ``COMMON`` and its ``data`` is a JSON string, as Ossie 0.1.1
    requires: an object whose ``s_layer`` key holds the block's normal form, with sorted keys
    and no whitespace. ``synonyms`` are left out: they belong in the member's
    ``ai_context.synonyms``, which :func:`write_ossie` fills.

    Args:
        block: A block as loaded from YAML or JSON, or an already-parsed block.

    Returns:
        The extension entry.

    Raises:
        SLayerValidationError: ``block`` is a mapping that is not a valid block.

    Example:
        .. code-block:: python

            ossie_extension({"value": {"kind": "count"}, "label": "Orders"})
            # {'vendor_name': 'COMMON',
            #  'data': '{"s_layer":{"display":{"grouping":true,"negative":"minus"},'
            #          '"label":"Orders","value":{"kind":"count"}}}'}
    """
    payload = _payload(parse_block(block))
    return {"vendor_name": OSSIE_VENDOR, "data": canonical_json({OSSIE_EXTENSION_KEY: payload})}


def _extension_payload(entry: object) -> dict[str, Any] | None:
    """The decoded ``data`` of a ``COMMON`` entry that holds the block key, else ``None``."""
    if not isinstance(entry, dict):
        return None
    entry_dict = cast("dict[str, Any]", entry)
    if entry_dict.get("vendor_name") != OSSIE_VENDOR:
        return None
    raw: object = entry_dict.get("data")
    if not isinstance(raw, str):
        return None
    try:
        decoded: object = json.loads(raw)
    except ValueError:
        return None  # another tool's COMMON entry; not ours to judge
    if not isinstance(decoded, dict) or OSSIE_EXTENSION_KEY not in decoded:
        return None
    return cast("dict[str, Any]", decoded)


def _entries(member: Mapping[str, Any]) -> list[Any]:
    entries: object = member.get(_EXTENSIONS)
    if entries is None:
        return []
    if not isinstance(entries, list):
        raise SLayerValidationError([Issue(_EXTENSIONS, "must be a list")])
    return cast("list[Any]", entries)


def _member_name(member: Mapping[str, Any]) -> str:
    name: object = member.get("name")
    return name if isinstance(name, str) else "(unnamed)"


def write_ossie(
    member: Mapping[str, Any], block: Mapping[str, Any] | SemanticFormat
) -> dict[str, Any]:
    """
    Return a copy of an Ossie field or metric that carries a block.

    The block's ``synonyms`` become ``ai_context.synonyms``, Ossie's own slot for them,
    replacing any list already there. A block without synonyms on a member that carries no
    block yet leaves ``ai_context`` alone, so synonyms that another tool wrote (such as
    Snowflake's Ossie export, from the view's ``WITH SYNONYMS``) survive adding a block; they
    become the block's synonyms from then on. On a member that already carries a block, the
    synonyms belong to that block, so a new block without synonyms removes them (and an
    ``ai_context`` left empty). Everything else travels in one ``COMMON``
    ``custom_extensions`` entry (see :func:`ossie_extension`), which replaces the entry an
    earlier write left. Other keys and other vendors' entries are kept as they are.

    A string ``ai_context`` is kept as is when the block has no synonyms. Otherwise it
    becomes ``{"instructions": <the string>, "synonyms": [...]}``, the object form Ossie
    defines for it.

    Ossie's own ``label`` key is "for categorization", not a display label, so the block's
    ``label`` stays in the extension entry and the member's ``label`` is left alone.

    Args:
        member: An Ossie 0.1.1 field (on a dataset) or metric (on the semantic model).
        block: A block as loaded from YAML or JSON, or an already-parsed block.

    Returns:
        The updated copy; ``member`` itself is not changed.

    Raises:
        SLayerValidationError: ``block`` is a mapping that is not a valid block, the member
            already holds more than one block entry, or its ``custom_extensions`` or
            ``ai_context`` has the wrong shape.

    Example:
        .. code-block:: python

            field = {"name": "amount", "expression": {"dialects": [
                {"dialect": "ANSI_SQL", "expression": "amount"}]}}
            field = write_ossie(field, {"value": {"kind": "currency", "currency": "USD"},
                                        "synonyms": ["sales"]})
            field["ai_context"]  # {'synonyms': ['sales']}
    """
    parsed = parse_block(block)
    out: dict[str, Any] = copy.deepcopy(dict(member))
    entries = _entries(out)
    ours = [index for index, entry in enumerate(entries) if _extension_payload(entry)]
    if len(ours) > 1:
        raise SLayerValidationError(
            [Issue(_EXTENSIONS, f"member {_member_name(out)!r} holds more than one s_layer entry")]
        )
    entry = ossie_extension(parsed)
    if ours:
        entries[ours[0]] = entry
    else:
        entries.append(entry)
    out[_EXTENSIONS] = entries

    context: object = out.get(_AI_CONTEXT)
    if parsed.synonyms:
        synonyms = list(parsed.synonyms)
        if context is None:
            out[_AI_CONTEXT] = {_SYNONYMS: synonyms}
        elif isinstance(context, str):
            out[_AI_CONTEXT] = {"instructions": context, _SYNONYMS: synonyms}
        elif isinstance(context, dict):
            cast("dict[str, Any]", context)[_SYNONYMS] = synonyms
        else:
            raise SLayerValidationError([Issue(_AI_CONTEXT, "must be a string or an object")])
    elif context is not None and not isinstance(context, (str, dict)):
        raise SLayerValidationError([Issue(_AI_CONTEXT, "must be a string or an object")])
    elif ours and isinstance(context, dict):
        # The member already carried a block, so its synonyms are that block's: drop them.
        context_dict = cast("dict[str, Any]", context)
        context_dict.pop(_SYNONYMS, None)
        if not context_dict:
            del out[_AI_CONTEXT]
    return out


def _synonyms(member: Mapping[str, Any]) -> list[str] | None:
    """
    The member's ``ai_context.synonyms`` as block synonyms, else ``None``.

    Ossie lets that list repeat entries and hold empty strings; a block's synonyms are
    distinct and non-empty, so empty strings and repeats (after the first) are dropped.
    """
    context: object = member.get(_AI_CONTEXT)
    if context is None or isinstance(context, str):
        return None
    if not isinstance(context, dict):
        raise SLayerValidationError([Issue(_AI_CONTEXT, "must be a string or an object")])
    synonyms: object = cast("dict[str, Any]", context).get(_SYNONYMS)
    if synonyms is None:
        return None
    if not isinstance(synonyms, list) or not all(
        isinstance(item, str) for item in cast("list[object]", synonyms)
    ):
        raise SLayerValidationError(
            [Issue(f"{_AI_CONTEXT}.{_SYNONYMS}", "must be a list of strings")]
        )
    kept = [item for item in dict.fromkeys(cast("list[str]", synonyms)) if item]
    return kept or None


def read_ossie(
    member: Mapping[str, Any], *, member_type: MemberType | None = None
) -> SemanticFormat | None:
    """
    Rebuild the block an Ossie field or metric carries, if it carries one.

    The block comes from the ``COMMON`` ``custom_extensions`` entry whose JSON ``data`` has an
    ``s_layer`` key, and its synonyms from ``ai_context.synonyms``, leaving out the empty
    strings and repeats that Ossie allows there but a block does not. ``COMMON`` entries
    without that key belong to other tools and are ignored, as are other vendors' entries.

    Args:
        member: An Ossie 0.1.1 field or metric.
        member_type: When given, also check the kind applies to this member type.

    Returns:
        The block :func:`write_ossie` wrote, plus any synonyms the member already had when
        that block had none; ``None`` when the member carries no block, even if it has
        synonyms.

    Raises:
        SLayerValidationError: The member holds more than one block entry, the entry holds
            ``synonyms`` (they belong in ``ai_context``) or an invalid block, its
            ``custom_extensions`` is not a list, its ``ai_context`` is neither a string nor an
            object, or ``ai_context.synonyms`` is not a list of strings. Issues found in the
            block have paths inside the block, such as ``value.kind``; issues with the
            member's own shape name the member key, such as ``ai_context.synonyms``.
    """
    payloads = [found for entry in _entries(member) if (found := _extension_payload(entry))]
    if not payloads:
        return None
    if len(payloads) > 1:
        raise SLayerValidationError(
            [
                Issue(
                    _EXTENSIONS,
                    f"member {_member_name(member)!r} holds more than one s_layer entry",
                )
            ]
        )
    data: object = payloads[0][OSSIE_EXTENSION_KEY]
    if not isinstance(data, dict):
        raise SLayerValidationError([Issue("", "the s_layer entry must hold a JSON object")])
    block_data = dict(cast("dict[str, Any]", data))
    if _SYNONYMS in block_data:
        raise SLayerValidationError(
            [Issue(_SYNONYMS, "must not appear in the extension entry; use ai_context.synonyms")]
        )
    synonyms = _synonyms(member)
    if synonyms is not None:
        block_data[_SYNONYMS] = synonyms
    if member_type is None:
        return parse_block(block_data)
    return validate_block(block_data, member_type)

.. meta::
   :description: Write an s_layer block onto an Apache Ossie field or metric and read it back

.. py:currentmodule:: s_layer_semantic_formats

.. _howto-round-trip-ossie:

Carry a block in an Apache Ossie document
=========================================

`Apache Ossie <https://github.com/apache/ossie>`_ (formerly the Open Semantic Interchange, OSI)
is a vendor-neutral YAML or JSON format for semantic models. Use this guide when your tool
exports a semantic model as Ossie and the metrics, facts and dimensions carry ``s_layer``
blocks, or when it imports an Ossie document that may carry them. The block you read back is
equal to the one you wrote.

Before you start
----------------

- Install the package: ``pip install s-layer-semantic-formats``.
- These functions write Ossie 0.1.1 (:py:data:`OSSIE_VERSION`), the released version that
  Snowflake and dbt Core read and write. They work on one Ossie field (a fact or dimension in
  a dataset's ``fields``) or metric (in the semantic model's ``metrics``) at a time, as plain
  dicts; building the rest of the document is up to your tool.
- Know where each part of the block goes:

  .. list-table::
     :header-rows: 1
     :widths: 35 65

     * - Where on the field or metric
       - What it holds
     * - ``ai_context.synonyms``
       - ``synonyms``: Ossie has its own slot for them
     * - A ``custom_extensions`` entry with ``vendor_name: COMMON``
       - The rest of the block, under an ``s_layer`` key in the entry's JSON ``data``

  Ossie 0.1.1 accepts only six vendor names (``COMMON``, ``SNOWFLAKE``, ``SALESFORCE``,
  ``DBT``, ``DATABRICKS``, ``GOODDATA``), so the block can't have a vendor entry of its own.
  Ossie's ``label`` key is "for categorization", not a display label, so the block's
  ``label`` stays in the extension entry.

Write a block
-------------

:py:func:`write_ossie` returns a copy of the field or metric with the block on it:

.. code-block:: python

   import json

   from s_layer_semantic_formats import write_ossie

   metric = {
       "name": "revenue",
       "expression": {"dialects": [{"dialect": "ANSI_SQL", "expression": "SUM(orders.amount)"}]},
       "description": "Total order value",
   }
   metric = write_ossie(
       metric,
       {
           "value": {"kind": "currency", "currency": "USD"},
           "display": {"decimals": {"max": 0}, "compact": "auto"},
           "label": "Revenue",
           "synonyms": ["sales", "turnover"],
       },
   )
   print(metric["ai_context"])
   print(json.dumps(metric["custom_extensions"], indent=2))

.. code-block:: text

   {'synonyms': ['sales', 'turnover']}
   [
     {
       "vendor_name": "COMMON",
       "data": "{\"s_layer\":{\"display\":{\"compact\":\"auto\",\"decimals\":[0,0],\"grouping\":true,\"negative\":\"minus\"},\"label\":\"Revenue\",\"value\":{\"currency\":\"USD\",\"kind\":\"currency\"}}}"
     }
   ]

``data`` is a JSON string, as Ossie 0.1.1 requires, holding the block's normal form with
sorted keys and no whitespace, so the same block always writes the same string.

Writing again replaces the entry rather than adding a second one. Other keys, other vendors'
entries and other tools' ``COMMON`` entries are kept as they are. A block with synonyms
replaces ``ai_context.synonyms``. A block without synonyms, written on a member that has no
block yet, leaves ``ai_context`` alone, so synonyms another tool wrote are kept and read
back as the block's. Once a member carries a block, its
synonyms are that block's, so rewriting it with a block that has none removes them. A string
``ai_context`` is kept as is, unless the block has synonyms: then it becomes
``{"instructions": <the string>, "synonyms": [...]}``.

If you need only the extension entry, call :py:func:`ossie_extension`.

Read a block back
-----------------

Pass the field or metric to :py:func:`read_ossie`. Pass ``member_type`` to also check that the
kind fits the member:

.. code-block:: python

   from s_layer_semantic_formats import read_ossie

   metric = {
       "name": "revenue",
       "expression": {"dialects": [{"dialect": "ANSI_SQL", "expression": "SUM(orders.amount)"}]},
       "ai_context": {"synonyms": ["sales", "turnover"]},
       "custom_extensions": [
           {"vendor_name": "SNOWFLAKE", "data": '{"access_modifier":"public_access"}'},
           {
               "vendor_name": "COMMON",
               "data": '{"s_layer":{"display":{"compact":"auto","decimals":[0,0],'
               '"grouping":true,"negative":"minus"},"label":"Revenue",'
               '"value":{"currency":"USD","kind":"currency"}}}',
           },
       ],
   }

   block = read_ossie(metric, member_type="metric")
   print(block.kind, block.label, block.synonyms)
   print(read_ossie({"name": "region", "expression": metric["expression"]}))

.. code-block:: text

   currency Revenue ['sales', 'turnover']
   None

A member with no ``s_layer`` entry reads as ``None``, even when it has synonyms: without the
entry there is no kind.

Load the document into Snowflake
--------------------------------

Snowflake's ``SYSTEM$CREATE_SEMANTIC_VIEW_FROM_OSSIE_YAML`` (in Preview when this was checked,
December 2026) reads only Ossie 0.1.1, and only takes ``ai_context`` as a string, on the
semantic model and on each field. A document in which :py:func:`write_ossie` wrote
``ai_context.synonyms`` is valid Ossie, but Snowflake refuses all of it:

.. code-block:: text

   Invalid OSI YAML format: Cannot deserialize value of type `java.lang.String` from Object value

Snowflake has no other way to import synonyms either, so they don't reach the view. Of the
``s_layer`` entries, Snowflake keeps the ones on fields and on the semantic model, and
re-exports them unchanged; it drops the ones on metrics, together with every other extension
and ``ai_context`` on a metric.

To load such a document, turn each ``ai_context`` object back into a string first. This keeps
only the instructions; synonyms, examples and any other keys in the object are dropped:

.. code-block:: python

   def flatten_ai_context(node):
       if isinstance(node, dict):
           context = node.get("ai_context")
           if isinstance(context, dict):
               if context.get("instructions"):
                   node["ai_context"] = context["instructions"]
               else:
                   del node["ai_context"]
           for value in node.values():
               flatten_ai_context(value)
       elif isinstance(node, list):
           for item in node:
               flatten_ai_context(item)

When you control how the view is created, Snowflake's own ``CREATE SEMANTIC VIEW`` statement
carries more than Ossie can, synonyms included. dbt-s-layer creates Snowflake views that way.

Troubleshooting
---------------

:py:func:`read_ossie` and :py:func:`write_ossie` raise :py:class:`SLayerValidationError`:

.. list-table::
   :header-rows: 1
   :widths: 50 50

   * - Message
     - Cause
   * - ``custom_extensions: member '...' holds more than one s_layer entry``
     - Two ``COMMON`` entries carry an ``s_layer`` key. Keep one.
   * - ``synonyms: must not appear in the extension entry; use ai_context.synonyms``
     - The entry's block holds ``synonyms``. Move them to ``ai_context.synonyms``.
   * - ``ai_context.synonyms: must be a list of strings``
     - The member's synonyms are a single string or hold other values.
   * - ``(block): the s_layer entry must hold a JSON object``
     - The ``s_layer`` key holds a string, list or number.
   * - A path inside the block, such as ``value.kind: kind 'count' applies to a metric, not a dimension``
     - The block itself is invalid, or does not fit ``member_type``.

``COMMON`` entries whose ``data`` is not JSON, or has no ``s_layer`` key, belong to other tools
and are ignored.

See also
--------

- :ref:`howto-round-trip-tags` -- the same block as Snowflake and DuckDB tag values
- :ref:`explanation-normal-form` -- why the same block always writes the same string

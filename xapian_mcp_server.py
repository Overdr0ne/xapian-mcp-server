#!/usr/bin/env python3
"""
Xapian MCP Server - Generic Interface to Xapian Databases

Provides Claude with direct access to any Xapian search database through MCP.
Supports full-text search, document inspection, and database exploration.
"""

import os
import sys
import json
import asyncio
from typing import Sequence
import xapian
from mcp.server.models import InitializationOptions
from mcp.server import NotificationOptions, Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

# Configuration from environment
XAPIAN_DB_PATH = os.environ.get('XAPIAN_DB_PATH')
XAPIAN_STEMMER = os.environ.get('XAPIAN_STEMMER', 'none')

if not XAPIAN_DB_PATH:
    print("Error: XAPIAN_DB_PATH environment variable is required", file=sys.stderr)
    sys.exit(1)

XAPIAN_DB_PATH = os.path.expanduser(XAPIAN_DB_PATH)


def _parse_prefix_map(env_val):
    """Parse 'fieldname:PREFIX,...' env var into a list of (fieldname, PREFIX) pairs."""
    pairs = []
    for entry in env_val.split(','):
        entry = entry.strip()
        if not entry:
            continue
        if ':' in entry:
            name, prefix = entry.split(':', 1)
            pairs.append((name.strip(), prefix.strip()))
        else:
            pairs.append((entry.lower(), entry))
    return pairs


# Boolean prefixes: field values used as filters, not ranked (e.g. date:D, type:T)
# Format: "fieldname:PREFIX,..." e.g. "date:D,type:T,id:Q"
XAPIAN_BOOLEAN_PREFIXES = _parse_prefix_map(
    os.environ.get('XAPIAN_BOOLEAN_PREFIXES', ''))

# Non-boolean prefixes: field values contribute to relevance ranking (e.g. title:S)
# Format: "fieldname:PREFIX,..." e.g. "title:S,author:A"
XAPIAN_PREFIXES = _parse_prefix_map(
    os.environ.get('XAPIAN_PREFIXES', ''))

# Optional: value slot number containing a sortable date (xapian.sortable_serialise float)
_slot_env = os.environ.get('XAPIAN_SORT_VALUE_SLOT')
XAPIAN_SORT_VALUE_SLOT = int(_slot_env) if _slot_env is not None else None

# Optional: field name in the data blob whose value is a Unix timestamp (e.g. "fmtime" for Recoll)
# Recoll stores it as "0<timestamp>" (leading zero), so we strip a leading "0" if present.
XAPIAN_DATE_FIELD = os.environ.get('XAPIAN_DATE_FIELD')

# Initialize database connection
db = None
try:
    db = xapian.Database(XAPIAN_DB_PATH)
except xapian.DatabaseOpeningError as e:
    print(f"Error opening database at {XAPIAN_DB_PATH}: {e}", file=sys.stderr)
    sys.exit(1)

server = Server("xapian-search")


def decode(val):
    """Decode bytes to string if needed."""
    if isinstance(val, bytes):
        return val.decode('utf-8', errors='replace')
    return val


def _parse_data_blob(data):
    """Parse a key=value data blob into a dict."""
    result = {}
    for line in data.splitlines():
        if '=' in line:
            k, _, v = line.partition('=')
            result[k] = v
    return result


def _extract_timestamp(data, field):
    """Extract a Unix timestamp from a data blob field. Returns None if not found."""
    fields = _parse_data_blob(data)
    val = fields.get(field)
    if val is None:
        return None
    val = val.lstrip('0') or '0'  # Recoll prefixes timestamps with '0'
    try:
        return int(val)
    except ValueError:
        return None


def make_query_parser():
    """Create a configured QueryParser."""
    qp = xapian.QueryParser()
    qp.set_database(db)
    if XAPIAN_STEMMER != 'none':
        try:
            qp.set_stemmer(xapian.Stem(XAPIAN_STEMMER))
            qp.set_stemming_strategy(xapian.QueryParser.STEM_SOME)
        except xapian.InvalidArgumentError:
            pass  # invalid stemmer language, skip
    for fieldname, prefix in XAPIAN_BOOLEAN_PREFIXES:
        qp.add_boolean_prefix(fieldname, prefix)
    for fieldname, prefix in XAPIAN_PREFIXES:
        qp.add_prefix(fieldname, prefix)
    return qp


QUERY_FLAGS = (xapian.QueryParser.FLAG_BOOLEAN |
               xapian.QueryParser.FLAG_PHRASE |
               xapian.QueryParser.FLAG_LOVEHATE |
               xapian.QueryParser.FLAG_WILDCARD |
               xapian.QueryParser.FLAG_SPELLING_CORRECTION)


def format_match(m):
    """Format an MSet match as a dict."""
    doc = m.document
    data = decode(doc.get_data())
    result = {
        "rank": m.rank + 1,
        "docid": m.docid,
        "weight": round(m.weight, 4),
        "percent": m.percent,
    }
    if len(data) > 500:
        result["data"] = data[:500]
        result["data_truncated"] = True
        result["data_length"] = len(data)
    else:
        result["data"] = data
    return result


def json_response(obj):
    """Return a TextContent JSON response."""
    return [TextContent(type="text", text=json.dumps(obj, indent=2))]


def error_response(msg):
    """Return a TextContent error response."""
    return [TextContent(type="text", text=json.dumps({"error": msg}, indent=2))]


@server.list_tools()
async def handle_list_tools() -> list[Tool]:
    return [
        Tool(
            name="search",
            description="""Full-text search using Xapian query syntax.

            Supports:
            - Boolean operators: AND, OR, NOT, XOR
            - Phrases: "exact phrase"
            - Wildcards: prefix*
            - Love/hate: +required -excluded
            - Field prefixes: fieldname:value (configured via XAPIAN_BOOLEAN_PREFIXES / XAPIAN_PREFIXES)

            Examples:
            - "todo" - simple keyword search
            - "todo AND blog" - boolean search
            - '"exact phrase"' - phrase search
            - "prefix*" - wildcard search
            - "notes date:20251215" - filter by field value (if date boolean prefix is configured)
            - "report type:text/plain" - filter by field value (if type boolean prefix is configured)""",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search query string",
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "Maximum results to return (default: 20)",
                        "default": 20,
                    },
                    "offset": {
                        "type": "integer",
                        "description": "Results offset for pagination (default: 0)",
                        "default": 0,
                    },
                    "sort_by": {
                        "type": "string",
                        "description": "Sort order: 'relevance' (default), 'date_desc' (newest first), 'date_asc' (oldest first). Requires XAPIAN_SORT_VALUE_SLOT or XAPIAN_DATE_FIELD to be configured.",
                        "enum": ["relevance", "date_desc", "date_asc"],
                        "default": "relevance",
                    },
                },
                "required": ["query"],
            },
        ),
        Tool(
            name="get_document",
            description="""Retrieve a document by its docid.

            Returns the document's stored data. Optionally includes term list
            and value slots for detailed inspection.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "docid": {
                        "type": "integer",
                        "description": "Document ID (from search results)",
                    },
                    "include_terms": {
                        "type": "boolean",
                        "description": "Include document terms with frequencies (default: false)",
                        "default": False,
                    },
                    "include_values": {
                        "type": "boolean",
                        "description": "Include value slots (default: false)",
                        "default": False,
                    },
                },
                "required": ["docid"],
            },
        ),
        Tool(
            name="database_info",
            description="""Get database statistics and metadata.

            Returns document count, average document length, UUID,
            and other database information.""",
            inputSchema={
                "type": "object",
                "properties": {},
            },
        ),
        Tool(
            name="list_terms",
            description="""Browse terms in the database with optional prefix filter.

            Useful for discovering what's indexed and understanding the database
            schema. Many Xapian databases use uppercase letter prefixes for
            field-specific terms (e.g., S for subject, T for type).""",
            inputSchema={
                "type": "object",
                "properties": {
                    "prefix": {
                        "type": "string",
                        "description": "Term prefix filter (default: empty for all terms)",
                        "default": "",
                    },
                    "max_terms": {
                        "type": "integer",
                        "description": "Maximum terms to return (default: 100)",
                        "default": 100,
                    },
                },
            },
        ),
        Tool(
            name="spelling_suggestion",
            description="""Get spelling corrections for a query.

            Uses Xapian's built-in spelling dictionary. Only works if the
            database was indexed with spelling data.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Query to check spelling for",
                    },
                    "max_edit_distance": {
                        "type": "integer",
                        "description": "Maximum edit distance (default: 2)",
                        "default": 2,
                    },
                },
                "required": ["query"],
            },
        ),
    ]


@server.call_tool()
async def handle_call_tool(name: str, arguments: dict) -> Sequence[TextContent]:
    try:
        if name == "search":
            return handle_search(arguments)
        elif name == "get_document":
            return handle_get_document(arguments)
        elif name == "database_info":
            return handle_database_info()
        elif name == "list_terms":
            return handle_list_terms(arguments)
        elif name == "spelling_suggestion":
            return handle_spelling(arguments)
        else:
            return error_response(f"Unknown tool: {name}")
    except Exception as e:
        return error_response(str(e))


def handle_search(arguments):
    query_str = arguments["query"]
    max_results = min(arguments.get("max_results", 20), 1000)
    offset = arguments.get("offset", 0)
    sort_by = arguments.get("sort_by", "relevance")

    qp = make_query_parser()

    try:
        query = qp.parse_query(query_str, QUERY_FLAGS)
    except xapian.QueryParserError as e:
        return error_response(f"Query parse error: {e}")

    enquire = xapian.Enquire(db)
    enquire.set_query(query)

    if sort_by in ("date_asc", "date_desc"):
        descending = (sort_by == "date_desc")
        if XAPIAN_SORT_VALUE_SLOT is not None:
            # Native Xapian value-slot sort (fast, globally correct)
            enquire.set_sort_by_value(XAPIAN_SORT_VALUE_SLOT, descending)
            mset = enquire.get_mset(offset, max_results)
            results = [format_match(m) for m in mset]
            total = mset.get_matches_estimated()
        elif XAPIAN_DATE_FIELD:
            # Post-processing sort: fetch all matches, sort by parsed field, page
            mset = enquire.get_mset(0, min(db.get_doccount(), 5000))
            total = mset.get_matches_estimated()

            def _ts(m):
                data = decode(m.document.get_data())
                ts = _extract_timestamp(data, XAPIAN_DATE_FIELD)
                return ts if ts is not None else 0

            sorted_matches = sorted(mset, key=_ts, reverse=descending)
            page = sorted_matches[offset:offset + max_results]
            results = [format_match(m) for m in page]
        else:
            return error_response(
                "sort_by='date_*' requires XAPIAN_SORT_VALUE_SLOT or XAPIAN_DATE_FIELD "
                "to be configured in the server environment."
            )
    else:
        mset = enquire.get_mset(offset, max_results)
        results = [format_match(m) for m in mset]
        total = mset.get_matches_estimated()

    response = {
        "query": query_str,
        "parsed_query": str(query),
        "total_matches_estimated": total,
        "offset": offset,
        "returned": len(results),
        "sort_by": sort_by,
        "results": results,
    }

    suggestion = decode(qp.get_corrected_query_string())
    if suggestion:
        response["spelling_suggestion"] = suggestion

    return json_response(response)


def handle_get_document(arguments):
    docid = arguments["docid"]
    include_terms = arguments.get("include_terms", False)
    include_values = arguments.get("include_values", False)

    try:
        doc = db.get_document(docid)
    except xapian.DocNotFoundError:
        return error_response(f"Document {docid} not found")

    data = decode(doc.get_data())

    result = {
        "docid": docid,
        "data": data,
        "data_length": len(data),
    }

    if include_terms:
        terms = []
        for term in doc.termlist():
            t = decode(term.term)
            entry = {"term": t, "wdf": term.wdf}
            positions = list(db.positionlist(docid, term.term))
            if positions:
                entry["positions"] = positions[:20]  # limit to first 20
            terms.append(entry)
        result["terms"] = terms
        result["term_count"] = len(terms)

    if include_values:
        values = {}
        for i in range(256):
            val = doc.get_value(i)
            if val:
                values[str(i)] = decode(val)
        result["values"] = values

    return json_response(result)


def handle_database_info():
    result = {
        "path": XAPIAN_DB_PATH,
        "doc_count": db.get_doccount(),
        "last_docid": db.get_lastdocid(),
        "average_length": round(db.get_avlength(), 2),
        "uuid": decode(db.get_uuid()),
        "has_positions": db.has_positions(),
        "stemmer": XAPIAN_STEMMER,
    }

    # Count unique term prefixes (uppercase)
    prefixes = set()
    for term in db.allterms():
        t = decode(term.term)
        if t and t[0].isupper():
            prefix = ''
            for ch in t:
                if ch.isupper():
                    prefix += ch
                else:
                    break
            prefixes.add(prefix)
    if prefixes:
        result["term_prefixes"] = sorted(prefixes)

    return json_response(result)


def handle_list_terms(arguments):
    prefix = arguments.get("prefix", "")
    max_terms = min(arguments.get("max_terms", 100), 1000)

    terms = []
    for term in db.allterms(prefix):
        if len(terms) >= max_terms:
            break
        t = decode(term.term)
        terms.append({
            "term": t,
            "termfreq": db.get_termfreq(term.term),
        })

    return json_response({
        "prefix": prefix,
        "returned": len(terms),
        "terms": terms,
    })


def handle_spelling(arguments):
    query_str = arguments["query"]
    max_edit = arguments.get("max_edit_distance", 2)

    qp = make_query_parser()
    qp.parse_query(query_str, QUERY_FLAGS)
    suggestion = decode(qp.get_corrected_query_string())

    return json_response({
        "original": query_str,
        "suggestion": suggestion if suggestion else None,
        "has_suggestion": bool(suggestion),
    })


async def main():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            InitializationOptions(
                server_name="xapian-search",
                server_version="0.1.0",
                capabilities=server.get_capabilities(
                    notification_options=NotificationOptions(),
                    experimental_capabilities={},
                ),
            ),
        )


if __name__ == "__main__":
    asyncio.run(main())

# Xapian MCP Server

Generic search interface for any [Xapian](https://xapian.org/) database
through the [Model Context Protocol](https://modelcontextprotocol.io/).

## Overview

This MCP server provides Claude with direct access to Xapian search databases.
Unlike application-specific wrappers, it works with any Xapian database
regardless of the application that created it — Recoll, Notmuch, Omega, or
custom applications.

## Requirements

- Python 3.10+
- [python-xapian](https://xapian.org/docs/bindings/python/)
- [MCP Python SDK](https://pypi.org/project/mcp/)

## Installation

### 1. Install dependencies

```bash
# Arch/Manjaro
sudo pacman -S python-xapian

# Ubuntu/Debian
sudo apt install python3-xapian

# MCP SDK
pip install mcp
```

### 2. Configure Claude Code

```bash
claude mcp add --transport stdio xapian-search \
  --env XAPIAN_DB_PATH=/path/to/xapian/database \
  -- python3 /path/to/xapian_mcp_server.py
```

### 3. Verify

```bash
claude mcp list
```

## Configuration

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `XAPIAN_DB_PATH` | yes | — | Path to Xapian database directory |
| `XAPIAN_STEMMER` | no | `none` | Stemming language (`none`, `english`, `french`, etc.) |

### Stemming note

Set `XAPIAN_STEMMER=none` (the default) for databases that store unstemmed
terms, such as those created by Recoll. Set it to `english` (or another
language) for databases that use Xapian's standard stemming convention
(Z-prefixed stemmed terms).

## Tools

### search

Full-text search using Xapian's QueryParser.

```
query: "todo AND blog"    # Boolean operators
query: '"exact phrase"'   # Phrase search
query: "prefix*"          # Wildcard
query: "+required -excluded"  # Love/hate
```

**Parameters:** `query` (required), `max_results` (default: 20), `offset` (default: 0)

### get_document

Retrieve a document by its docid from search results.

**Parameters:** `docid` (required), `include_terms` (default: false), `include_values` (default: false)

### database_info

Database statistics: document count, average length, UUID, term prefixes.

### list_terms

Browse indexed terms with optional prefix filtering. Useful for discovering
the schema of an unknown database.

**Parameters:** `prefix` (default: ""), `max_terms` (default: 100)

### spelling_suggestion

Spelling corrections using Xapian's built-in dictionary.

**Parameters:** `query` (required), `max_edit_distance` (default: 2)

## Compatible databases

Works with Xapian databases created by:

- [Recoll](https://www.recoll.org/) — personal file indexing
- [Notmuch](https://notmuchmail.org/) — email search
- [Omega](https://xapian.org/docs/omega/) — web search
- Any custom application using the Xapian library

## Testing

```bash
# Test the Xapian API directly
XAPIAN_DB_PATH=~/.config/recoll/xapiandb python3 test_xapian_api.py

# Run the server standalone (will wait for MCP input on stdin)
XAPIAN_DB_PATH=~/.config/recoll/xapiandb python3 xapian_mcp_server.py
```

## License

Apache 2.0

# Xapian MCP Server

Generic interface to any Xapian search database via Model Context Protocol.

## Project Overview

This MCP server provides Claude AI with direct access to Xapian databases, enabling search and inspection of any Xapian-indexed data. Unlike application-specific wrappers (e.g. Recoll), this server uses python-xapian directly and works with any Xapian database regardless of the application that created it.

## Architecture

```
Claude → MCP Server → python-xapian → Xapian Database (generic)
```

## MCP Tools Provided

1. **search** - Full-text search using QueryParser
   - Supports: AND, OR, NOT, XOR, phrases, wildcards, +required/-excluded
   - Returns: docid, rank, weight, percent, document data

2. **get_document** - Retrieve document by docid
   - Returns: data blob, optionally terms with positions and value slots

3. **database_info** - Database statistics
   - Returns: doc count, average length, UUID, term prefixes

4. **list_terms** - Browse indexed terms
   - Optional prefix filtering for schema discovery
   - Returns: terms with term frequency

5. **spelling_suggestion** - Spelling corrections
   - Uses Xapian's built-in spelling dictionary (if available)

## Configuration

**Required:**
- `XAPIAN_DB_PATH`: Path to Xapian database directory

**Optional:**
- `XAPIAN_STEMMER`: Stemming language (default: `none`)
  - Use `none` for databases that store unstemmed terms (e.g. Recoll)
  - Use `english` etc. for databases with standard Xapian stemming

**MCP Configuration:**
```bash
claude mcp add --transport stdio xapian-search \
  --env XAPIAN_DB_PATH=~/.config/recoll/xapiandb \
  -- python3 /home/sam/src/xapian-mcp-server/xapian_mcp_server.py
```

## Dependencies

- Python 3.10+
- python-xapian (Arch: `pacman -S python-xapian`)
- mcp Python package

## Development

**Test Xapian API directly:**
```bash
python3 test_xapian_api.py
```

**Run MCP server standalone:**
```bash
XAPIAN_DB_PATH=~/.config/recoll/xapiandb python3 xapian_mcp_server.py
```

## File Organization

```
.
├── xapian_mcp_server.py   # Main MCP server
├── test_xapian_api.py     # API testing
├── README.md              # User documentation
├── CLAUDE.md              # This file
└── LICENSE                # MIT
```

## Notes

- Document data format is application-specific (Recoll uses key=value pairs, other apps may use JSON/XML/etc.)
- Term prefixes vary by application (Recoll: S=subject, T=type, D=date, Q=unique ID, etc.)
- Use `list_terms` and `database_info` to discover schema of unknown databases
- Default stemmer is `none` because many databases (including Recoll) store unstemmed terms

## Git Workflow

Granular, atomic commits following Linux kernel style.

#!/usr/bin/env python3
"""Test Xapian Python API directly against a database."""

import os
import sys
import xapian


def decode(val):
    """Decode bytes to string if needed."""
    if isinstance(val, bytes):
        return val.decode('utf-8', errors='replace')
    return val


db_path = os.environ.get('XAPIAN_DB_PATH',
                         os.path.expanduser('~/.config/recoll/xapiandb'))

print(f"Xapian version: {xapian.version_string()}")
print(f"Database path: {db_path}")

try:
    db = xapian.Database(db_path)
except xapian.DatabaseOpeningError as e:
    print(f"Error opening database: {e}")
    sys.exit(1)

# Database statistics
print(f"\n=== Database Info ===")
print(f"Documents: {db.get_doccount()}")
print(f"Last docid: {db.get_lastdocid()}")
print(f"Average length: {db.get_avlength():.2f}")
print(f"UUID: {decode(db.get_uuid())}")
print(f"Has positions: {db.has_positions()}")

# Metadata key count
metadata_count = sum(1 for _ in db.metadata_keys())
print(f"Metadata keys: {metadata_count}")

# Term prefixes (unique uppercase prefix sequences)
print(f"\n=== Term Prefixes ===")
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
for p in sorted(prefixes):
    # Show a sample term with this prefix
    sample = None
    for term in db.allterms(p):
        sample = decode(term.term)
        break
    print(f"  {p} (e.g. {sample})")

# Simple search
print(f"\n=== Search Test ===")
qp = xapian.QueryParser()
qp.set_database(db)
qp.set_stemmer(xapian.Stem("english"))
qp.set_stemming_strategy(xapian.QueryParser.STEM_SOME)

flags = (xapian.QueryParser.FLAG_BOOLEAN |
         xapian.QueryParser.FLAG_PHRASE |
         xapian.QueryParser.FLAG_LOVEHATE |
         xapian.QueryParser.FLAG_WILDCARD |
         xapian.QueryParser.FLAG_SPELLING_CORRECTION)

query = qp.parse_query("todo", flags)
print(f"Parsed query: {query}")

enquire = xapian.Enquire(db)
enquire.set_query(query)
mset = enquire.get_mset(0, 5)

print(f"Matches estimated: {mset.get_matches_estimated()}")

for m in mset:
    doc = m.document
    data = decode(doc.get_data())
    print(f"\n  Rank {m.rank + 1}: docid={m.docid} weight={m.weight:.4f} percent={m.percent}%")
    print(f"  Data preview: {data[:200]}")

# Document inspection
if mset.size() > 0:
    first = mset[0]
    doc = first.document
    print(f"\n=== Document {first.docid} Details ===")
    data = decode(doc.get_data())
    print(f"Data length: {len(data)}")
    print(f"Full data:\n{data[:500]}")

    print(f"\nTerms (first 10):")
    count = 0
    for term in doc.termlist():
        if count >= 10:
            break
        print(f"  {decode(term.term)}: wdf={term.wdf}")
        count += 1

    print(f"\nValues (slots 0-19):")
    for i in range(20):
        val = doc.get_value(i)
        if val:
            print(f"  slot {i}: {decode(val)}")

# Spelling suggestion
print(f"\n=== Spelling Test ===")
qp.parse_query("todoo", flags)
suggestion = decode(qp.get_corrected_query_string())
print(f"Input: 'todoo' -> Suggestion: '{suggestion}'")

print(f"\nAll tests passed.")

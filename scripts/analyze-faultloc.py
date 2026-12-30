"""Stage 3 statistics. Only rows with GtLine > 0 are valid evaluation samples."""
import csv, os, collections, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "results", "dataset")
SRC = os.environ.get("APR_REPRO_CSV") or os.path.join(DATA, "faultloc_repro.csv")
OUT_MD = os.environ.get("APR_STATS_MD") or os.path.join(DATA, "faultloc_stats.md")
OUT_BAD = os.environ.get("APR_MISMATCH_CSV") or os.path.join(DATA, "faultloc_mismatch.csv")

def truth(v):
    return str(v).strip().lower() in ("true", "1")
def num(v, default=0):
    try: return float(v)
    except (TypeError, ValueError): return default
def gt(r): return int(num(r.get("GtLine"), -1))
def lem(r): return int(num(r.get("LemmaCount")))
def parsed(v): return {int(x) for x in re.findall(r"\\d+", str(v or ""))}
def mean(xs): return round(sum(xs)/len(xs), 2) if xs else 0
def rate(a,b): return f"{a/b*100:.1f}%" if b else "0.0%"

with open(SRC, encoding="utf-8-sig", newline="") as f:
    all_rows = list(csv.DictReader(f))
rows = [r for r in all_rows if gt(r) > 0]
invalid = [r for r in all_rows if gt(r) <= 0]
hits = [r for r in rows if truth(r.get("Hit"))]
matches = [r for r in rows if truth(r.get("SetMatchAuthor"))]
diff = [r for r in rows if not truth(r.get("SetMatchAuthor"))]
outputs = [r for r in rows if truth(r.get("HasOutput"))]
bad = [r for r in rows if not truth(r.get("Hit")) or not truth(r.get("SetMatchAuthor"))]
author_hits = [r for r in rows if gt(r) in parsed(r.get("AuthorLoc"))]
same_hits = [r for r in matches if truth(r.get("Hit"))]
diff_hits = [r for r in diff if truth(r.get("Hit"))]
diff_author = [r for r in diff if gt(r) in parsed(r.get("AuthorLoc"))]

fields = ["Name","Type","GtLine","LocLines","SuspCount","LemmaCount","Hit","SetMatchAuthor","AuthorLoc","Secs"]
with open(OUT_BAD, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=fields); w.writeheader()
    w.writerows(sorted(bad, key=lambda r: -lem(r)))

lines = [
 f"# Fault localization statistics (hints_removed)\n",
 f"- CSV records: {len(all_rows)}; valid ground-truth samples: {len(rows)}; invalid rows excluded: {len(invalid)}",
 "| Metric | Result |","| --- | --- |",
 f"| Hit | {len(hits)}/{len(rows)} = {rate(len(hits),len(rows))} |",
 f"| Set identical to author | {len(matches)}/{len(rows)} = {rate(len(matches),len(rows))} |",
 f"| Author table hit rate | {len(author_hits)}/{len(rows)} = {rate(len(author_hits),len(rows))} |",
 f"| Same-set subset hit rate | {len(same_hits)}/{len(matches)} = {rate(len(same_hits),len(matches))} |",
 f"| Different-set subset hit rate (ours / author) | {len(diff_hits)}/{len(diff)} = {rate(len(diff_hits),len(diff))} / {len(diff_author)}/{len(diff)} = {rate(len(diff_author),len(diff))} |",
 f"| Valid samples with output | {len(outputs)}; without output | {len(rows)-len(outputs)}",
 f"| Valid mismatch rows | {len(bad)}",
]
with open(OUT_MD, "w", encoding="utf-8") as f: f.write("\n".join(lines)+"\n")
print(f"records={len(all_rows)} valid={len(rows)} invalid={len(invalid)} hit={len(hits)} match={len(matches)} mismatches={len(bad)}")

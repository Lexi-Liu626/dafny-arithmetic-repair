"""阶段 3 统计：数据集批量故障定位结果。

输入 results/dataset/faultloc_repro.csv，输出
  results/dataset/faultloc_stats.md   （与仓库内已提交版本逐字节一致）
  results/dataset/faultloc_mismatch.csv

口径：GtLine > 0 的行才是有效真值样例（原始 CSV 中 1 条 check 记录无效）。"""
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
def parsed(v): return {int(x) for x in re.findall(r"\d+", str(v or ""))}
def mean(xs): return round(sum(xs) / len(xs), 2) if xs else 0
def rate(a, b): return f"{a / b * 100:.1f}%" if b else "0.0%"
def m2(x): return "%.2f" % x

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

fields = ["Name", "Type", "GtLine", "LocLines", "SuspCount", "LemmaCount", "Hit", "SetMatchAuthor", "AuthorLoc", "Secs"]
with open(OUT_BAD, "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=fields); w.writeheader()
    w.writerows({k: r.get(k, "") for k in fields} for r in sorted(bad, key=lambda r: -lem(r)))

N = len(rows)
susp = [num(r.get("SuspCount")) for r in rows]
auth_n = [num(r.get("AuthorSuspCount")) for r in rows]
our_pct = [num(r.get("OurPercent")) for r in rows]
auth_pct = [num(r.get("AuthorPercent")) for r in rows]
single = sum(1 for r in rows if num(r.get("SuspCount")) == 1)
no_out = len(rows) - len(outputs)

lines = []
A = lines.append
A("# 阶段 3 统计：DafnyBench（hints_removed）批量故障定位复现")
A("")
A(f"- CSV 总记录数：**{len(all_rows)}**；有效真值样例：**{N}**；无效记录：**{len(invalid)}**（不纳入准确率指标）")
A("- 运行方式：Dafny 4.4.0 + Z3 4.12.1，APR_REPAIR_OFF=1，每样例独立工作目录、APR_FAULTLOC_DIR 独立，6 路并行")
A("- 真值：表中 Line 列；作者工具输出：Fault_Loc 列")
A("")
A("## 1. 总体指标")
A("")
A("| 指标 | 数值 |")
A("| --- | --- |")
A(f"| 真值行落在可疑集内（Hit） | {len(hits)}/{N} = **{rate(len(hits), N)}** |")
A(f"| 可疑集与作者 Fault_Loc 完全一致 | {len(matches)}/{N} = **{rate(len(matches), N)}** |")
A(f"| 平均可疑行数（本次 / 作者） | {m2(mean(susp))} / {m2(mean(auth_n))} |")
A(f"| 平均定位占比（本次 / 作者） | {m2(mean(our_pct))}% / {m2(mean(auth_pct))}% |")
A(f"| 可疑集恰为 1 行 | {single} 个 |")
A(f"| 有效样例中无输出 | {no_out} 个 |")
A(f"| 有输出样例命中率 | {len(hits)}/{len(outputs)} = **{rate(len(hits), len(outputs))}** |")
A("")
A("## 1b. 与作者数据表及一致子集对照")
A("")
A("| 口径 | 数值 |")
A("| --- | --- |")
A(f"| 作者 Fault_Loc 列自身命中真值 | {len(author_hits)}/{N} = **{rate(len(author_hits), N)}** |")
A(f"| 本次复现命中率（有效真值） | {len(hits)}/{N} = **{rate(len(hits), N)}** |")
A(f"| 集合与作者完全一致的有效样例 | {len(matches)}/{N} = **{rate(len(matches), N)}** |")
A(f"| 一致子集中的本次命中率 | {len(same_hits)}/{len(matches)} = **{rate(len(same_hits), len(matches))}** |")
A(f"| 集合不一致子集中的本次命中率 | {len(diff_hits)}/{len(diff)} = **{rate(len(diff_hits), len(diff))}** |")
A(f"| 集合不一致子集中的作者命中率 | {len(diff_author)}/{len(diff)} = **{rate(len(diff_author), len(diff))}** |")
A(f"| 无效记录数 | {len(invalid)} |")
A("")
A("## 2. 按返回路径数分桶")
A("")
A("| lemma 数 | 样例数 | Hit 数 | Hit 率 | 与作者一致率 | 平均可疑行数 | 平均占比 |")
A("| --- | --- | --- | --- | --- | --- | --- |")
buckets = [("1 条路径", 1, 1), ("2–5 条", 2, 5), ("6–10 条", 6, 10), ("≥11 条", 11, 10 ** 9)]
heavy = []
for label, lo, hi in buckets:
    sub = [r for r in rows if lo <= lem(r) <= hi]
    if not sub:
        continue
    if lo == 11:
        heavy = sub
    sh = sum(1 for r in sub if truth(r.get("Hit")))
    sm = sum(1 for r in sub if truth(r.get("SetMatchAuthor")))
    A(f"| {label} | {len(sub)} | {sh} | {rate(sh, len(sub))} | {rate(sm, len(sub))} | "
      f"{m2(mean([num(r.get('SuspCount')) for r in sub]))} | {m2(mean([num(r.get('OurPercent')) for r in sub]))}% |")
A("")
heavy_bad = [r for r in heavy if not truth(r.get("SetMatchAuthor"))]
A(f"路径数 ≥ 11 的 {len(heavy)} 个有效样例中，与作者不一致 {len(heavy_bad)} 个（{rate(len(heavy_bad), len(heavy))}）。")
A("")
A("## 3. 按表达式类型")
A("")
A("| Type | 样例数 | Hit 率 |")
A("| --- | --- | --- |")
bytype = collections.defaultdict(list)
for r in rows:
    bytype[r.get("Type") or "(空)"].append(r)
for k, v in sorted(bytype.items(), key=lambda kv: -len(kv[1])):
    A(f"| {k} | {len(v)} | {rate(sum(1 for r in v if truth(r.get('Hit'))), len(v))} |")
A("")
A(f"## 4. 未命中或与作者不一致的有效样例（{len(bad)} 个，见 faultloc_mismatch.csv）")
A("")
A(f"注：无效 check 记录保留在原始 CSV，但不进入命中率、集合一致率、分桶和错例清单。")

with open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(lines) + "\n")

print(f"records={len(all_rows)} valid={len(rows)} invalid={len(invalid)} "
      f"hit={len(hits)} match={len(matches)} mismatches={len(bad)}")

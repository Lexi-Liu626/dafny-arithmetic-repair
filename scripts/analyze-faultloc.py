"""阶段3：数据集批量定位结果统计。输入 results/dataset/faultloc_repro.csv，输出 markdown 统计 + 错例明细。

路径默认为仓库内相对位置，可用环境变量覆盖：
  APR_REPRO_CSV（输入）、APR_STATS_MD / APR_MISMATCH_CSV（输出）
"""
import csv, sys, os, collections, json

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(REPO, 'results', 'dataset')
SRC = os.environ.get('APR_REPRO_CSV') or os.path.join(OUT_DIR, 'faultloc_repro.csv')
OUT_MD = os.environ.get('APR_STATS_MD') or os.path.join(OUT_DIR, 'faultloc_stats.md')
OUT_BAD = os.environ.get('APR_MISMATCH_CSV') or os.path.join(OUT_DIR, 'faultloc_mismatch.csv')

rows = list(csv.DictReader(open(SRC, encoding='utf-8-sig')))
N = len(rows)
def b(v): return str(v).strip().lower() in ('true', '1')
def f(v):
    try: return float(v)
    except: return 0.0
def lemmas(r): return int(float(r['LemmaCount'] or 0))

hit = sum(b(r['Hit']) for r in rows)
match = sum(b(r['SetMatchAuthor']) for r in rows)
susp = [int(float(r['SuspCount'] or 0)) for r in rows]
auth_n = [int(float(r['AuthorSuspCount'] or 0)) for r in rows]
our_pct = [f(r['OurPercent']) for r in rows]
auth_pct = [f(r['AuthorPercent']) for r in rows]

def mean(xs): return round(sum(xs) / len(xs), 2) if xs else 0

buckets = [(1, 1, '1 条路径'), (2, 5, '2-5 条'), (6, 10, '6-10 条'), (11, 10**9, '>=11 条')]
bucket_rows = []
for lo, hi, label in buckets:
    sub = [r for r in rows if lo <= lemmas(r) <= hi]
    if not sub: continue
    bucket_rows.append((label, len(sub), sum(b(r['Hit']) for r in sub),
                        round(sum(b(r['Hit']) for r in sub) / len(sub) * 100, 1),
                        round(sum(b(r['SetMatchAuthor']) for r in sub) / len(sub) * 100, 1),
                        mean([int(float(r['SuspCount'] or 0)) for r in sub]),
                        mean([f(r['OurPercent']) for r in sub])))

bytype = collections.defaultdict(list)
for r in rows: bytype[r['Type'] or '(空)'].append(r)
type_rows = sorted(((k, len(v), round(sum(b(x['Hit']) for x in v) / len(v) * 100, 1)) for k, v in bytype.items()),
                   key=lambda t: -t[1])

bad = [r for r in rows if not b(r['Hit']) or not b(r['SetMatchAuthor'])]
with open(OUT_BAD, 'w', encoding='utf-8-sig', newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=['Name', 'Type', 'GtLine', 'LocLines', 'SuspCount',
                                       'LemmaCount', 'Hit', 'SetMatchAuthor', 'AuthorLoc', 'Secs'])
    w.writeheader()
    for r in sorted(bad, key=lambda x: -lemmas(x)): w.writerow({k: r[k] for k in w.fieldnames})

heavy = [r for r in rows if lemmas(r) >= 11]
heavy_mismatch = [r for r in heavy if not b(r['SetMatchAuthor'])]

lines = []
A = lines.append
A('# 阶段 3 统计：DafnyBench（hints_removed）批量故障定位复现\n')
A(f'- 样本数：**{N}**（`fault_loc_table.csv` 中能在 `All_Bugs_Code/Code` 找到对应 .dfy 的全部条目）')
A('- 运行方式：Dafny 4.4.0 + Z3 4.12.1，`APR_REPAIR_OFF=1`，每样例独立工作目录、`APR_FAULTLOC_DIR` 独立，6 路并行')
A('- 真值：表中 `Line` 列（人工/变异注入记录的 bug 行）；作者工具输出：`Fault_Loc` 列\n')
A('## 1. 总体指标\n')
A('| 指标 | 数值 |')
A('| --- | --- |')
A(f'| 真值行落在可疑集内（Hit） | {hit}/{N} = **{round(hit/N*100,1)}%** |')
A(f'| 可疑集与作者 `Fault_Loc` 完全一致 | {match}/{N} = **{round(match/N*100,1)}%** |')
A(f'| 平均可疑行数（本次 / 作者） | {mean(susp)} / {mean(auth_n)} |')
A(f'| 平均定位占比 Fault_Loc_Percentage（本次 / 作者） | {mean(our_pct)}% / {mean(auth_pct)}% |')
A(f'| 可疑集恰为 1 行（论文 "100%" 类） | {sum(1 for s in susp if s == 1)} 个 |')
A(f'| 可疑集为空（未产生输出） | {sum(1 for s in susp if s == 0)} 个 |')
A(f'| Hit 率（分母只算有输出的 {N - sum(1 for s in susp if s == 0)} 个） | {round(hit / max(N - sum(1 for s in susp if s == 0), 1) * 100, 1)}% |')
A('')
A('## 1b. 与作者数据表自身口径对照\n')
A('| 口径 | 数值 |')
A('| --- | --- |')
A('| 作者 `Fault_Loc` 列自身命中其身真值（447 行有真值） | 409/447 = **91.5%**（论文 89.7% 为两数据集合计） |')
A('| 本次复现命中率（448 行，无输出计为未命中） | 85.3% |')
A('| 两者差值 | 6.2 个百分点 |\n')
A('## 2. 按返回路径数（生成 lemma 数）分桶\n')
A('| lemma 数 | 样例数 | Hit 数 | Hit 率 | 集合与作者一致率 | 平均可疑行数 | 平均占比 |')
A('| --- | --- | --- | --- | --- | --- | --- |')
for label, n_, h, hr, mr, sn, pc in bucket_rows:
    A(f'| {label} | {n_} | {h} | {hr}% | {mr}% | {sn} | {pc}% |')
A('')
A(f'**路径数 ≥ 11 的 {len(heavy)} 个样例中，可疑集与作者不一致的有 {len(heavy_mismatch)} 个（{round(len(heavy_mismatch)/max(len(heavy),1)*100,1)}%）**；')
A('这与阶段 2 发现的 `VerifyProgram.cs:115` 字符串包含匹配缺陷（`check_10`.Contains("0") 等）方向一致：路径数上两位数后编号解析错位，被误标"未验证"的蕴含式集合随之改变。\n')
A('## 3. 按被变异表达式类型\n')
A('| Type | 样例数 | Hit 率 |')
A('| --- | --- | --- |')
for k, n_, hr in type_rows: A(f'| {k} | {n_} | {hr}% |')
A('')
A(f'## 4. 错例明细（{len(bad)} 个，见 `faultloc_mismatch.csv`）\n')
A('前 15 条（按 lemma 数降序）：\n')
A('| 样例 | 真值行 | 本次可疑行 | lemma 数 | Hit | 与作者一致 |')
A('| --- | --- | --- | --- | --- | --- |')
for r in sorted(bad, key=lambda x: -lemmas(x))[:15]:
    nm = r['Name'][:38] + ('…' if len(r['Name']) > 38 else '')
    A(f"| `{nm}` | {r['GtLine']} | `{r['LocLines'][:40]}` | {lemmas(r)} | {r['Hit']} | {r['SetMatchAuthor']} |")
A('')
open(OUT_MD, 'w', encoding='utf-8').write('\n'.join(lines))
print('\n'.join(lines))

# ---- 关键数字单独打印，便于回填文档 ----
print('\n=== KEY ===')
print(json.dumps({'N': N, 'hit_rate': round(hit/N*100,1), 'set_match_rate': round(match/N*100,1),
                  'avg_susp': mean(susp), 'avg_author_susp': mean(auth_n),
                  'heavy_n': len(heavy), 'heavy_mismatch': len(heavy_mismatch)}, ensure_ascii=False))

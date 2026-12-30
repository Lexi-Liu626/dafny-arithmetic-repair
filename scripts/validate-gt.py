"""用 diff 独立校验 CSV 的 Line 列是否就是被变异的那一行。

上游仓库位置：环境变量 APR_WORKDIR 优先，否则由 scripts/lib/apr_paths.py 自动探测。
"""
import csv, os, sys, difflib
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lib'))
import apr_paths

BASE = apr_paths.dataset_dir()
CODE = os.path.join(BASE, 'All_Bugs_Code', 'Code')
ORIG = os.path.join(BASE, 'Original_Code')
rows = list(csv.DictReader(open(os.path.join(BASE, 'Tables', 'fault_loc_table.csv'), encoding='utf-8-sig')))

stat = {'total': 0, 'no_orig': 0, 'one_line': 0, 'multi_line': 0, 'same': 0, 'no_diff': 0}
detail = []
for r in rows:
    name = r['Name']
    f_code = os.path.join(CODE, name + '.dfy')
    base = name.rsplit('_', 1)[0]          # 去掉末尾 _<编号> 得到原始文件名
    f_orig = os.path.join(ORIG, base + '.dfy')
    if not (os.path.exists(f_code) and os.path.exists(f_orig)):
        stat['no_orig'] += 1
        continue
    stat['total'] += 1
    a = open(f_orig, encoding='utf-8', errors='replace').read().splitlines()
    b = open(f_code, encoding='utf-8', errors='replace').read().splitlines()
    if a == b:
        stat['no_diff'] += 1
        continue
    sm = difflib.SequenceMatcher(None, a, b)
    changed = [op for op in sm.get_opcodes() if op[0] != 'equal']
    if len(changed) == 1:
        stat['one_line'] += 1
        tag, i1, i2, j1, j2 = changed[0]
        new_lines = list(range(j1 + 1, j2 + 1))   # 变异后（buggy 文件）的行号，1-based
        gt = int(float(r['Line']))
        if gt in new_lines:
            stat['same'] += 1
        else:
            detail.append((name, gt, new_lines))
    else:
        stat['multi_line'] += 1

print(stat)
print('单行变异且 CSV Line 与 diff 一致: %d / %d = %.1f%%' % (stat['same'], stat['one_line'], stat['same'] / max(stat['one_line'], 1) * 100))
print('不一致样例（前 10）:')
for d in detail[:10]:
    print('  ', d[0][:60], 'CSV=', d[1], 'diff=', d[2])

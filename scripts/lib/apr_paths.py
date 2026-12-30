"""上游仓库 / 数据集路径解析。

优先级：环境变量 APR_WORKDIR > 相对本文件位置自动探测（upstream/、同级、上两级、仓库根）。
两种布局都支持：克隆到 upstream\\ 子目录，或与本仓库放在同一父目录。
"""
import os

UPSTREAM = 'APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs-main'


def repo_root():
    """本仓库根目录（scripts/lib/ 的上两级）。"""
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def work_dir():
    """上游仓库根目录（含 dafny/Binaries/net6.0/Dafny.exe）。"""
    root = repo_root()
    cands = []
    if os.environ.get('APR_WORKDIR'):
        cands.append(os.environ['APR_WORKDIR'])
    for rel in ('', 'upstream', os.pardir, os.path.join(os.pardir, os.pardir)):
        cands.append(os.path.join(root, rel, UPSTREAM))
    cands.append(root)
    for c in cands:
        if os.path.isfile(os.path.join(c, 'dafny', 'Binaries', 'net6.0', 'Dafny.exe')):
            return os.path.abspath(c)
    raise SystemExit(
        '找不到上游仓库 %s。\n'
        '请设置环境变量 APR_WORKDIR 指向其根目录，或把它克隆到本仓库的 upstream\\ 子目录，'
        '或与本仓库放在同一父目录。\n已尝试：\n  %s' % (UPSTREAM, '\n  '.join(cands))
    )


def dataset_dir():
    """EvaluationDataset/hints_removed 目录。"""
    return os.path.join(work_dir(), 'dataset', 'EvaluationDataset', 'hints_removed')


def results_dir():
    """本仓库 results 目录（放实验产出的位置）。"""
    return os.path.join(repo_root(), 'results')

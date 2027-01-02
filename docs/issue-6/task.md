# Tasks: Issue #6

1. 夹具与执行层：临时目录夹具（CSV/源文件/faultloc txt）+ Scripted Provider/Verifier + 执行层。
2. A-1 集成：BatchRunner 产出 ledger 与逐样例 repair_record.jsonl，断言字段契约与场景状态。
3. A-2 集成：summary 模块 + 脚本子进程生成 CSV/Markdown，断言公式、分母、异常计数。
4. 确定性：两套等价输入连续运行时，A-2 汇总输出 `repair_summary.csv` 与 `repair_summary.md` 逐字节一致。
5. 离线与脱敏守卫：真实 provider/verifier/subprocess/.env 调用均被禁止；报告与记录无 API Key/Prompt/原始响应。
6. 清理：临时目录回收，不污染仓库。

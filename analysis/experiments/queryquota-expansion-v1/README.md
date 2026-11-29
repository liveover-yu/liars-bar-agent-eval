# 两批词表修订实验 · 复算与采集记录

40 个正式故事由 AI 协作编写，先完成了另计的 5 个试编故事，未做独立人工标注。每笔订单的两种办理路径各采样五次，同一份记录供两条规则成对计分。数据标签和查询分配都不会发送给模型。查阅次数固定为每批 6 次。[实验结果](report.md) · [逐单账本](ledger.md) · [机器可读报告](report.json)

| 阶段 | 证据 |
|---|---|
| 开跑前冻结方案、输入顺序、模型与报告口径 | [冻结提交 1520805](https://github.com/liveover-yu/liars-bar-agent-eval/commit/15208058f8690bb0e6abe78eebffd3b9d7787aef) · [执行预注册](../../../docs/queryquota-two-batch-registration.md) · [题库审读与工时](../../../docs/queryquota-expansion-authoring.md) |
| 封存原始响应，只提交文件指纹和完整性记录 | [工程提交 1f63e4a](https://github.com/liveover-yu/liars-bar-agent-eval/commit/1f63e4a786a7191c52d70d5118d2d5f2a362e7ed) · [采集清单](manifest.json) · [工程凭据](engineering.json) |
| 揭分前按 400 次预算结束扩样 | [决定提交 94d8975](https://github.com/liveover-yu/liars-bar-agent-eval/commit/94d8975) · [决定原文](decision.json) |
| 揭分并重新判定所有响应 | [A 批原文](batch-a/records.jsonl) · [B 批原文](batch-b/records.jsonl) · [题库和顺序](../../../queryquota/data/expansion) |

在仓库根目录离线复算，不会调用模型。

```powershell
python -m queryquota.expansion check
python -m queryquota.expansion report analysis/experiments/queryquota-expansion-v1
```

第一条重做输入、语义覆盖、两批各 380 对状态隔离及试编验收。第二条核对冻结指纹、400 个执行格、提示词、实际回答对应的动作与评分，重建同目录的报告和账本。GitHub 上逐单账本中的行号直接定位到原始输入、输出与最终状态。

`collect` 将响应写入独立的本地封存目录，`decide` 从已提交的工程清单形成扩样决定，`reveal` 要求该决定已提交才打开封存包。压缩与文件指纹用于流程隔离和完整性复核，单人掌握本机文件仍可以主动查看。此次作者侧报告的是 AI 工作经过时间，缺少可估计的人工编题工时。[完整方法与局限](../../../docs/queryquota-study.md)

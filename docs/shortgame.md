# 多步短局评测与回放

`shortgame-v1` 每个任务运行一局。一个席位由模型控制，另外三个席位共用固定的规则策略。模型根据局面选择出牌或质疑。环境验证动作，依次推进其他席位，然后生成下一次观察。模型出局、获胜或达到步骤上限时结算，报告中分别记为 `eliminated`、`winner`、`step_limit`。达到步数上限只表示完成观察窗口。

## Worker 的 LangGraph 执行图

Worker 领取短局后进入同一个已编译的 `StateGraph`。每个领取者持有独立的牌局和租约，Java 提交回执决定牌局能否进入下一步。流程的实现见 [shortgame_graph.py](../eval_worker/shortgame_graph.py)。

```mermaid
flowchart LR
    restore[重放已提交动作] --> reserve[预留本次调用]
    reserve -->|已预留| decide[请求模型决策]
    reserve -->|该局已结算| done[结束]
    decide -->|收到回答| validate[规则引擎校验动作]
    decide -->|供应商错误| commit[向 Java 提交本次结果]
    validate --> commit
    commit -->|确认该步成功，继续对局| reserve
    commit -->|允许重试| backoff[等待并检查租约]
    backoff --> reserve
    commit -->|确认终态| done
```

每条重试路径都会回到预算预留节点，格式错误和非法动作保持原来的步号。提交 HTTP 响应丢失时，客户端只重发同一尝试的提交请求。如果最终仍不能确认回执，Worker 停止执行，接管者从 Java 已记录的轨迹恢复。图自身只保留本次执行的临时状态，预算、有效租约和持久检查点统一由控制面维护。每个已确认动作的 `step_finished` 日志包含 `nextNode`，可直接区分继续、等待重试和结束。

使用 `python -m pip install -r requirements.txt` 安装 Worker 依赖。以下命令以仓库里已保存的 DeepSeek 回答驱动实际 Worker 入口，可离线验证两局的提示词、模型动作、状态摘要和调用次数，也覆盖 32 步重试与过期租约。

```powershell
python -m unittest discover -s tests -p test_worker.py -v
```

## 五步配对实验

实验先用 2 个种子做先导，8 对的双方都完成了五步，用满 80 次调用且没有动作错误。达到预设门槛后增加 6 个种子，先导计入总样本。共 32 对、64 局。每对共享发牌种子、模型席位、对手策略和模型参数，只有一方的提示词包含最近 24 条公开事件。四个 LangGraph Worker 通过本机 H2 控制面执行任务。请求模型名为 `deepseek-chat`，305 个响应均返回 `deepseek-flash` 标签。[运行方案](../analysis/experiments/shortgame-history-paired-20261121/protocol.json) · [先导门槛结果](../analysis/experiments/shortgame-history-paired-20261121/pilot-gate.json)

32 对中，27 对在首次动作分歧前的共同局面上作出了不同选择，18 对分歧在是否质疑，9 对分歧在出哪些牌。例如，种子 1201 的 P3 在两边前两步动作相同。第 3 步 P2 声称打出两张 K，P3 都持有 Q、Q、A、A。仅当前局面组放过，加入历史组质疑。两组最终都存活至第五步。[种子 1201 的提示词与回答](../analysis/experiments/shortgame-history-paired-20261121/seed-1201.json)

305 次真实调用得到 303 个合法动作。历史组两次试图打出手中没有的 Q，规则引擎均拒绝推进该步。仅当前局面组与历史组每局平均分别消耗 1,320 和 2,333 个 token，分别有 24 局与 27 局存活至第五步。每个配置只采样一次，四席共享发牌种子。五步窗口内没有整局胜出记录，现有数据可以比较决策和开销，无法据此判断胜率提升。[完整配对报告](../analysis/experiments/shortgame-history-paired-20261121/paired-report.md)

在仓库根目录用以下命令重新计算 32 对结果。脚本仅使用 Python 标准库，逐步重放原始轨迹，并生成报告、逐对明细和轨迹文件的 SHA-256。校验时先将换行统一为 LF，与 Git 仓库中的文件一致。

```powershell
python scripts/analyze_shortgame_pairs.py analysis/experiments/shortgame-history-paired-20261121
```

## 初次三步验证

两种策略使用同一份规则、发牌种子和席位。`state` 收到自己的手牌和当前公开局面，`history` 额外获得最近 24 条公开事件。未翻开的牌保持隐藏。真实对照固定种子 42、模型席位 P2、温度 0，每局最多三步，每步最多一次调用。请求名为 `deepseek-chat`，供应商返回的模型标签为 `deepseek-flash`。

| 模式 | 输入 | 完成局数 / 计划局数 | 已提交动作 | 实际模型调用 | 格式或非法动作错误 | 终止原因 |
|---|---|---:|---:|---:|---:|---|
| DeepSeek | 当前局面 | 1/1 | 3 | 3 | 0 | 玩家出局 |
| DeepSeek | 当前局面及历史 | 1/1 | 1 | 1 | 0 | 玩家出局 |
| mock，轮换四个席位 | 当前局面 | 4/4 | 12 | 0 | 0 | 3 局达到步数上限，1 局出局 |
| mock，轮换四个席位 | 当前局面及历史 | 4/4 | 12 | 0 | 0 | 3 局达到步数上限，1 局出局 |

真实对照共 4 次调用，回传 1,154 个 token。初始目标牌为 A，P1 宣称打出两张，P2 手中为 K、K、K、A、Q。当前局面组先放过这手，再打出一张 A，随后进入新一轮，质疑 P1 的两张 K 时出局。历史组在第一步就质疑，两张牌翻开均为 A，P2 当场出局。两组在首次决策处分叉，后续局面随之改变。第一步历史里只有开局与 P1 出牌两件已知事实，每种输入也只采样了一次，因此这组记录仅展示行为和执行链路。mock 策略只读取当前局面，两组的相同结果用于检查执行可重复性。

完整输入、原始输出、动作、公开事件和状态摘要随仓库提供。[真实轨迹](../analysis/experiments/shortgame-v1-20261121/llm.json) · [四席位离线对照](../analysis/experiments/shortgame-v1-20261121/mock.json)

## 离线回放与新任务

在仓库根目录运行以下命令，即可使用 Python 标准库验证保存的轨迹。回放会重新构建观察，用规则引擎执行已记录的动作，并逐步核对公开事件、终止原因与状态摘要。回放过程不访问供应商或数据库。

```powershell
python scripts/shortgame_experiment.py replay analysis/experiments/shortgame-v1-20261121/llm.json
python scripts/shortgame_experiment.py replay analysis/experiments/shortgame-v1-20261121/mock.json
```

发起新对照时，先按仓库快速启动说明运行 Java 服务与 Python Worker。下例提交 8 局免费 mock。删除 `--execute` 可以只打印计划。对同一数据库使用同一实验名和配置重提，可重新导出原任务。真实调用需要显式传入 `--mode llm --execute` 并在 Worker 配置供应商凭证。

```powershell
python scripts/shortgame_experiment.py run --experiment local-shortgame --mode mock --seeds 42 --seats P1 P2 P3 P4 --steps 3 --out .local/shortgame.json --execute
```

单独创建一局时，向 `POST /api/runs` 提交下列 JSON 并传入 `Idempotency-Key` 和 `X-API-Key`。任务结束后，`GET /api/runs/{runId}/steps` 返回按序提交的合法动作，`GET /api/runs/{runId}/report` 汇总预留次数、未知尝试、错误和 token。每步错误都会计入预算。失败的尝试不会推进牌局。

```json
{"suiteVersion":"shortgame-v1","mode":"mock","strategy":"history","seed":42,"seat":"P2","stepLimit":3,"maxAttempts":2,"maxCalls":4}
```

## Worker 中途退出时

Java 在调用前登记尝试，成功写回时在同一事务中保存动作和检查点。同一结果可以安全重发，同一步只能提交一个动作。新 Worker 接管后，从种子和已提交动作重建游戏；重放发现观察或状态不一致时停止执行。模型已响应而结果尚未提交的尝试保留为未知，其预留持续计入预算。

跨进程测试先跑一局连续执行的 mock 作为参照，再在另一局第 2 次决策已经完成、尚未提交时强制终止 Worker。替代进程接管后，三步的动作、事件和状态摘要与参照逐一相同。系统记录 4 次预留、1 次未知结果，迟到的旧写入返回 HTTP 409。2026-11-21 在本机 H2 和独立 PostgreSQL 16.14 实例上分别通过了这组测试。上面的 DeepSeek 配对实验使用本机 H2。

```powershell
mvn -f control-plane/pom.xml package
python scripts/smoke_platform.py
```

脚本自行启动回环地址上的 Java 进程，默认使用临时 H2 数据库，也可通过 `--database-url` 指向专用 PostgreSQL 测试库。[跨进程验收代码](../scripts/smoke_shortgame.py)

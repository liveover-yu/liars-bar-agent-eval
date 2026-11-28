# QueryQuota · 客服助手查阅配额评测

**20 位顾客来办退货，客服助手有 6 次翻聊天记录的机会。怎样判断该给哪 6 单？** QueryQuota 让模型对同一批订单分别“直接办”和“查完再办”，核对它是否有依据地退对了商品。第一次实验只回答固定 6 次配额下的分配问题。实际产品中要不要增加一次查询、能否省钱，还需要真实业务数据和允许少查的实验。

[第一场报告](analysis/experiments/queryquota-v1/report.md) · [逐次模型记录](analysis/experiments/queryquota-v1/records.jsonl) · [冻结协议](docs/queryquota-protocol.md) · [上下文对照案例](contracts/context-eval) · [牌局平台说明](CARD-PLATFORM.md)

## 一个订单怎样走完整个实验

顾客说“我想退上次说的那件”。订单摘要里有两件可退商品，直接退款可能退错。查到先前聊天里明确说过商品名，助手就可以提交退货。另一位顾客在当前消息里已经说清商品，查询的价值可能是零。也有顾客早已改口，旧记录可能误导模型。

1. 每笔订单到达时，一条零模型调用的规则读取当前顾客的话，决定是否使用一次查询。执行模型只看到这一单和获准查阅的资料。
2. 离线实验为同一单保存两条办理路径。每次评分都检查真实写入模拟订单的状态、目标商品和当时可见的依据。碰巧猜对，依然会被记为无依据提交。
3. 在每张已记录结果表上，列出全部 38,760 种“随机挑 6 单”的分配，和规则放在同一本账上。点开任一订单，可以核对原话、两次回答和它对整批差值的贡献。

## 第一场实测

先冻结协议和题库，再调用 DeepSeek。20 个封存故事 × 两条办理路径 × 五次采样，共 200 次真实调用，全部返回可评分动作，用量共 36,025 token。[冻结提交](https://github.com/liveover-yu/liars-bar-agent-eval/commit/a3eeb968a828088928f2eb2606b8067131f04a7a) · [采集清单](analysis/experiments/queryquota-v1/manifest.json)

| 同一批 20 单，均查 6 次 | 规则挑单 | 随机挑单的期望 |
|---|---:|---:|
| 正确办结 | 10 单（50%） | 9.4 单（47%） |
| 严重误操作 | 0 单 | 0 单 |
| 可办却未办 | 5 / 15 单 | 5.6 / 15 单 |
| 模型作答的 token 用量 | 3,516 / 批 | 3,513.1 / 批 |

五次采样的差值均为 **+0.6 单/批**。有 31.8% 的随机分配能与规则打平。规则选的 6 单里，3 单因查阅而办对，另 3 单看完也没多办对。它还漏了 5 单有用的查询：2 单到达时尚有额度，3 单到达时已用完。这解释了收益为什么只有 0.6 单，也给出了两种值得分开检查的情况。[完整报告和逐单分解](analysis/experiments/queryquota-v1/report.md)

![五次采样的随机分布、逐单贡献和配额敏感性](analysis/experiments/queryquota-v1/quota-summary.svg)

## 在本机查看或复算

在仓库根目录执行。看报告、复核归档和运行模拟均可离线完成，只需 Python 3.11+。

```powershell
python -m queryquota check
python -m queryquota verify analysis/experiments/queryquota-v1
python -m queryquota report analysis/experiments/queryquota-v1
python -m queryquota run --mode mock --out .local/queryquota-demo
```

`verify` 会从原始响应重新解析动作、判分，并核对源文件、题库、输入和原始记录指纹。`report` 重建 JSON、Markdown 和 SVG。每次采集使用一个新目录，以保留旧记录。

安装 Node.js 22 后，启动浏览器工作台可翻阅发布的实测归档。首页可以切换采样、查看每单的输入和判分。旧上下文实验与牌局保留独立入口。

```powershell
cd frontend
npm ci
npm run dev
```

打开 [QueryQuota 工作台](http://127.0.0.1:5173/#/)。需要运行旧版在线任务时，可在仓库根目录执行 `docker compose up --build -d`，然后打开 [完整工作台](http://127.0.0.1:8080/#/)。

**重新采集真实模型**需要安装 `requirements.txt`，并通过环境变量提供 `LIARS_API_KEY` 和 `LIARS_API_BASE_URL`。下列命令会发送 200 次请求，费用由所用账号承担；`--max-calls` 是本次采集的调用保护，实验中的 6 次指每批的查阅机会。

```powershell
python -m pip install -r requirements.txt
python -m queryquota run --mode llm --model deepseek-flash --max-calls 200 --out .local/queryquota-new
```

## 怎么接另一项业务

| 要换的部分 | 当前入口 | 可以保留的部分 |
|---|---|---|
| 改客服案例、聊天资料或证据 | [故事文件](queryquota/data) 与 [评分器](queryquota/environment.py) | 若订单字段、动作语义相同，可沿用两条办理路径、预算规则和报告；新题库应单独版本化 |
| 更换挑单策略 | [在线分配](queryquota/allocation.py) | 可以用同一批隔离的双路径记录对照，核对策略在当时能看到的信息 |
| 接入另一种状态操作，例如重复退款核验 | 定义该业务的公开观察、可选查询、动作、终态与证据判分 | 二选一查询且跨单互不干扰时，可沿用[分配和统计](queryquota/report.py)。字段或动作发生变化时需修改 Python 业务模块并重新验收 |
| 只做有标准答案的单步问答 | [配置示例](contracts/context-eval) 与 [通用运行器](context_eval) | 在“上下文实验”工作台导入案例、选择资料版本，即可看正确率和实际 token |

第一场工作台展示冻结归档。编辑或导入新资料的入口在独立的“上下文实验”页。牌局附录演示单步评分和多步回放，其数据不能证明客服查阅的业务收益。[上下文实验报告](analysis/experiments/context-v1-support-bundles/report.md) · [牌局短局报告](analysis/experiments/shortgame-history-paired-20261121/paired-report.md)

## 团队可以据此做什么决定

当聊天记录查询有配额时，团队可以先在历史样本上对照两件事：现行规则把机会给了谁，以及拿到记录的模型是否真的办对。若规则漏了能办的单，改进对象是挑单条件；若模型读到明确记录仍退错，改进对象是办理提示、动作校验或转人工流程。逐单账本能定位这两类问题。

首版只测一个模型、一批合成的 20 个留出故事，标签未经独立双人复核。五次执行衡量同一批上的模型波动，无法估计订单分布变化或线上投资回报。后续的“查资料还是问顾客”“允许少查时是否省钱”分别需要新的实验和业务门槛。

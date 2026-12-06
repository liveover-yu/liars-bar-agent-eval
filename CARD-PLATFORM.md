# Liars Bar Agent Eval

**一个可回放的 LLM 决策评测平台。在同一手牌上比较模型的两次选择，逐步查看它当时看到的局面、给出的动作和消耗的 token。**

**归档示例**　种子 1201、P3、第 3 步，模型只看当前局面时选择放过，加入公开历史后选择质疑。两组的原始输入和动作可在同一份归档内核对。[种子 1201 原始记录](analysis/experiments/shortgame-history-paired-20261121/seed-1201.json)

Java 21 · Spring Boot · PostgreSQL · Python 3.11 · LangGraph · Vue 3 · TypeScript · Docker Compose

[项目概况](#项目概况) · [技术栈](#技术栈) · [核心设计](#核心设计) · [快速启动](#快速启动) · [回放助手](#回放助手) · [接入 DeepSeek](#接入-deepseek) · [实验与验证](#实验与验证) · [文档导航](#文档导航)

## 项目概况

Liars Bar Agent Eval 以骗子酒馆的隐藏信息决策为评测场景，将“准备场景、调用模型、校验动作、统计结果”组织成可持久化、可恢复的后台任务。

平台内置两个任务套件。默认的 `probe-v2` 在固定场景下比较单步决策。`shortgame-v1` 让一个模型与三个固定策略对手连续行动，Python Worker 通过 LangGraph 编排每一步的预算预留、模型决策、规则校验与提交。Java 持久化动作轨迹并负责故障接管。[短局执行图、回放与故障验收](docs/shortgame.md)

在 8 个发牌种子上轮换四个座位，用同一模型比较“仅当前局面”和“额外提供公开历史”。64 局实际调用 DeepSeek 305 次，32 对中有 27 对在相同局面首次选出了不同的合法动作。历史组每局平均 token 用量高 77%，并出现 2 次被规则引擎拦截的非法出牌。[配对报告与原始轨迹](analysis/experiments/shortgame-history-paired-20261121/paired-report.md)

批量模型评测会遇到重复提交、请求超时、进程退出、费用失控和结果难以复现等问题。本项目将任务管理与模型执行分离：**Spring Boot 负责状态和一致性，Python Worker 负责模型调用与判分**，通过 REST 协议完成领取、续租、预算预留和结果回传。

一次任务的完整流程是：

> 提交评测配置 → 生成确定性样本 → Worker 领取任务 → 预留调用预算 → 请求模型 → 校验动作 → 保存检查点 → 查询报告

历史实验可按种子、座位和步数查阅 JSON 轨迹。新实验通过控制面的 HTTP 接口提交配置和预算，再按任务 ID 查询进度和结果。[历史归档](analysis/experiments/shortgame-history-paired-20261121) · [任务接口](control-plane/openapi.yaml)

## 技术栈

| 层次 | 主要技术 | 在项目中的职责 |
|---|---|---|
| 浏览器陪练桌 | Vue 3.5、TypeScript 5.9、Vite 7 | 真人与三个对手同桌，按动作回看和重练，也可从历史牌谱中选取质疑练习。[陪练规则](frontend/src/practice-game.ts) · [训练牌谱](frontend/src/practice-archive.ts) |
| Java 任务控制面 | Java 21、Spring Boot 3.5.7、Spring MVC、Bean Validation、Actuator | 校验任务配置，处理幂等创建、任务领取、租约续期和调用预算预留，通过 Actuator 提供健康检查。[OpenAPI 3.0.3 契约](control-plane/openapi.yaml) |
| 回放助手（RAG） | Spring MVC、BM25、OpenAI 兼容工具调用、Server-Sent Events（SSE） | Java 读取短局归档，按步骤查证或跨局检索。启用模型解读后，模型选择只读工具，服务通过 SSE 返回来源和回答。[归档检索](control-plane/src/main/java/io/github/liveoveryu/eval/ReplayArchive.java) · [问答流程](control-plane/src/main/java/io/github/liveoveryu/eval/ReplayAssistantController.java) |
| 数据与事务 | PostgreSQL 16、H2、Spring JDBC、HikariCP、Flyway | Compose 使用 PostgreSQL，本机直接启动默认使用 H2 文件库。控制面通过 JdbcTemplate、事务行锁和唯一约束保存预留记录，确保同一步动作只提交一次。[任务服务](control-plane/src/main/java/io/github/liveoveryu/eval/RunService.java) · [数据库迁移](control-plane/src/main/resources/db/migration) |
| Python 评测执行 | Python 3.11、LangGraph 1.2.24、OpenAI Python SDK 2.29 | 单步探针校验模型的 JSON 决策并与参考动作比较。多步短局由 LangGraph 编排预留、决策、规则校验、提交和按条件重试。接管任务的 Worker 从 Java 读取已提交动作，按种子重建牌局。[单步评估器](eval_worker/decisions.py) · [短局执行图](eval_worker/shortgame_graph.py) |
| 离线实验分析 | Python 标准库、NumPy、Matplotlib | 短局配对脚本重放归档，定位首次合法动作分歧，导出 Markdown、JSON 和源文件 SHA-256。统计模块使用 NumPy，探针图表由可选的 Matplotlib 导出为 SVG 和 PNG。[配对分析](scripts/analyze_shortgame_pairs.py) · [图表生成](scripts/plot_evaluation.py) |
| 构建与验证 | Node.js 22、Maven、Docker Compose、GitHub Actions | 源码镜像将 Vite 产物打入 Spring Boot JAR，页面与 API 同源提供。CI 执行前端类型检查和构建、Python 测试与归档回放、JUnit / MockMvc 测试及 H2、PostgreSQL 端到端联调。[镜像构建](docker/control-plane.Dockerfile) · [CI 流程](.github/workflows/ci.yml) |

## 核心能力

| 能力 | 实现方式 | 解决的问题 |
|---|---|---|
| 幂等提交 | `Idempotency-Key`、规范化配置哈希与唯一约束 | 客户端重试不会创建重复任务；同键不同配置返回 409 |
| 持久化任务 | `run → case → attempt` 数据模型与显式状态机 | 任务进度、失败和调用历史能够独立查询与恢复 |
| 预算控制 | 调用前预留 attempt，事务与行锁保护计数 | 单样本与整批任务均有调用上限，重启不重置预算 |
| 故障接管 | 租约、后台心跳与 token 校验 | Worker 退出后可接管，旧 Worker 无法覆盖新结果 |
| 检查点恢复 | 探针保存样本终态，短局逐步提交合法动作 | 接管后跳过已完成的探针样本，或从短局最后一个已提交动作继续 |
| 可追溯报告 | 原始 prompt / 响应、源码指纹、模型名、usage 与延迟 | 能从聚合指标定位到具体输入、输出和执行版本 |

## 核心设计

```mermaid
flowchart LR
    Caller["实验脚本"] -->|读取历史结果| Archive["JSON 归档"]
    Caller -->|创建任务 / 查询进度| API["Spring Boot REST API"]
    API --> Service["任务状态机、幂等、租约、预算"]
    Service --> DB[("PostgreSQL / H2")]
    Worker["Python Worker，可运行多个实例"] -->|"领取 / 心跳 / 预留 / 回传"| API
    Worker --> Probe["probe-v2 单步评估器"]
    Worker --> Game["shortgame-v1 短局执行图（LangGraph）"]
    Probe --> Decision["OpenAI 兼容模型接口 / 本地 mock"]
    Game --> Decision
```

- **事务范围**：数据库事务只覆盖领取、预算与结果写入；模型 HTTP 请求在事务外执行。
- **并行粒度**：多个 Worker 并行执行不同任务，同一任务同时只有一个有效租约持有者。
- **去重边界**：任务创建、调用预留、结果回传分别保证本地幂等。模型已回答但 Worker 未回传时，无法保证供应商只执行一次；未知 attempt 保留预算占用。
- **部署形态**：一个 Spring Boot 应用、独立数据库和可增加实例的 Python Worker。数据库协调任务领取，当前规模无需引入额外消息中间件。

详细的分层、任务状态机、并发时序与取舍见 [架构说明](docs/architecture.md)。

## 快速启动

### 1. 启动 Docker 服务

需要 **Docker Desktop / Docker Engine 与 Compose v2**。Java、Maven、Python 均由镜像提供；运行免费示例不需要模型 API Key。以下命令使用 PowerShell，在仓库根目录执行。

```powershell
git clone https://github.com/liveover-yu/liars-bar-agent-eval.git
cd liars-bar-agent-eval

# 已有 .env 时保留原配置
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose up --build -d --scale worker=2
docker compose ps
```

Compose 启动 PostgreSQL、Spring Boot、牌局单步实验服务和两个 Worker。首次启动会拉取镜像并安装依赖，服务就绪后可检查健康状态。

```powershell
Invoke-RestMethod http://127.0.0.1:8080/actuator/health
# 预期：status 为 UP
```

API 地址为 `http://127.0.0.1:8080`。数据库保存在命名卷中；`docker compose stop` 停止服务，`docker compose up -d --scale worker=2` 再次启动。

服务启动后可以打开陪练桌。查阅历史评测时，配对报告列出了 32 对短局的决策差异和失败记录。要执行新任务，可使用下一节的 PowerShell 示例。[本机陪练桌](http://127.0.0.1:8080/#/practice) · [短局配对报告](analysis/experiments/shortgame-history-paired-20261121/paired-report.md)

单步决策实验用 48 道手牌题比较四种提示，共归档了 576 条作答。启动 Compose 后，可以通过 `GET /context-api/options` 查询本地实验服务的可用配置。[题库](contracts/context-eval/cards.json) · [归档报告](analysis/experiments/context-v1-cards/report.md)

开发陪练前端时使用 Node.js 22.12 或更高版本。从仓库根目录执行以下命令，再打开终端显示的本地地址。连接 Java 控制面时，可用 `CONTROL_PLANE_URL` 指定后台地址，默认使用本机 8080 端口。

```powershell
cd frontend
npm ci
npm run dev
```

`npm run build` 检查类型并生成 `frontend/dist`。从源码构建的控制面 Docker 镜像将该目录打包为 Spring Boot 静态资源，页面与 API 共用同一地址。

默认配置使用本地开发密钥。若修改了 `.env` 中的 `LIARS_CONTROL_API_KEY`，下方请求头也需同步修改。镜像拉取受限或已有 jar 时，可使用 [预打包构建入口](docs/docker-verification.md#本次实际构建入口)。

### 2. 完成一次免费评测

容器中的 Worker 会自动领取任务。复制以下代码，创建 6 个样本的 mock 任务，并等待报告：

```powershell
$headers = @{
  'X-API-Key' = 'local-dev-key-change-me'
  'Idempotency-Key' = [guid]::NewGuid().ToString()
}
$body = @{
  mode = 'mock'
  boards = @('QQJ_3')
  repeats = 1
  seed = 42
  maxAttempts = 1
  maxCalls = 6
} | ConvertTo-Json

$run = Invoke-RestMethod -Method Post `
  -Uri 'http://127.0.0.1:8080/api/runs' `
  -Headers $headers -ContentType 'application/json' -Body $body

$deadline = (Get-Date).AddSeconds(60)
do {
  $state = Invoke-RestMethod `
    -Uri "http://127.0.0.1:8080/api/runs/$($run.runId)" -Headers $headers
  if ($state.status -in @('SUCCEEDED', 'FAILED', 'CANCELLED')) { break }
  Start-Sleep -Seconds 1
} while ((Get-Date) -lt $deadline)

Invoke-RestMethod `
  -Uri "http://127.0.0.1:8080/api/runs/$($run.runId)/report" -Headers $headers
```

正常完成时，报告包含 `status=SUCCEEDED`、`totalCases=6`、`successCases=6`、`callCount=6`、`totalTokens=0`。mock 使用固定种子的模拟动作，验证完整执行链路，不访问模型供应商。

### 3. 查询、取消与恢复

| 操作 | 接口 |
|---|---|
| 创建 / 列出任务 | `POST /api/runs` · `GET /api/runs` |
| 查询状态 | `GET /api/runs/{runId}` |
| 分页结果 / 聚合报告 | `GET /api/runs/{runId}/results` · `GET /api/runs/{runId}/report` |
| 取消 / 恢复 | `POST /api/runs/{runId}/cancel` · `POST /api/runs/{runId}/resume` |

所有 `/api/**` 请求携带 `X-API-Key`。恢复要求存在未完成样本及剩余预算；已完成的成功、失败检查点和预算计数都会保留。请求结构与错误码见 [接口说明](control-plane/README.md) 和 [OpenAPI 契约](control-plane/openapi.yaml)。

<details>
<summary>本机开发：Spring Boot + H2 + Python Worker</summary>

需要 JDK 21、Maven 3.9+、Python 3.11+。在仓库根目录执行；若 Docker 栈已占用 8080，先运行 `docker compose stop`。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
mvn -f control-plane/pom.xml verify

$env:LIARS_CONTROL_API_KEY = 'local-dev-key-change-me'
java -jar control-plane/target/liars-eval-control-plane-0.1.0.jar
```

新终端进入同一目录，启动 Worker：

```powershell
$env:LIARS_CONTROL_API_KEY = 'local-dev-key-change-me'
.\.venv\Scripts\python.exe -m eval_worker --server http://127.0.0.1:8080
```

接着执行上面的免费任务示例。默认 H2 文件写入启动目录的 `data/`，重启时使用同一工作目录。原生 Java / Python 不自动读取 `.env`，需要使用环境变量。Linux / macOS 将 Python 路径替换为 `.venv/bin/python`，环境变量使用 `export`。

</details>

## 回放助手

启动 Java 控制面后，以下 PowerShell 示例可查询种子 1201、P3、第 3 步的历史决策。免费直查接口会按 SSE 格式返回证据和回答。

```powershell
$ask = @{
  id = [guid]::NewGuid().ToString()
  question = '这一步两组分别怎么选？'
  seed = 1201
  seat = 'P3'
  step = 3
  hybrid = $false
} | ConvertTo-Json
$response = Invoke-WebRequest -UseBasicParsing -Method Post `
  -Uri 'http://127.0.0.1:8080/replay-assistant/ask' `
  -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($ask))
$response.Content
```

| 可以这样问 | 可以在归档里核对什么 |
|---|---|
| 这一步两组分别怎么选？ | 同一手牌下，仅看当前局面的模型选择放过，加入公开历史的模型选择质疑。 |
| 这一步看到了哪些公开事件？ | 历史组当时的输入包含 16 条公开事件，可以在返回的数据中核对。 |
| 找出从放过改为质疑的牌局 | 在 32 对实验中，有 7 对的首次动作分歧符合这个方向。助手列出前 5 条来源，可按位置查阅原始 JSON。 |

按步查询用种子、座位和步号定位原始记录。跨局检索以每对实验的首次分歧、观察期内动作一致的样例及失败步骤为范围，按问题中的条件筛选，再用 BM25 给关键词匹配结果排序。两种查询都读取构建时打包进 Java 服务的同一份[短局实验归档](analysis/experiments/shortgame-history-paired-20261121)。

回放助手的检索增强生成（RAG）流程将命中记录交给模型作为回答依据，`evidence` 消息包含来源位置。

**模型解读**可在 Compose 的 `.env` 中设置 `REPLAY_MODEL`、`REPLAY_API_KEY` 和 `REPLAY_API_BASE`（默认 `https://api.deepseek.com`），再执行 `docker compose up -d --no-deps control-plane` 启用。将同样的请求体发往 `POST /api/replay-assistant/ask`，在 `X-API-Key` 请求头传入控制面访问密钥。此模式使用供应商额度，供应商需支持 OpenAI 兼容的工具调用和流式回答。

模型可调用 `get_step` 读取该步输入和动作、`get_public_history` 读取当时可见的事件，或用 `search_archive` 跨局检索。回答文本以 `delta` 消息返回。要停止生成，可调用 `DELETE /replay-assistant/requests/{id}`，传入该请求的 UUID。

如需在模型解读中使用混合检索，为控制面另外配置 `REPLAY_EMBED_BASE`、`REPLAY_EMBED_MODEL` 和 `REPLAY_EMBED_KEY`，再执行上面的 Compose 命令。请求体将 `hybrid` 设为 `true` 后，跨局查询会结合 BM25 与向量相似度排序，并使用 Embedding 服务额度。

## 接入 DeepSeek

在运行 Compose 的终端中设置凭证，并更新 Worker 环境；应用密钥与模型供应商密钥是两套不同配置：

```powershell
$env:LIARS_API_BASE_URL = 'https://api.deepseek.com'
$env:LIARS_API_KEY = '<你的 DeepSeek API Key>'
docker compose up -d --no-build --no-deps --force-recreate --scale worker=2 worker
```

也可以将这两项写入 `.env` 后执行相同命令。Shell 中的同名环境变量优先于 `.env`。评测任务由 Worker 读取 `LIARS_API_KEY` 调用供应商。回放助手由 Java 控制面读取独立配置的 `REPLAY_API_KEY`。

配置 Key 不会自动调用模型。普通任务显式设置 `mode='llm'`、`model='deepseek-chat'` 后才访问供应商。使用本机 Worker 时，在它的启动终端设置相同变量即可。

仓库提供两组规则、总上限 96 次调用的实验脚本。运行客户端脚本需要本机 Python 3.11+，这份脚本只使用标准库：

```powershell
# 默认只打印实验计划，不调用模型
python scripts/run_model_experiment.py

# 实际执行：产生供应商消耗；目录已存在时拒绝覆盖
python scripts/run_model_experiment.py --execute `
  --out-dir analysis/experiments/deepseek-v2-rerun-001
```

脚本通过 Java API 创建任务，容器中的 Worker 完成调用，随后导出配置、逐样本原始结果和聚合报告。若更改过控制面密钥，运行客户端前也需设置对应的 `LIARS_CONTROL_API_KEY`。

## 实验与验证

### 后端执行验证

| 验证 | 实测结果 |
|---|---|
| Java 集成测试 | 22 项通过，覆盖并发领取、幂等、预算竞争、租约、短局动作提交与故障接管 |
| Python 测试 | 101 项通过，包含评测平台与线下牌桌两组 unittest 测试 |
| Docker mock 联调 | 8 个任务、72 个成功样本，538 项验收断言通过 |
| 调用上限 | `maxCalls=1` 的任务在一次预留后按预期停止 |
| 多 Worker 与持久化 | 两个 Worker 都实际领取任务；PostgreSQL 和 Java 重启后 9 个任务的数据保持 |

上述 Java、Python 测试对应提交 `3f5a841`。同一轮 CI 还通过了前端构建、归档离线回放以及 H2、PostgreSQL 端到端联调。[GitHub Actions 运行记录](https://github.com/liveover-yu/liars-bar-agent-eval/actions/runs/45053833433)

加入回放助手后，本地前端构建通过，Java 测试共 24 项通过。新增的 2 项测试用真实归档核对步骤和跨局命中数，并用本地模拟供应商验证工具结果回传、流式回答、向量检索及模型失败时保留证据。浏览器已验证停止、重试和来源跳转。助手的真实付费模型调用尚待验证。[回放助手测试](control-plane/src/test/java/io/github/liveoveryu/eval/ReplayAssistantTest.java)

表中的 Docker mock 联调和重启数据来自较早的预打包镜像验收。[Docker 验收记录](docs/docker-verification.md)

### 本项目采集的 DeepSeek 实验

2026-11-18，通过 Java 控制面和两个 Docker Worker，执行 `probe-v2` 的 8 牌面 × 6 枪膛状态。两套规则每状态各调用一次，无重试，共 96 次调用。请求名为 `deepseek-chat`，供应商返回模型字段为 `deepseek-flash`。

| 规则文本 | 有效结果 / 计划样本 | 格式失败 | 有效响应参考一致率 |
|---|---|---|---|
| 中性规则 | 47/48 | 1 | 22/47 = 46.8% |
| 生存威胁规则 | 48/48 | 0 | 18/48 = 37.5% |

![DeepSeek 实验的覆盖率与条件参考一致性](docs/figures/real-deepseek-outcomes.svg)

每次响应的输入、原始输出、错误、源码指纹、usage 和延迟均已保存。格式失败未被补跑替换；任务执行状态与动作质量分别报告。

评分采用公开生成假设下的单步效用参考，不等于整局胜率。全量套件的“永不质疑”基线为 35/48（72.9%）；只比较中性规则的有效子集时，基线为 35/47（74.5%）。本次模型结果均未超过对应基线，每状态仅一次采样，作为初步实验保留。完整分母、任务 ID 与原始材料见 [实验报告](docs/evaluation-results.md)，推导和适用范围见 [评测方法](docs/evaluation-methodology.md)。

<details>
<summary>运行自动验证与重绘实验图表</summary>

本机开发环境准备完成后执行：

```powershell
mvn -f control-plane/pom.xml verify
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m unittest discover -s practice/offline_table/tests -v
.\.venv\Scripts\python.exe scripts/smoke_platform.py
```

`smoke_platform.py` 使用随机端口、临时数据库和独立应用密钥，实际启动并重启 Java，验证 Python 补齐检查点。Docker 栈已启动时，也可直接运行标准库客户端：

```powershell
python scripts/smoke_compose.py
```

重新绘制已采集的数据，不调用模型：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-viz.txt
.\.venv\Scripts\python.exe scripts/plot_evaluation.py `
  --experiment-dir analysis/experiments/deepseek-v2-20261118
```

输出包含 SVG、PNG 与来源指纹。重新生成中文图表需 Microsoft YaHei 或 Noto CJK 等字体；浏览已导出的 SVG 无需安装字体。GitHub Actions 配置覆盖 Python、Java 与 H2 / PostgreSQL 联调，运行状态以实际 Actions 记录为准。

</details>

## 项目结构

```text
frontend/                 Vue 陪练桌、玩家对局复盘与定向训练
control-plane/            Spring Boot API、任务状态机、事务与 Flyway 迁移
eval_worker/              Worker 租约、单步评估器、LangGraph 短局执行图
practice/offline_table/   线下牌桌与短局套件复用的游戏引擎
contracts/                版本化场景与跨语言 case 契约
analysis/                 条件参考策略、探针与离线分析工具
  experiments/            本项目新采集的配置、报告与原始响应
scripts/                  联调验收、实验采集和图表生成
docs/                     架构、评测方法、验收记录与图表
tests/                    Python 回归与故障注入测试
docker/                   Java / Python 构建入口
compose.yaml              PostgreSQL + Spring Boot + Worker 部署
```

## 文档导航

| 文档 | 内容 |
|---|---|
| [架构说明](docs/architecture.md) | Agent 与后端架构、事务边界、状态机、租约接管与故障语义 |
| [控制面说明](control-plane/README.md) | 配置、API、幂等与错误处理 |
| [OpenAPI 契约](control-plane/openapi.yaml) | 请求、响应和接口结构 |
| [评测方法](docs/evaluation-methodology.md) | 场景假设、概率推导、参考基线、指标分母与统计边界 |
| [单步探针报告](docs/evaluation-results.md) | 探针样本、参考一致率、图表与复现命令 |
| [短局执行与恢复](docs/shortgame.md) | LangGraph 节点、动作检查点、回放与故障验收 |
| [短局配对报告](analysis/experiments/shortgame-history-paired-20261121/paired-report.md) | 32 对归档的首次决策分歧、调用量和逐对明细 |
| [Docker 验收记录](docs/docker-verification.md) | 实际构建入口、双 Worker 联调与重启验证 |

## 项目来源与实现范围

项目在既有骗子酒馆 LLM 游戏代码上扩展。原有游戏、玩家反思、提示词与示例记录继续保留；新增工作集中在 Spring Boot 任务控制面、持久化执行协议、Python Worker、版本化条件评测、容器部署及本项目采集的实验。旧示例日志的玩家成绩不进入当前展示。

Java 平台调度单步探针和有步数上限的四人短局。早期多个模型参与、带当局反思的完整对局仍从原有 Python 入口运行。

代码采用 [Apache License 2.0](LICENSE)。

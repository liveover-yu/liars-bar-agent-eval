# 骗子酒馆 AI 陪练桌

上家扣下两张牌，声称都是 K。你要质疑，还是放过？

一个人就能开四人桌。你坐 P1，另外三席分别是谨慎型、诈唬型和观察型电脑牌手。打完可以翻回自己犹豫的那一步，换个决定，看看同一手牌会怎样结算。

三位牌手各自决策，规则引擎统一发牌、校验和结算。默认使用本地策略，也可以让三个席位共用一个大模型，通过各自的手牌、公开记录和角色提示作出不同选择。

[实机演示](#实机演示) · [角色与玩法](#角色与玩法) · [技术栈](#技术栈) · [架构设计](#架构设计) · [技术亮点](#技术亮点) · [快速开始](#快速开始) · [验证与源码](#验证与源码)

## 实机演示

<video controls playsinline preload="none" width="100%" poster="docs/media/practice-table.jpg" src="frontend/public/practice-demo.mp4">
  <a href="frontend/public/practice-demo.mp4"><img src="docs/media/practice-table.jpg" alt="蓝白牌桌上，P2 的座位旁冒出三个思考点。点击观看演示。" /></a>
</video>

[观看完整实录（MP4，中文旁白和字幕）](frontend/public/practice-demo.mp4) · [下载视频](https://raw.githubusercontent.com/liveover-yu/liars-bar-agent-eval/main/frontend/public/practice-demo.mp4)

| 时间 | 画面里发生了什么 |
| --- | --- |
| 00:04 | 玩家暗出一张牌。轮到哪位对手，哪个座位旁就冒出省略号，约 1–2 秒后公布动作。 |
| 00:14 | 打开本局复盘，沿时间线选中自己的出牌决定，回到当时的手牌。 |
| 00:20 | 在教练挑出的牌谱里质疑、揭牌，再回到同一步改选「放过」。 |

## 角色与玩法

| 参与者 | 在牌桌上做什么 |
| --- | --- |
| 真人 · P1 | 暗出手牌，或判断要不要质疑上家。每次自己做过的决定都可以回看。 |
| 谨慎型 · P2 | 本地策略优先单出一张符合目标的牌，拿不到真牌时才虚报。 |
| 诈唬型 · P3 | 手里有真牌也可能故意虚报。同样是暗出一张，未必和 P2 有相同含义。 |
| 观察型 · P4 | 质疑前会看上家的公开揭牌记录。上家最近三次揭牌中有两次虚报，会影响这次判断。 |
| 陪练教练 | 从真实牌谱挑选可自主质疑的局面。先陪玩家看公开线索，交卷后再结合揭出的牌讲解。 |

**和三个对手开桌。** 点击「开始陪玩」。每轮有一张目标牌，你可以暗出手里的 1–3 张，声称它们都符合目标。目标牌和 Joker 都算真牌。有人质疑时才翻牌，只要有一张不符，出牌者受罚。如果全部符合，则由质疑者受罚。本局进度保存在当前浏览器，刷新后可从大厅返回。

**重打刚才那一步。** 比如你刚才放过了上家，现在想知道质疑会怎样。打开「本局可视化复盘」，选中时间线上标有「你的决定 · 可重练」的动作，点击「从这里重练」。你会拿回当时的手牌，在独立分支里改选，再回到原局查看第一次的记录。

**让教练挑题。** 在大厅输入「我想练什么时候该质疑，来三手」，也可以缩小范围，比如「练两手上家暗出两张的牌」。教练会从真实牌谱中选题。做决定前，你能看自己的手牌和上家的出牌张数。提交后，教练才用原牌谱的揭牌记录解释这手是真是假。想先试一道，可以直接点「练这手真实牌谱」。

## 技术栈

| 模块 | 技术 | 职责 |
| --- | --- | --- |
| 陪练前端 · 页面 | Vue 3、Composition API、TypeScript、Vite | 大厅、牌桌、教练对话和复盘使用 Vue 单文件组件。手牌、当前席位和公开事件变化时，页面随响应式状态更新。 |
| 陪练前端 · 布局与动画 | CSS Grid、Flexbox、媒体查询、CSS 关键帧动画、Lucide 图标 | 桌面并排展示牌桌和侧栏，窄屏重排。电脑思考时，当前座位旁的三个点依次跳动。 |
| 陪练前端 · 请求与存档 | Fetch API、AbortController、Web Storage | 请求模型动作时可超时取消。`localStorage` 用于刷新后恢复原局，`sessionStorage` 记录当前标签页练过的题。 |
| 对局与重练 | TypeScript 规则引擎、决策前快照、JSON 牌谱 | 引擎校验行动并写入时间线。重练时从快照开分支，定向训练从真实牌谱选题。 |
| 模型接入 | Java 21、Spring Boot 3.5、Spring MVC、OpenAI 兼容接口 | `POST /api/practice/move` 按席位请求候选动作，`POST /api/practice/coach` 根据玩家当前可见的牌局信息回答问题。供应商密钥保存在服务端。 |
| 历史牌谱归档问答 | **RAG（检索增强生成）、BM25**、可选 Embedding、SSE | 跨局查询用 BM25 按关键词相关性排序，可叠加向量相似度。启用模型解读后，模型依据查到的牌谱回答，接口通过 SSE 先发证据，再流式返回回答。 |
| 后台评测 | Python、LangGraph、Flask、Spring JDBC、PostgreSQL / H2 | LangGraph 编排短局评测，Flask 提供单步实验 API。Java 通过 JdbcTemplate 保存任务，Compose 部署用 PostgreSQL，本机原生部署用 H2。 |

## 架构设计

![陪练桌架构图。浏览器管理对局、复盘与训练，Spring Boot 为牌手和教练提供可选模型接口。](docs/media/practice-architecture.svg)

**一手牌如何走完。** P1 暗出两张牌后，引擎从手牌扣除这两张，公开事件只记录席位和张数。轮到 P2，牌桌冒出思考气泡，同时启动本地或模型决策。如果 P2 质疑，引擎才翻开 P1 刚才扣下的牌，逐张对照目标牌与 Joker，再记录谁受罚。如果 P2 放过，引擎进入 P2 的出牌阶段。[牌桌状态与回合推进](frontend/src/practice-game.ts)

## 技术亮点

### 让三个牌手在信息不对称下决策

轮到哪个席位，引擎就为哪个席位构造一次观察。模型请求包含本席手牌、目标牌、当前阶段、上家席位与出牌张数，以及最近 12 条公开事件。这样 P4 可以参考对手已经揭晓的虚报记录，却看不到刚扣下的底牌。三个席位可以使用同一个模型，差异来自各自拿到的信息和角色提示。[席位观察与本地策略](frontend/src/practice-game.ts) · [服务端角色提示](control-plane/src/main/java/io/github/liveoveryu/eval/PracticeController.java)

### 模型超时或出错，一步仍只结算一次

思考气泡和模型请求同时开始。模型很快返回时，牌桌等本次 1–2 秒的展示停顿结束再行动。模型到两秒仍未返回、请求失败或动作非法时，本地策略接手，并在事件中标明来源。

例如，手里只有一张 Q，模型却要求打两张 Q。服务端会逐张核销手牌并拒绝该动作，浏览器规则引擎在执行动作前也会检查。对同一局重复触发推进时，调用方复用正在执行的任务。提交前还要核对事件编号和取消信号，迟到的回复无法把已经结束的回合再走一遍。[回合编排](frontend/src/practice-game.ts) · [模型动作校验](control-plane/src/main/java/io/github/liveoveryu/eval/PracticeController.java)

### 回到决定之前，换一种打法

公开时间线能告诉你「刚才放过了」，但其中没有底牌，单凭这条记录无法算出「当时质疑会怎样」。引擎在真人提交合法动作前复制完整局面，包括各席手牌、目标牌和随机数游标，并用这次动作的事件编号关联快照。点击重练时，它创建新的对局 ID，恢复快照，只复制该动作之前的公开记录。新分支继续按同一套规则结算，原局仍可从浏览器存档打开。[快照与分支实现](frontend/src/practice-game.ts) · [原局与分支独立性测试](frontend/tests/practice-game.test.mjs)

### 让教练用牌谱讲解一次真实选择

输入「练两手上家暗出两张的牌」，教练会取出最多两道符合出牌张数的题。选题器从种子 1201–1203 的 10 个预选局面中过滤，跳过已经练过的题，核对该步允许自由质疑，并找到原局紧随质疑动作的揭牌记录。玩家决定前，教练请求只携带本席手牌和公开线索。决定后才传入玩家的选择与原谱揭牌。即使玩家选了放过，也能看懂原谱后来证实了什么。[牌谱读取](frontend/src/practice-archive.ts) · [训练与教练交互](frontend/src/PracticeView.vue) · [原始牌谱样例](analysis/experiments/shortgame-history-paired-20261121/seed-1201.json)

## 快速开始

安装 Node.js 22.12 或更高版本后，在终端运行以下命令。默认使用本地策略牌手和牌谱教练，首次安装依赖后即可离线玩。

```sh
git clone https://github.com/liveover-yu/liars-bar-agent-eval.git
cd liars-bar-agent-eval/frontend
npm ci
npm run dev
```

打开终端显示的地址，默认是 [http://127.0.0.1:5173/](http://127.0.0.1:5173/)。

### 让大模型坐上牌桌（可选）

在仓库根目录创建 `.env`，设置 `REPLAY_API_BASE`、`REPLAY_MODEL`、供应商密钥 `REPLAY_API_KEY`，以及自选的本机控制面密钥 `LIARS_CONTROL_API_KEY`。在同一目录启动服务。

```sh
docker compose up --build -d control-plane
```

进入「模型设置」，勾选「使用服务端模型」，输入控制面密钥。每个模型牌手只收到本席手牌和公开记录。如果两秒内没有拿到合法动作，本地策略就接手这一步。训练中也可以向模型教练提问，模型调用使用所配置供应商的额度。[打开本机陪练桌](http://127.0.0.1:8080/#/practice)

## 验证与源码

在仓库根目录运行以下两组测试。第一项使用 Node.js 22.12 或更高版本，第二项使用 JDK 21 和 Maven。

```sh
node --experimental-strip-types --test frontend/tests/practice-game.test.mjs
mvn -f control-plane/pom.xml -Dtest=PracticeControllerTest test
```

引擎测试覆盖重复出牌、强制质疑、分支恢复、取消和迟到响应。接口测试使用本地模拟供应商，检查三个席位实际发出的消息、模型动作是否合法，以及教练何时收到揭牌信息。[引擎测试](frontend/tests/practice-game.test.mjs) · [模型接口测试](control-plane/src/test/java/io/github/liveoveryu/eval/PracticeControllerTest.java)

### 同仓库的历史评测与归档问答

陪练从早期短局评测生成的 JSON 牌谱中取题。浏览器直接读取归档，开桌或练题均无需启动评测 Worker。两套功能共用 Java 服务中的模型客户端和模型配置，陪练页也会通过 `/replay-assistant/options` 查询模型是否可用。[训练数据入口](frontend/src/practice-archive.ts) · [配对实验报告](analysis/experiments/shortgame-history-paired-20261121/paired-report.md)

后台评测通过任务 API 单独启动。LangGraph 编排短局评测，Flask 提供单步实验 API，Spring JDBC 在 PostgreSQL 或 H2 中保存任务。归档问答用 RAG 检索历史记录，支持 BM25、可选向量检索和 SSE 流式回答。[评测执行图](eval_worker/shortgame_graph.py) · [后台平台说明](CARD-PLATFORM.md)

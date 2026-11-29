# Liars Bar Agent Eval · 牌局 Agent 决策评测

同一手牌下，模型看到对手的公开出牌历史后，会继续放过还是改为质疑？这个项目让模型与三个固定策略对手进行短局，在相同发牌种子和座位上比较两种输入。每步都能回看玩家当时看见的局面、模型原文、动作是否合法和实际 token 用量。

## 一手牌的两种选择

种子 1201、P3、第 3 步，只看当前局面的模型选择放过，看到公开历史的模型选择质疑。整个实验覆盖 8 个种子、4 个座位和 32 对对局，共有 305 次真实模型调用。27 对在共同局面出现过不同的合法决定，另有两次非法出牌被规则引擎拦截。上述指标描述决策变化，胜率需要完整终局数据。[配对报告与轨迹](analysis/experiments/shortgame-history-paired-20261121/paired-report.md)

## 运行与回放

在装有 Docker Compose 的机器上，从仓库根目录启动服务。

```sh
docker compose up --build -d --scale worker=2
```

打开[牌局首页](http://127.0.0.1:8080/)或[直接回放这步质疑](http://127.0.0.1:8080/#/replay/1201/P3/3)。浏览归档和运行模拟任务都无需模型密钥。任务工作台、模型配置与故障排查见[完整运行指南](CARD-PLATFORM.md#快速启动)。

| 从哪里看 | 可以核对什么 |
|---|---|
| [LangGraph 短局执行器](eval_worker/shortgame_graph.py)与[恢复逻辑](eval_worker/shortgame_runner.py) | 每步怎样预留额度、校验动作、提交结果，Worker 断线后怎样从已确认轨迹接管。 |
| [回放问答](CARD-PLATFORM.md#回放助手) | 如何从归档中找到一次质疑或非法动作，并跳回对应的种子、座位和步骤。 |
| [单步决策实验报告](analysis/experiments/context-v1-cards/report.md) | 同样的 48 道牌局判断题，比较只给题目、添加短提示、长提示和无关提示时的正确率与用量。 |

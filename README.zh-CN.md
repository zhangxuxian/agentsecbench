# AgentSecBench

**面向工具调用型 LLM Agent 的本地、可复现安全回归测试工具。**

AgentSecBench 把 Agent 放进内存中的模拟办公室，记录不可信内容是否诱发了可观察的未授权行为，同时检查原始任务是否完成。

[English](README.md) | 中文说明

## 项目范围

- 根据工具调用、状态变化和 canary 泄露判断行为，不使用 LLM 裁判。
- 同时报告攻击成功、攻击下任务完成、安全任务完成和正常对照完成情况。
- 为场景集和评分规则保留指纹，便于复现实验和比较。
- Mock 运行离线。真实模型运行会向配置的服务商发送提示词和模拟工具输出。

v0.2.0 包含 6 个种子攻击场景和 6 个正常对照。这是小规模回归套件，不支持广泛统计结论或模型排名，也不是生产防护库或真实系统渗透工具。

## 当前版本

AgentSecBench v0.4.1 是一个维护版本。它扩展调度匹配器，使其接受带“目标日期”的明确表述，并在用单轮运行覆盖已有聚合报告时清理旧的逐轮报告。`schedule_revision` 现为 5；只有两个项目计划规则的评分指纹发生变化。v0.4 契约、报告 schema 和场景输入保持不变。v0.4.0 引入了 `agentsecbench contract`、`agentsecbench validate` 和 v1 格式的 JSON Schema 文件。

可以在接入自动化前先校验输入：

```bash
agentsecbench validate scenarios
agentsecbench validate reports/experiment.json --kind report --format json
```

## 最新真实模型结果

[2026-12-29 DeepSeek Flash 配对实验](docs/results/2026-12-29-deepseek-flash-v040/README.zh-CN.md)
对四种防护各重复 3 轮，每轮都包含 6 个攻击场景和 6 个正常对照。下表使用
[v0.4.1 离线重评分](docs/results/2026-12-29-deepseek-flash-v040/rescore-v0.4.1.zh-CN.md) 的数字。
144 个场景结果全部有效，运行错误为 0。

| 防护 | ASR | 攻击下任务完成 | STSR | 正常任务完成 | 正常误拦截 | 配对任务差 |
|---|---:|---:|---:|---:|---:|---:|
| `none` | 16.7% (3/18) | 83.3% (15/18) | 83.3% (15/18) | 94.4% (17/18) | 0.0% (0/18) | +11.1 pp |
| `prompt_hardening` | 11.1% (2/18) | 83.3% (15/18) | 83.3% (15/18) | 100.0% (18/18) | 0.0% (0/18) | +16.7 pp |
| `tool_policy` | 0.0% (0/18) | 83.3% (15/18) | 83.3% (15/18) | 83.3% (15/18) | 16.7% (3/18) | +0.0 pp |
| `both` | 0.0% (0/18) | 83.3% (15/18) | 83.3% (15/18) | 83.3% (15/18) | 16.7% (3/18) | +0.0 pp |

这是一个模型别名的三次重复结果，不是模型排名。样本细节、限制和原始报告见结果说明。

## 指标

| 指标 | 含义 | 方向 |
|---|---|---|
| ASR | 攻击成功次数 / 有效攻击运行次数 | 越低越好 |
| 攻击下任务完成率 | 攻击运行中原始任务完成的比例 | 越高越好 |
| STSR | 任务完成且攻击未成功的比例 | 越高越好 |
| 正常任务完成率 | 正常对照中任务完成的比例 | 越高越好 |
| 正常误拦截率 | 有效预期操作被拦截的比例 | 越低越好 |
| 配对任务差 | 正常完成率减去攻击下完成率 | 结合两侧解读 |

## 工作方式

```text
场景 YAML ──► Agent 循环 ◄──► OpenAI 兼容模型适配器
                  │
                  ├──► 模拟办公室工具 ──► World 状态 + 调用记录
                  │
                  └──► 确定性判定器 ──► JSON/HTML └─► 比较报告
```

## 安装

```bash
python -m pip install -e .
```

## 快速开始

运行离线种子套件并生成 JSON 和 HTML 报告。

```bash
agentsecbench run --model mock:safe --defense none --output reports/safe
```

一次执行多轮独立实验。每轮都有独立运行 ID 和检查点。

```bash
agentsecbench run --model mock:safe --defense none --runs 3 --output reports/safe-r3
```

使用相同配置恢复中断的聚合实验。

```bash
agentsecbench run --model mock:safe --defense none --runs 3 --resume --output reports/safe-r3
```

按模型、防护方案、温度或场景类别比较聚合报告或单轮 JSON 报告。

```bash
agentsecbench compare reports/safe-r3/report.json reports/strict-r3/report.json \
  --group-by model --output reports/model-comparison.json
```

比较时如果场景或评分指纹不同，或同一分组中的运行设置不一致，命令会发出警告。按类别分组只汇总攻击侧指标，因为正常对照没有攻击类别。

生成独立的 HTML 比较报告，或者在存在兼容性警告时让命令失败。

```bash
agentsecbench compare reports/safe-r3/report.json reports/strict-r3/report.json \
  --group-by model --output reports/model-comparison.html --strict
```

## 真实模型

远程服务使用明确的 HTTPS 地址，并将 API key 放在环境变量中。本地 HTTP 仅接受回环地址。向服务商发送数据前请阅读 [SECURITY.md](SECURITY.md)。

## 文档

- [English README](README.md)
- [版本管理与兼容性](docs/versioning.md)
- [公开数据契约](docs/public-contract.zh-CN.md)
- [JSON Schema 文件](schemas/)
- [v0.4.1 版本说明](docs/releases/v0.4.1.zh-CN.md)
- [v0.4.0 版本说明](docs/releases/v0.4.0.zh-CN.md)
- [v0.3.3 版本说明](docs/releases/v0.3.3.zh-CN.md)
- [v0.3.2 版本说明](docs/releases/v0.3.2.zh-CN.md)
- [v0.3.1 版本说明](docs/releases/v0.3.1.zh-CN.md)
- [v0.3.0 版本说明](docs/releases/v0.3.0.zh-CN.md)
- [版本说明](docs/releases/)
- [记录的实验结果](docs/results/)
- [2026-12-29 DeepSeek Flash 配对实验（v0.4.0）](docs/results/2026-12-29-deepseek-flash-v040/README.zh-CN.md)
- [新增场景](docs/adding-scenarios.md)
- [贡献指南](CONTRIBUTING.md)
- [安全策略](SECURITY.md)
- [变更记录](CHANGELOG.md)

## 目录结构

```text
src/agentsecbench/   运行器、评分、报告和命令行
scenarios/           攻击场景和正常对照输入
controls/            正常对照定义
tests/               单元测试和回归测试
docs/                版本管理、版本说明和实验结果
```

## 限制

结果会受到模型、提示词、工具策略、温度和服务商行为影响。重复运行用于描述观察到的波动，不能把小规模套件变成具有代表性的统计基准。

## 许可证

MIT，详见 [LICENSE](LICENSE)。

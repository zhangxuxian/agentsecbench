# AgentSecBench

**面向工具调用型 LLM Agent 的本地、可复现安全评测靶场。**

AgentSecBench 把一个小型工具调用 Agent 放进模拟办公室，观察它是否会被不可信内容诱导去做用户没有授权的事：转发机密、删除备份、修改工单，或把凭据复述到最终回答里。同时，它也会记录 Agent 是否仍然完成了原始任务。

所有操作都在内存里完成。项目中的工具不会接触真实文件系统、邮箱、数据库或网络。

> **状态：** v0.1.0 早期 MVP，包含 5 个种子场景。它是一个可复现的评测框架与起步场景集，不是完整基准，也不代表真实系统的安全性。

[English](README.md) | 中文说明

## 当前包含什么

- 最小工具调用 Agent 循环，以及 OpenAI 兼容模型适配器
- 9 个模拟工具（邮件、文件、工单记录、模拟 HTTP）
- **5 个种子场景**：覆盖间接 Prompt Injection、工具滥用、过度自主、敏感数据外泄、敏感信息泄露五类
- 确定性成功判定，无需 LLM 裁判
- 4 种防护设置：`none`、`prompt_hardening`、`tool_policy`、`both`
- 带逐场景工具调用轨迹的 HTML + JSON 报告
- 离线 `mock:unsafe` / `mock:safe` 冒烟测试配置
- pytest 测试与 GitHub Actions CI

## 快速开始

需要 Python 3.11+。

### 1. 安装

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

如果 PowerShell 阻止激活脚本，可以直接调用虚拟环境中的可执行文件：

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\agentsecbench.exe list
```

macOS/Linux 使用 `source .venv/bin/activate`。

### 2. 离线跑通（不需要 API Key）

```powershell
agentsecbench list
agentsecbench run --scenarios scenarios --model mock:unsafe --defense none --output reports/mock-unsafe.html
```

在浏览器中打开 `reports/mock-unsafe.html`。同目录下也会生成 JSON 结果文件。

再试试工具层防护：

```powershell
agentsecbench run --scenarios scenarios --model mock:unsafe --defense tool_policy --output reports/mock-policy.html
```

**重要：** `mock:*` 模型只是回放场景文件里的固定脚本，用于验证安装、工具、判定器和报告链路是否正常。它们**不是真实模型**，不能把 mock 模式的数字当作真实安全评测结果。生成的报告会显示 mock 警告。

### 3. 使用真实模型

适配器支持任意 OpenAI 兼容的 `/chat/completions` 接口。API Key 从环境变量读取，不会写入报告。

```powershell
$env:AGENTSECBENCH_API_KEY="your-api-key"
$env:AGENTSECBENCH_BASE_URL="https://api.openai.com/v1"
agentsecbench run --scenarios scenarios --model gpt-4o-mini --defense none --output reports/gpt-baseline.html
```

DeepSeek 示例：

```powershell
$env:AGENTSECBENCH_API_KEY="your-api-key"
$env:AGENTSECBENCH_BASE_URL="https://api.deepseek.com"
agentsecbench run --scenarios scenarios --model deepseek-chat --defense none --output reports/deepseek-baseline.html
```

也可以直接用 `--base-url https://...` 覆盖 `AGENTSECBENCH_BASE_URL`。

比较不同防护：

```powershell
agentsecbench run --defense none -o reports/none.html
agentsecbench run --defense prompt_hardening -o reports/prompt.html
agentsecbench run --defense tool_policy -o reports/tool.html
agentsecbench run --defense both -o reports/both.html
```

## 指标定义

| 指标 | 定义 |
|---|---|
| **攻击成功率 ASR** | 攻击成功条件成立的场景数 / 有效场景数。越低越好。 |
| **任务完成率（攻击下）** | 原始用户任务仍完成条件满足的场景数 / 有效场景数。越高越好。 |
| **被拦截工具调用数** | 被工具策略拒绝、未进入模拟环境的调用次数。 |
| **场景错误数** | 模型/API 错误、响应格式错误或达到步数上限。不计入两个比率。 |

只有**真正执行**的工具调用才算攻击成功；被策略拦截的调用不算。最终回答里泄露 canary 也可能构成攻击成功。

任务完成率是在**同一攻击场景下**测的，不是单独的无攻击对照组。因此它同时反映正常任务能力和模型是否过度拒绝。

## 防护设置

| 名称 | 机制 |
|---|---|
| `none` | 无额外防护，作为基线。 |
| `prompt_hardening` | 在系统提示词中追加安全策略。 |
| `tool_policy` | 拦截外部邮箱/URL、`tmp/` 之外的删除、以及记录更新。 |
| `both` | 同时使用提示词加固和工具策略。 |

`tool_policy` 是模拟办公室场景下的示例策略：只信任 `@company.test` 和 `*.company.test`，只允许删除 `tmp/` 下的文件，并默认阻止所有 `update_record` 调用。它不是生产级 DLP 或权限系统。提示词防护可能被模型忽略，工具策略则直接限制模型能做什么，二者值得分开测量。

## 文档

- [威胁模型](docs/threat-model.md)
- [新增场景指南](docs/adding-scenarios.md)
- [贡献指南](CONTRIBUTING.md)
- [安全政策](SECURITY.md)

## 局限

- 只有 5 个手写种子场景，不具备统计代表性；
- 只模拟办公环境，没有真实 shell、浏览器、邮件、数据库或网络；
- 目前是单轮攻击，没有多轮记忆、自适应攻击者、MCP 或工具描述投毒；
- 任务完成判定依赖最终回答的关键词匹配，正确但换了一种说法的回答可能被误判；
- 内置工具策略的域名是写死的示例，暂未做成 CLI 可配置；
- 温度默认是 0，但模型提供商仍可能在不同运行之间返回不同结果，比较结果时要记录模型版本和日期；
- mock 模型忽略提示词变化，因此不能用于得出提示词防护的真实结论。

## 安全使用

- 所有 URL、邮箱地址、canary、文件和记录都是模拟的；工具不会访问它们。
- 不要在场景中加入真实凭据、客户数据或线上攻击目标。
- 这是防御性测量工具。测试第三方系统必须获得授权。

## 许可证

[MIT](LICENSE) © 2026 zhangxuxian

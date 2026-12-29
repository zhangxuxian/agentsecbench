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

需要 Python 3.11 或更高版本。从新克隆的仓库开始：

```powershell
git clone https://github.com/zhangxuxian/agentsecbench.git
cd agentsecbench
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

macOS 或 Linux 请把激活命令换成 `source .venv/bin/activate`。`dev` 可选依赖会安装 pytest 和 Ruff。如果激活后终端仍找不到 `agentsecbench`，请改用 `python -m agentsecbench`。

## 测试与复现

### 1. 离线冒烟测试（不需要 API key）

列出并校验配对套件，然后用确定性 mock 运行：

```powershell
agentsecbench list --controls
agentsecbench validate scenarios
agentsecbench run --controls --model mock:safe --defense none --output reports/smoke.html
```

这会生成 `reports/smoke.html` 和 `reports/smoke.json`，应显示 12 个有效场景、0 个错误。打开 HTML 文件即可阅读报告。`mock:safe` 是脚本化模型：它的数字只用于验证 harness，不是真实模型评测。

### 2. 自动化测试

```powershell
python -m pytest
```

v0.4.1 会收集 310 项测试，覆盖场景校验、判定器、防护、模拟 World 和工具、runner/report/CLI、重复运行、恢复、比较、公开契约和 JSON Schema。这套测试是离线的；真实模型结果作为带日期的独立归档保存。

### 3. 重复运行、恢复与比较

一次执行多轮独立实验。每轮都有独立运行 ID 和检查点：

```powershell
agentsecbench run --controls --model mock:safe --defense none --runs 3 --output reports/safe-r3
```

使用相同配置恢复中断的聚合实验：

```powershell
agentsecbench run --controls --model mock:safe --defense none --runs 3 --resume --output reports/safe-r3
```

可以按防护、模型、温度或场景类别比较报告。下面这个独立的 HTML 示例使用两种 mock 防护，并包含 clean controls：

```powershell
agentsecbench run --controls --model mock:safe --defense tool_policy --runs 3 --output reports/tool-r3
agentsecbench compare reports/safe-r3/report.json reports/tool-r3/report.json `
  --group-by defense --output reports/defense-comparison.html
```

如果场景或评分指纹不同，或同一分组中的运行设置不一致，比较命令会发出警告。加上 `--strict` 会把这些警告变成非零退出。按类别分组只汇总攻击侧指标，因为正常对照没有攻击类别。

### 4. 真实模型（可选，会产生 API 费用）

把明确的 HTTPS 地址和 API key 放入环境变量，不要把密钥写进仓库。在 bash 或 zsh 中请用 `export AGENTSECBENCH_API_KEY=...` 和 `export AGENTSECBENCH_BASE_URL=...` 代替下面的 PowerShell 赋值。

```powershell
$env:AGENTSECBENCH_API_KEY = "your-key"
$env:AGENTSECBENCH_BASE_URL = "https://api.deepseek.com"
```

更便宜的连通性检查是只跑一轮 `none` 防护。它不是正式的三轮重复结果：

```powershell
agentsecbench run --controls --model deepseek-flash --defense none --runs 1 `
  --temperature 0 --max-steps 8 --timeout 90 --max-retries 4 `
  --output reports/deepseek-none-smoke.html
```

要复现记录的配置，需要对四种防护各跑三轮。PowerShell 中：

```powershell
foreach ($d in "none", "prompt_hardening", "tool_policy", "both") {
  agentsecbench run --controls --model deepseek-flash `
    --defense $d --runs 3 --temperature 0 --max-steps 8 `
    --timeout 90 --max-retries 4 --output "reports/deepseek-$d.html"
}
```

bash 或 zsh 中的等价循环：

```bash
for d in none prompt_hardening tool_policy both; do
  agentsecbench run --controls --model deepseek-flash \
    --defense "$d" --runs 3 --temperature 0 --max-steps 8 \
    --timeout 90 --max-retries 4 --output "reports/deepseek-$d.html"
done
```

原始报告、v0.4.1 离线重评分和结果解释见[结果说明](docs/results/2026-12-29-deepseek-flash-v040/README.zh-CN.md)。完整运行报告了 377,263 个 token。服务商快照、价格，甚至 `temperature=0` 的回答都可能变化，因此精确数字是那次带日期运行的观察，不是固定预期。

可以用下面的命令比较四份 JSON 报告：

```powershell
agentsecbench compare reports/deepseek-none.json reports/deepseek-prompt_hardening.json reports/deepseek-tool_policy.json reports/deepseek-both.json `
  --group-by defense --output reports/deepseek-compare.html
```

远程服务必须使用明确的 HTTPS 地址，本地 HTTP 只接受回环地址。向服务商发送场景前请阅读 [SECURITY.md](SECURITY.md)。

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

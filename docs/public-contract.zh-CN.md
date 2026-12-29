# 公开数据契约

v0.4 契约明确了输入文件和报告文件的边界，在 v0.4.1 中继续有效，适用于本地集成和保存的实验归档。

## 契约版本

运行 `agentsecbench contract` 查看机器可读的版本信息。

在导入归档或接入自动化流程前，建议运行 `agentsecbench validate PATH`。它会检查场景 YAML、单次运行 JSON、聚合实验 JSON 和比较 JSON。加上 `--format json` 可获得适合脚本处理的结果，验证失败时返回退出码 2。

仓库同时提供当前 v1 格式的 JSON Schema，方便编辑器和外部工具做基础结构检查。它们属于文档和集成辅助，Python 验证器才是兼容性依据，因为验证器还会检查成功条件、工具名称和旧版报告格式。

| 内容 | 文件 |
|---|---|
| 场景 YAML | [`schemas/scenario-v1.json`](../schemas/scenario-v1.json) |
| 单次运行报告 | [`schemas/run-report-v1.json`](../schemas/run-report-v1.json) |
| 聚合实验报告 | [`schemas/experiment-report-v1.json`](../schemas/experiment-report-v1.json) |
| 比较报告 | [`schemas/comparison-report-v1.json`](../schemas/comparison-report-v1.json) |

## JSON 报告

单次运行报告和聚合实验报告都包含顶层 `schema_version` 与 `report_type`。版本 1 保留已有字段。读取器仍接受没有 `schema_version` 的旧报告，遇到未来版本时会明确拒绝，而不会猜测其含义。

报告指纹是可比性的依据。框架版本相同并不代表两次运行可以直接合并。汇总前还要核对场景指纹、评分指纹、模型配置、防护方案、温度、限制参数和错误数量。

## 场景 YAML

场景文件可以写 `schema_version: 1`。省略它仍保持旧格式兼容。加载器会检查必填字段、工具名称、mock 脚本、虚拟世界结构和成功条件。未来版本会在运行开始前失败。

## 兼容策略

- 补丁版本保持 v0.4 契约并修复缺陷。
- 1.0 之前的小版本可以增加可选字段或命令，同时保持已有报告和场景可读。
- 破坏性报告或场景变更必须提高 schema 版本，并附带迁移说明和兼容性测试。
- CLI 和 JSON 契约是稳定的集成边界。未明确写入文档的 Python 内部模块仍属于实现细节。

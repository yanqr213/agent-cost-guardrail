# agent-cost-guardrail

agent-cost-guardrail 是一个面向 AI 代理开发者的成本/预算护栏工具。它可以读取 Codex、Claude Code、自研 Agent 或 CI 产出的会话转录、token/工具调用账本、模型价格表和团队预算策略，判断本次任务是否超预算、是否需要降级模型、是否应该拆分任务，并输出 JSON、Markdown 与 JUnit 报告。

项目目标是“能接入自动化的工程工具”，不是一次性 demo：纯 Python 标准库实现核心逻辑，提供 CLI、可导入 API、配置校验、退出码、示例、测试和 GitHub Actions CI。

## 适用场景

- 在 Codex、Claude Code、自研 Agent 任务结束后做成本审计。
- 在 CI 中阻止单个 Agent 任务超过团队预算。
- 在预运行或 dry-run 阶段，根据 token 账本估算是否应降级模型。
- 在任务开始前用预计 token 和工具调用做预算预检，避免 agent 跑到一半才发现超支。
- 将 OpenAI、Anthropic Claude、LiteLLM、Codex-style 原始 usage 导出归一化后再做预算评估。
- 将多段转录、JSONL 事件流、模型价格表和团队策略合并为机器可读报告。
- 给平台团队提供统一的模型 allow/deny、软/硬预算阈值、工具调用上限和拆分建议。

## 安装

本项目兼容 Python 3.9+，运行时不依赖外网和第三方包。

```bash
python -m pip install .
```

开发模式：

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
```

无需安装也可以从源码运行：

```bash
PYTHONPATH=src python -m agent_cost_guardrail --help
```

Windows PowerShell：

```powershell
$env:PYTHONPATH="src"
python -m agent_cost_guardrail --help
```

## 快速开始

```bash
agent-cost-guardrail evaluate examples/session.json \
  --policy examples/policy.json \
  --prices examples/prices.json \
  --format markdown
```

输出 JSON 并写入文件：

```bash
agent-cost-guardrail evaluate examples/session.jsonl \
  --policy examples/policy.json \
  --prices examples/prices.json \
  --format json \
  --output reports/guardrail.json
```

初始化可编辑配置：

```bash
agent-cost-guardrail init --directory .guardrail
```

任务开始前做预算预检：

```bash
agent-cost-guardrail estimate \
  --model gpt-4.1-mini \
  --input-tokens 12000 \
  --output-tokens 3000 \
  --tool shell=8 \
  --policy examples/policy.json \
  --prices examples/prices.json \
  --format markdown
```

校验配置：

```bash
agent-cost-guardrail validate-config \
  --policy .guardrail/policy.json \
  --prices .guardrail/prices.json
```

把供应商原始 usage 导入为标准 session JSON：

```bash
agent-cost-guardrail import-usage examples/openai-usage.json \
  --provider openai \
  --output reports/openai-session.json

agent-cost-guardrail evaluate reports/openai-session.json \
  --policy examples/policy.json \
  --prices examples/prices.json
```

## CLI

### `evaluate`

```bash
agent-cost-guardrail evaluate INPUT [INPUT ...] [--policy policy.json] [--prices prices.json] [--format json|markdown|junit] [--output report.json] [--always-zero]
```

- `INPUT` 支持 JSON、JSONL、普通文本转录；多个输入会合并为一次评估。
- `--policy` 指定预算策略。省略时使用保守默认策略。
- `--prices` 指定价格表。省略时使用包内示例价格表；生产环境应显式传入团队维护的价格表。
- `--format` 输出 `json`、`markdown` 或 `junit`。
- `--output` 写入报告文件；省略时输出到 stdout。
- `--always-zero` 适合 advisory CI，只生成报告但不阻断流水线。

### `estimate`

```bash
agent-cost-guardrail estimate --model MODEL [--input-tokens N] [--output-tokens N] [--tool name=count] [--policy policy.json] [--prices prices.json] [--format json|markdown|junit] [--output report]
```

`estimate` 会构造一个合成 session 并复用完整策略引擎，适合在真正启动昂贵 agent 任务前做预算预检。

常用参数：

- `--model`：预计使用的模型，必填。
- `--input-tokens`、`--output-tokens`、`--cached-input-tokens`、`--reasoning-tokens`：预计 token。
- `--tool name=count`：预计工具调用次数，可重复，例如 `--tool shell=20 --tool web_search=2`。
- `--session-id`、`--team`、`--task`：写入报告元数据。
- `--always-zero`：只发布建议报告，不阻断 CI。

### `import-usage`

```bash
agent-cost-guardrail import-usage INPUT [INPUT ...] [--provider auto|openai|anthropic|litellm|codex] [--session-id ID] [--output session.json]
```

`import-usage` 将 OpenAI Responses/Chat usage、Anthropic Claude usage、LiteLLM spend/usage 记录、Codex-style JSONL 工具事件归一化为本项目标准 `Session` JSON。推荐工作流是先导入、存档 normalized JSON，再用 `evaluate` 复用现有预算策略。

可直接复制的示例：

```bash
agent-cost-guardrail import-usage examples/openai-usage.json --provider openai --output reports/openai-session.json
agent-cost-guardrail import-usage examples/claude-usage.json --provider anthropic --output reports/claude-session.json
agent-cost-guardrail import-usage examples/litellm-usage.jsonl --provider litellm --output reports/litellm-session.json
agent-cost-guardrail import-usage examples/codex-usage.jsonl --provider codex --output reports/codex-session.json
```

`--provider auto` 会根据字段尽量识别来源；生产流水线建议显式指定 provider，避免不同供应商字段重名导致误判。

Anthropic 导入会把 `cache_creation_input_tokens` 计入普通 `input_tokens`，把 `cache_read_input_tokens` 计入 `cached_input_tokens`。这样默认不会把缓存写入按较低 cached rate 计算，避免低估成本；如团队价格表有更细的缓存写入费率，建议先在导出阶段拆成团队自己的标准模型名或扩展价格表。

### `validate-config`

```bash
agent-cost-guardrail validate-config --policy policy.json --prices prices.json
```

只校验配置，不读取会话输入。

### `init`

```bash
agent-cost-guardrail init --directory .guardrail --force
```

生成示例 `policy.json` 和 `prices.json`。

## 退出码

| 退出码 | 含义 | CI 建议 |
|---:|---|---|
| `0` | 通过策略 | 继续 |
| `1` | 命中软阈值 | 可继续，但应记录告警 |
| `2` | 命中硬阈值或阻断策略 | 阻断任务 |
| `3` | 输入、配置或价格错误 | 阻断并修复配置 |

## 输入格式

### 会话 JSON

```json
{
  "session_id": "codex-task-001",
  "team": "platform-ai",
  "task": "Implement feature",
  "transcript": ["message 1", "message 2"],
  "usage": [
    {
      "model": "gpt-4.1",
      "input_tokens": 82000,
      "output_tokens": 17500,
      "cached_input_tokens": 12000,
      "reasoning_tokens": 4000,
      "tool_calls": {
        "shell": 28,
        "apply_patch": 6
      }
    }
  ]
}
```

兼容字段别名：

- `prompt_tokens` / `tokens_in` 等价于 `input_tokens`
- `completion_tokens` / `tokens_out` 等价于 `output_tokens`
- `cached_tokens` 等价于 `cached_input_tokens`
- `thinking_tokens` 等价于 `reasoning_tokens`

### JSONL 事件流

```jsonl
{"type":"message","session_id":"agent-jsonl-001","message":"Plan implementation"}
{"type":"usage","model":"claude-sonnet-4","input_tokens":42000,"output_tokens":9000}
{"type":"tool","tool":"shell","message":"Ran tests"}
```

### 文本转录

普通文本会用宽松正则提取 `model: ...`、`input_tokens: ...`、`output_tokens: ...`、`tool: ...` 等字段。文本转录适合兜底审计；生产接入建议使用 JSON 或 JSONL。

## 价格表

价格表单位是“每 1,000,000 token 的价格”，工具调用价格是“每次调用价格”。

```json
{
  "currency": "USD",
  "source": "replace with vendor-approved pricing",
  "updated_at": "2026-06-08",
  "models": {
    "gpt-4.1": {
      "input_per_million": 2.0,
      "output_per_million": 8.0,
      "cached_input_per_million": 0.5,
      "reasoning_per_million": 8.0,
      "tool_call_prices": {
        "web_search": 0.01,
        "*": 0.0
      }
    }
  },
  "aliases": {
    "gpt-4.1-2025-04-14": "gpt-4.1"
  }
}
```

包内 `default_prices.json` 只是示例兜底。模型供应商价格会变化，正式使用时请把团队审核过的价格表提交到自己的仓库，并在 CI 中显式传入 `--prices`。

## 策略配置

```json
{
  "currency": "USD",
  "max_cost": 1.25,
  "soft_limit": 0.8,
  "hard_limit": 1.0,
  "max_input_tokens": 180000,
  "max_output_tokens": 40000,
  "max_total_tokens": 220000,
  "fallback_model": "gpt-4.1-mini",
  "split_task_threshold": 0.9,
  "require_known_prices": true,
  "allow_models": ["gpt-4.1", "gpt-4.1-mini"],
  "deny_models": [],
  "tool_call_limits": {
    "web_search": 20,
    "shell": 80
  },
  "model_overrides": {
    "gpt-4.1": {
      "max_cost": 1.0,
      "soft_limit": 0.75,
      "hard_limit": 1.0,
      "fallback_model": "gpt-4.1-mini"
    }
  }
}
```

策略语义：

- `soft_limit` 和 `hard_limit` 是 `max_cost` 的比例。
- 软阈值返回退出码 `1`，硬阈值返回 `2`。
- `max_*_tokens` 是硬限制。
- `allow_models` 非空时，未列入模型会被阻断。
- `deny_models` 命中即阻断。
- `tool_call_limits` 限制单个工具调用次数。
- `model_overrides` 可为高价模型配置独立预算和降级模型。
- `require_known_prices=true` 时，价格表缺模型会作为错误阻断。

## 报告格式

JSON 报告包含：

- `status`: `pass`、`warn` 或 `block`
- `exit_code`: 建议退出码
- `session`: 会话元信息和转录预览
- `cost`: 总成本、模型成本明细、token 汇总、工具调用汇总、缺失价格
- `policy`: 实际使用的策略
- `decisions`: 命中的策略项，含 `code`、`level`、`message`、`details`
- `recommendations`: 降级模型、拆分任务、减少上下文、补价格表等建议

Markdown 报告适合写入 CI summary 或 PR 评论。JUnit 报告适合上传到测试报告面板：hard decision 会渲染为 failure，soft decision 会写入 `system-out`，通过策略时会输出一个 `policy.pass` testcase。

如果只是写入 GitHub Actions Step Summary，建议使用 `--summary-output` 生成更短的摘要 Markdown，而不是把完整报告塞进 summary：

```bash
agent-cost-guardrail evaluate reports/openai-session.json \
  --policy examples/policy.json \
  --prices examples/prices.json \
  --summary-output "$GITHUB_STEP_SUMMARY" \
  --always-zero
```

## CI / Agent 集成

GitHub Actions 示例：

```yaml
- name: Preflight agent budget
  run: |
    agent-cost-guardrail estimate \
      --model gpt-4.1-mini \
      --input-tokens 12000 \
      --output-tokens 3000 \
      --tool shell=8 \
      --policy .guardrail/policy.json \
      --prices .guardrail/prices.json \
      --format markdown \
      --output guardrail-preflight.md

- name: Evaluate agent cost
  run: |
    agent-cost-guardrail evaluate artifacts/agent-session.jsonl \
      --policy .guardrail/policy.json \
      --prices .guardrail/prices.json \
      --format markdown \
      --output guardrail-report.md \
      --summary-output "$GITHUB_STEP_SUMMARY"
```

供应商原始 usage 归一化后再评估：

```yaml
- name: Normalize OpenAI usage
  run: |
    agent-cost-guardrail import-usage artifacts/openai-usage.json \
      --provider openai \
      --output artifacts/session.normalized.json

- name: Evaluate normalized usage
  run: |
    agent-cost-guardrail evaluate artifacts/session.normalized.json \
      --policy .guardrail/policy.json \
      --prices .guardrail/prices.json \
      --format json \
      --output guardrail-report.json \
      --summary-output "$GITHUB_STEP_SUMMARY"
```

生成 JUnit 报告给 CI 测试面板：

```yaml
- name: Evaluate agent cost as JUnit
  run: |
    agent-cost-guardrail evaluate artifacts/agent-session.jsonl \
      --policy .guardrail/policy.json \
      --prices .guardrail/prices.json \
      --format junit \
      --output guardrail-report.xml
```

如果希望只告警不阻断：

```bash
agent-cost-guardrail evaluate artifacts/agent-session.jsonl \
  --policy .guardrail/policy.json \
  --prices .guardrail/prices.json \
  --always-zero
```

Codex / Claude Code / 自研 Agent 接入建议：

1. 任务开始前用 `estimate` 对预计 token 和工具调用做预检。
2. 在每次任务结束时导出 token 使用量和工具调用账本。
3. 将供应商原始模型名通过 `aliases` 映射到团队价格表中的规范模型。
4. 在 CI 或本地流水线中运行 `evaluate`。
5. 将 JSON 报告存档，Markdown 报告写入日志或 PR 评论。
6. 对退出码 `2` 的任务自动降级、拆分或要求人工确认。

## Python API

```python
from pathlib import Path
from agent_cost_guardrail import evaluate_files

evaluation = evaluate_files(
    [Path("examples/session.json")],
    policy_path=Path("examples/policy.json"),
    prices_path=Path("examples/prices.json"),
)

print(evaluation.status)
print(evaluation.cost.total_cost)
```

直接传入规范化对象：

```python
from agent_cost_guardrail import BudgetPolicy, Session, Usage, evaluate_session

session = Session(
    session_id="local",
    usage=[Usage(model="gpt-4.1-mini", input_tokens=1000, output_tokens=500)],
)
evaluation = evaluate_session(session, policy=BudgetPolicy(max_cost=0.1))
```

## 开发指南

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
python -m agent_cost_guardrail validate-config --policy examples/policy.json --prices examples/prices.json
```

项目结构：

- `src/agent_cost_guardrail/models.py`: dataclass 数据模型
- `src/agent_cost_guardrail/parsers.py`: JSON、JSONL、文本转录解析
- `src/agent_cost_guardrail/importers.py`: OpenAI、Anthropic、LiteLLM、Codex usage 导入适配器
- `src/agent_cost_guardrail/config.py`: 价格表和策略校验
- `src/agent_cost_guardrail/costing.py`: 成本估算
- `src/agent_cost_guardrail/policy.py`: 阈值和退出码
- `src/agent_cost_guardrail/recommendations.py`: 建议引擎
- `src/agent_cost_guardrail/reporting.py`: JSON / Markdown / JUnit 报告
- `src/agent_cost_guardrail/cli.py`: CLI
- `tests/`: 标准库 unittest 测试

## 安全与隐私

- 示例文件不包含真实 token、个人信息或密钥。
- 报告默认只保留转录前 500 字符预览，避免把完整上下文写入 CI 日志。
- 本工具不联网，不拉取供应商实时价格；价格更新应由团队自己的流程完成。

## English

agent-cost-guardrail is a Python 3.9+ CLI and importable API for AI-agent budget enforcement. It reads session transcripts, token/tool-call ledgers, model pricing catalogs, and team budget policies, then reports whether a task is within budget, should warn, should downgrade models, should be split, or must be blocked. Reports are available as JSON, Markdown, or JUnit XML.

### Use Cases

- Audit Codex, Claude Code, or custom agent sessions after a task finishes.
- Block over-budget agent runs in CI.
- Run preflight or dry-run checks before allowing an expensive model to continue.
- Normalize raw OpenAI, Anthropic Claude, LiteLLM, or Codex-style usage exports before evaluating them.
- Merge multiple transcript and ledger files into one machine-readable report.
- Enforce team-wide model allow/deny lists, soft/hard thresholds, tool-call limits, and model-specific overrides.

### Installation

```bash
python -m pip install .
```

Development install:

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
```

Run directly from source:

```bash
PYTHONPATH=src python -m agent_cost_guardrail --help
```

### CLI

Evaluate a session:

```bash
agent-cost-guardrail evaluate examples/session.json \
  --policy examples/policy.json \
  --prices examples/prices.json \
  --format json
```

Write a Markdown report:

```bash
agent-cost-guardrail evaluate examples/session.jsonl \
  --policy examples/policy.json \
  --prices examples/prices.json \
  --format markdown \
  --output guardrail-report.md
```

Preflight an estimated task before starting an expensive agent run:

```bash
agent-cost-guardrail estimate \
  --model gpt-4.1-mini \
  --input-tokens 12000 \
  --output-tokens 3000 \
  --tool shell=8 \
  --policy examples/policy.json \
  --prices examples/prices.json \
  --format markdown
```

Normalize raw provider usage into the standard session JSON:

```bash
agent-cost-guardrail import-usage examples/openai-usage.json \
  --provider openai \
  --output reports/openai-session.json

agent-cost-guardrail evaluate reports/openai-session.json \
  --policy examples/policy.json \
  --prices examples/prices.json
```

Provider examples:

```bash
agent-cost-guardrail import-usage examples/openai-usage.json --provider openai --output reports/openai-session.json
agent-cost-guardrail import-usage examples/claude-usage.json --provider anthropic --output reports/claude-session.json
agent-cost-guardrail import-usage examples/litellm-usage.jsonl --provider litellm --output reports/litellm-session.json
agent-cost-guardrail import-usage examples/codex-usage.jsonl --provider codex --output reports/codex-session.json
```

`--provider auto` detects common shapes, but CI workflows should usually set the provider explicitly so overlapping token field names cannot be misread.

For Anthropic imports, `cache_creation_input_tokens` is counted as regular `input_tokens`, while `cache_read_input_tokens` is counted as `cached_input_tokens`. This conservative mapping avoids pricing cache writes at a cheaper cached-read rate by default. If your team tracks a separate cache-write rate, normalize that in your own export pipeline or extend the price catalog before evaluation.

Write a JUnit XML report:

```bash
agent-cost-guardrail evaluate examples/session.jsonl \
  --policy examples/policy.json \
  --prices examples/prices.json \
  --format junit \
  --output guardrail-report.xml
```

Validate config:

```bash
agent-cost-guardrail validate-config \
  --policy examples/policy.json \
  --prices examples/prices.json
```

Generate starter files:

```bash
agent-cost-guardrail init --directory .guardrail
```

Exit codes:

| Code | Meaning |
|---:|---|
| `0` | Passed |
| `1` | Soft warning |
| `2` | Hard block |
| `3` | Input, pricing, or configuration error |

Use `--always-zero` when a CI job should publish an advisory report without blocking.

### Input Formats

The evaluator accepts JSON, JSONL, and plain text transcripts. JSON supports usage fields such as `input_tokens`, `output_tokens`, `cached_input_tokens`, `reasoning_tokens`, and `tool_calls`. Common aliases are accepted, including `prompt_tokens`, `completion_tokens`, `cached_tokens`, and `thinking_tokens`.

Plain text parsing is intentionally lenient and extracts lines like `model: gpt-4.1-mini`, `input_tokens: 24000`, and `tool: shell`. For production automation, JSON or JSONL is recommended.

### Price Catalog

Prices are expressed per 1,000,000 tokens. Tool-call prices are expressed per call.

```json
{
  "currency": "USD",
  "models": {
    "gpt-4.1": {
      "input_per_million": 2.0,
      "output_per_million": 8.0,
      "cached_input_per_million": 0.5,
      "reasoning_per_million": 8.0,
      "tool_call_prices": {
        "web_search": 0.01,
        "*": 0.0
      }
    }
  },
  "aliases": {
    "gpt-4.1-2025-04-14": "gpt-4.1"
  }
}
```

The bundled default price catalog is only an example fallback. Vendor prices change, so production automation should pass a team-maintained `--prices` file.

### Budget Policy

```json
{
  "currency": "USD",
  "max_cost": 1.25,
  "soft_limit": 0.8,
  "hard_limit": 1.0,
  "max_total_tokens": 220000,
  "fallback_model": "gpt-4.1-mini",
  "split_task_threshold": 0.9,
  "require_known_prices": true,
  "allow_models": ["gpt-4.1", "gpt-4.1-mini"],
  "deny_models": [],
  "tool_call_limits": {
    "web_search": 20,
    "shell": 80
  },
  "model_overrides": {
    "gpt-4.1": {
      "max_cost": 1.0,
      "fallback_model": "gpt-4.1-mini"
    }
  }
}
```

Policy behavior:

- `soft_limit` and `hard_limit` are ratios of `max_cost`.
- Soft warnings return exit code `1`; hard blocks return `2`.
- Token limits are hard limits.
- `allow_models` blocks any model not explicitly listed when the list is non-empty.
- `deny_models` always blocks matching models.
- `tool_call_limits` blocks excessive tool usage.
- `model_overrides` provides per-model budgets and fallback model suggestions.
- `require_known_prices=true` blocks sessions that reference missing price entries.

### Report Format

JSON reports include `status`, `exit_code`, session metadata and transcript preview, cost totals, per-model cost details, policy decisions, and recommendations. Markdown reports contain the same information in a human-readable form suitable for logs or pull request comments. JUnit reports make hard decisions test failures and place soft warnings in `system-out`.

For GitHub Actions Step Summary, use `--summary-output` to write a compact Markdown summary while keeping the full report as an artifact:

```bash
agent-cost-guardrail evaluate reports/openai-session.json \
  --policy examples/policy.json \
  --prices examples/prices.json \
  --format markdown \
  --output reports/full-report.md \
  --summary-output "$GITHUB_STEP_SUMMARY" \
  --always-zero
```

The full transcript is not emitted in reports; only a bounded preview is included to reduce accidental leakage in logs.

### CI and Agent Integration

GitHub Actions:

```yaml
- name: Evaluate agent cost
  run: |
    agent-cost-guardrail evaluate artifacts/agent-session.jsonl \
      --policy .guardrail/policy.json \
      --prices .guardrail/prices.json \
      --format markdown \
      --output guardrail-report.md \
      --summary-output "$GITHUB_STEP_SUMMARY"
```

Normalize vendor usage before evaluating:

```yaml
- name: Normalize OpenAI usage
  run: |
    agent-cost-guardrail import-usage artifacts/openai-usage.json \
      --provider openai \
      --output artifacts/session.normalized.json

- name: Evaluate normalized usage
  run: |
    agent-cost-guardrail evaluate artifacts/session.normalized.json \
      --policy .guardrail/policy.json \
      --prices .guardrail/prices.json \
      --format json \
      --output guardrail-report.json \
      --summary-output "$GITHUB_STEP_SUMMARY"
```

JUnit report for CI dashboards:

```yaml
- name: Evaluate agent cost as JUnit
  run: |
    agent-cost-guardrail evaluate artifacts/agent-session.jsonl \
      --policy .guardrail/policy.json \
      --prices .guardrail/prices.json \
      --format junit \
      --output guardrail-report.xml
```

Recommended integration flow:

1. Run `estimate` before the task when you know the expected model, token budget, and tool-call budget.
2. Export token usage and tool-call ledgers at the end of each agent task.
3. Normalize vendor model names with `aliases`.
4. Convert raw provider usage with `import-usage` when the agent does not already emit the standard session JSON.
5. Run `evaluate` in local automation or CI.
6. Archive the JSON report and publish the Markdown report to logs or PR comments.
7. For exit code `2`, downgrade, split the task, or require human approval.

### Python API

```python
from pathlib import Path
from agent_cost_guardrail import evaluate_session, import_usage_files
from agent_cost_guardrail.config import load_policy, load_price_catalog

session = import_usage_files([Path("examples/openai-usage.json")], provider="openai")
evaluation = evaluate_session(
    session,
    policy=load_policy(Path("examples/policy.json")),
    prices=load_price_catalog(Path("examples/prices.json")),
)

print(evaluation.status)
print(evaluation.cost.total_cost)
```

Direct object API:

```python
from agent_cost_guardrail import BudgetPolicy, Session, Usage, evaluate_session

session = Session(
    session_id="local",
    usage=[Usage(model="gpt-4.1-mini", input_tokens=1000, output_tokens=500)],
)
evaluation = evaluate_session(session, policy=BudgetPolicy(max_cost=0.1))
```

### Development

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
agent-cost-guardrail validate-config --policy examples/policy.json --prices examples/prices.json
```

Main modules:

- `models.py`: dataclass models
- `parsers.py`: JSON, JSONL, and text parsing
- `importers.py`: OpenAI, Anthropic, LiteLLM, and Codex usage import adapters
- `config.py`: policy and price validation
- `costing.py`: cost estimation
- `policy.py`: thresholds and exit codes
- `recommendations.py`: recommendation engine
- `reporting.py`: JSON, Markdown, and JUnit reports
- `cli.py`: command-line interface

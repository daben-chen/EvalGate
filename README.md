# EvalGate

> **AI 时代的统一质量门禁与 Agent 评测平台（FastAPI + Vue 3 + Naive UI + MySQL 8.0 + CI/CD CLI）**

[![CI](https://github.com/daben-chen/EvalGate/actions/workflows/ci.yml/badge.svg)](https://github.com/daben-chen/EvalGate/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Vue 3](https://img.shields.io/badge/Vue%203-Naive%20UI%20%2B%20Tailwind-4FC08D?logo=vuedotjs&logoColor=white)](https://vuejs.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**EvalGate** 致力于解决 AI 应用与现代研发交付中的核心质量痛点：**模型/Prompt 修改全凭人工聊几句上线、缺乏可量化的回归基线与发布红线门禁、安全越权与幻觉退化无法在 CI 阶段自动拦截**。

通过**统一的声明式质量门禁底座**，EvalGate 同时提供 **Web 可视化平台（`evalgate serve`）** 与 **CI/CD 命令行门禁（`evalgate run`）**，一套架构贯通 **AI Agent 评测（v0.1）** 与 **代码变更驱动的接口测试生成与自愈（v0.2）**。

---

## 核心特性（v0.1）

- **声明式评测集与发布红线（YAML）**：集中定义意图识别、Tool Calling 参数校验、结构化 JSON、防幻觉、Prompt 注入安全拦截与 P95 延迟门禁。
- **混合断言体系**：确定性规则断言（`contains` / `not_contains` / `regex` / `json_fields` / `tool_called` / `tool_not_called` / `max_latency_ms` / `injection_blocked`）+ 可选 **LLM-as-a-Judge** 语义打分。
- **基线回归 Diff 与零安全退化阻断**：将健康版本设为 Baseline，新版本自动计算通过率/P95 延迟变化并高亮 `Regressed` / `Fixed` 用例，安全/幻觉类新增任意退化直接返回非零退出码阻断 CI。
- **3 种标准目标接入**：
  - `openai_compatible`：兼容 OpenAI / DeepSeek / 通义千问 / Ollama 等所有标准接口；
  - `http`：兼容任意自定义 HTTP JSON Agent 服务；
  - `python`：直接调用本地 Python 函数或 LangGraph Agent（内置 Demo Agent v1/v2，**无需 API Key 3 秒可体验完整门禁阻断流程**）。
- **现代化全栈平台**：FastAPI + SQLAlchemy 2.0 (MySQL 8.0) + Vue 3 / TypeScript / Naive UI / Tailwind CSS / ECharts，支持一键导出零外部依赖的单文件离线 HTML 报告。

---

## 系统架构

```mermaid
flowchart TB
    WEB["Web 平台 (Vue 3 + Naive UI + ECharts)<br/>质量大盘 / YAML 门禁编辑 / 基线回归 Diff"] --> API["FastAPI REST API (/api/v1)"]
    CLI["CLI & CI/CD (Click + Rich)<br/>evalgate run / diff / serve"] --> CORE
    API --> CORE["统一质量门禁底座<br/>并发调度 · 混合断言 · 红线门禁 · 基线 Diff · HTML 报告"]
    CORE --> A1["v0.1 AI Agent 评测引擎<br/>OpenAI兼容 / HTTP / Python & LangGraph"]
    CORE -.-> A2["v0.2 变更驱动自愈引擎 (Roadmap)<br/>Git Diff & OpenAPI → Pytest 生成 → 执行 → 有界自愈"]
    API --> DB["MySQL 8.0 (SQLAlchemy 2.0)"]
```

---

## 30 秒快速体验（无需 API Key）

### 1. CLI 模式：体验基线通过 → 退化版本触发门禁阻断

```bash
git clone https://github.com/daben-chen/EvalGate.git
cd EvalGate
pip install -e ".[dev]"

# 1) 运行健康基线 v1（门禁 PASS，退出码 0）并保存基线与 HTML 报告
evalgate run examples/agent_eval.yaml \
  --save-json .evalgate/baseline_v1.json \
  --html .evalgate/report_v1.html

# 2) 运行模拟退化版本 v2（安全注入泄露 + 幻觉 + 漏调工具 → 门禁 FAIL，退出码 1）
evalgate run examples/agent_eval.yaml \
  --entrypoint examples.demo_agent:handle_v2_regressed \
  --baseline .evalgate/baseline_v1.json \
  --html .evalgate/report_v2.html
```

### 2. Web 平台模式（FastAPI + Vue 3 + MySQL 8.0）

**方式 A：Docker Compose 一键启动（推荐）**

```bash
docker compose up -d --build
# 打开浏览器访问 http://127.0.0.1:8800 （API 文档：http://127.0.0.1:8800/docs）
```

**方式 B：本地开发启动**

```bash
# 1) 构建 Vue 3 + Naive UI 前端
npm --prefix web install
npm --prefix web run build

# 2) 配置 MySQL 连接（示例）并启动平台
export EVALGATE_DATABASE_URL="mysql+pymysql://root:root@127.0.0.1:3306/evalgate?charset=utf8mb4"
evalgate serve --port 8800
```

---

## 演进路线（Roadmap）

- [x] **v0.1**：统一质量门禁底座、AI Agent 评测引擎（3 种接入 + 9 类断言含 LLM-as-a-Judge）、基线回归 Diff、FastAPI + MySQL 8.0 + Vue 3 (Naive UI + ECharts) 平台、CLI & GitHub Actions CI。
- [ ] **v0.2**：接入「代码变更驱动的接口测试生成 → Pytest 执行 → 失败分流与有界自愈」插件引擎，复用同一套门禁与趋势大盘。
- [ ] **v0.3**：扩展 Playwright 多浏览器 Web UI 回归插件与 MCP 工具调用评测支持。

---

## License

[MIT](LICENSE) © 2026 [Daben Chen](https://github.com/daben-chen)

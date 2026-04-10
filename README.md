# Multi-Agent Orchestrator (Phase 1)

## 1) Conda 环境（已按要求新建，不使用 base/venv）

```bash
conda create -n multi-agent-orch python=3.11 -y
```

## 2) 后端启动

```bash
conda activate multi-agent-orch
cd backend
# 首次可用 requirements.txt 对齐
pip install -r requirements.txt
# 配置 OPENAI_API_KEY
uvicorn --app-dir . app.main:app --reload --port 8000
```

## 3) 前端启动

```bash
cd frontend
npm install
npm run dev
```

默认前端会请求 `http://127.0.0.1:8000`，可通过 `frontend/.env` 覆盖 `VITE_API_BASE_URL`。

## 已实现内容

- FastAPI + SQLModel 数据模型：Agent / Task / Message
- Agent、Task 基础 CRUD
- 顺序 Multi-Agent Runner（基于 langchain-openai）
- WorkflowDefinition + LangGraph DAG Runner
- Vue3 + Vite + TypeScript + Element Plus UI
- 代理管理页（列表 + 新建）
- 工作流测试页（选择 2-3 代理、排序、运行任务）
- 工作流画布页（Vue Flow 拖拽节点、连线、保存 JSON、运行 DAG）
- 任务消息轮询观测（聊天气泡，含 token / latency / call metadata）

## 第二阶段接口

- `GET/POST/PUT/DELETE /workflows`
- `POST /workflows/{workflow_id}/run`
- `Message` 已扩展 `input_tokens`、`output_tokens`、`latency_ms`、`call_metadata`

## 第三阶段接口

- `GET /approvals/pending`
- `GET /approvals/{approval_id}`
- `POST /approvals/{approval_id}/decision`
- `GET /tasks/{task_id}/trace`
- 支持 Workflow 画布中的 `approval` 节点，流程会在该节点处暂停并等待人工审批

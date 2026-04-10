# Backend (FastAPI)

## Run

```bash
conda activate multi-agent-orch
cd backend
uvicorn app.main:app --reload --port 8000
```

## API

- `GET /health`
- `CRUD /agents`
- `CRUD /tasks`
- `GET /tasks/{task_id}/messages`
- `POST /tasks/{task_id}/run`

Set `OPENAI_API_KEY` before running task orchestration.

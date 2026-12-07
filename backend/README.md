# QA System Backend

FastAPI 后端：模型路由、Token 计量、本体管理、NL2SQL、图表渲染。

## 开发

```bash
uv sync --extra dev
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000

# 测试（⚠️ 只跑定向用例；全量 unit 套件在本地会挂死，CI 侧有分片机制）
uv run pytest app/tests/unit/test_<你的文件>.py -v --cov=app --cov-fail-under=80
```

详见上层 `../README.md` 与 `../Harness/wiki/`。

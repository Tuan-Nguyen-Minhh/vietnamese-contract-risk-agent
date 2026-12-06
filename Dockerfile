FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src/ src/
COPY samples/ samples/
COPY rules/ rules/
COPY config/llm.example.yaml config/llm.example.yaml
# Kho luật nằm trong Postgres (`HybridLawStore`): image không chứa `laws/` hay kho
# luật giả (spec kho luật mục 14), nên image bắt buộc có `DATABASE_URL`.
COPY tests/fixtures/rules/ tests/fixtures/rules/
COPY tests/fixtures/checklists/ tests/fixtures/checklists/
COPY alembic.ini ./
COPY migrations/ migrations/

# Không có config/llm.yaml trong image; dùng bản mẫu (khóa lấy từ biến môi trường).
ENV LLM_CONFIG_PATH=config/llm.example.yaml

# Chạy migration khi có DATABASE_URL (image bắt buộc có biến này, xem ghi chú kho luật ở trên).
CMD ["sh", "-c", "if [ -n \"$DATABASE_URL\" ]; then alembic upgrade head; fi && exec uvicorn src.api.app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]

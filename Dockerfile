FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src/ src/
# Đóng gói dữ liệu tĩnh chạy thật của agent (`samples/`, `rules/`, `checklists/`);
# không đưa `tests/fixtures/` vào image sản xuất. Kho luật nằm trong Postgres
# (`HybridLawStore`), nên image không chứa `laws/` hay kho luật giả (spec kho luật
# mục 14) và bắt buộc có `DATABASE_URL`.
COPY samples/ samples/
COPY rules/ rules/
COPY checklists/ checklists/
COPY config/llm.example.yaml config/llm.example.yaml
COPY alembic.ini ./
COPY migrations/ migrations/

# Không có config/llm.yaml trong image; dùng bản mẫu (khóa lấy từ biến môi trường).
# Đặt RULES_PATH và CHECKLISTS_PATH trỏ vào thư mục thật để nạp YamlRulesEngine /
# YamlChecklists thay vì mặc định fixture giả trong Settings (dùng cho unit test).
ENV LLM_CONFIG_PATH=config/llm.example.yaml
ENV RULES_PATH=rules CHECKLISTS_PATH=checklists

# Thiếu DATABASE_URL thì dừng ngay tại đây với thông báo rõ ràng thay vì crash lúc
# import (image không có kho luật giả để chạy dự phòng, xem ghi chú ở trên); có
# DATABASE_URL thì chạy migration rồi khởi động API như cũ.
CMD ["sh", "-c", "if [ -z \"$DATABASE_URL\" ]; then echo \"ERROR: DATABASE_URL is required: the law store runs on Postgres and this image contains no fixture law store\" >&2; exit 1; fi; alembic upgrade head && exec uvicorn src.api.app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]

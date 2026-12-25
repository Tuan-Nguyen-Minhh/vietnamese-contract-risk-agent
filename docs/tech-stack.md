# Công nghệ sử dụng

Ngày: 2026-12-04 (cập nhật: 2026-12-25)
Trạng thái: bản nháp, chờ duyệt. Tổng hợp từ các spec và plan đã có; không đưa ra quyết định mới.

Tài liệu này liệt kê công nghệ theo từng phần của hệ thống và theo từng bước B1–B5 của agent. Mỗi dòng trỏ tới spec hoặc plan quyết định nó. Khi tài liệu này khác nguồn, **nguồn đúng**; sửa tài liệu này cho khớp. Sơ đồ khối và các luồng: [`architecture.md`](architecture.md).

## 1. Cách đọc

**Cột Trạng thái**

| Giá trị | Nghĩa |
|---|---|
| Đã chốt | Nằm trong spec đã duyệt (kể cả các mục spec ghi "Claude đề xuất", vì cả spec đã được duyệt) |
| Theo plan | Thư viện cụ thể do plan triển khai chọn để thực hiện một quyết định của spec. Đổi được khi triển khai nếu ghi lại trong plan |
| Chưa chốt | Chưa có quyết định. Không tự chọn: hỏi người dùng hoặc đưa vào spec ghi ở cột Nguồn (`CLAUDE.md` mục 5) |

**Viết tắt nguồn**

| Viết tắt | Tài liệu |
|---|---|
| Spec FE | [`2026-12-03-frontend-chat-design.md`](superpowers/specs/2026-12-03-frontend-chat-design.md) |
| Plan FE | [`2026-12-03-frontend-chat.md`](superpowers/plans/2026-12-03-frontend-chat.md) |
| Spec Agent | [`2026-12-03-agent-design.md`](superpowers/specs/2026-12-03-agent-design.md) |
| Plan Agent | [`2026-12-03-agent.md`](superpowers/plans/2026-12-03-agent.md) |
| Spec BE | [`2026-12-04-backend-design.md`](superpowers/specs/2026-12-04-backend-design.md) |
| Plan BE | [`2026-12-04-backend.md`](superpowers/plans/2026-12-04-backend.md) |
| Spec KL | [`2026-12-04-law-retrieval-design.md`](superpowers/specs/2026-12-04-law-retrieval-design.md) (kho luật và retrieval) |
| Spec Quy tắc | [`2026-12-04-rules-design.md`](superpowers/specs/2026-12-04-rules-design.md) (quy tắc cứng và checklist) |
| Spec Eval | [`2026-12-04-eval-design.md`](superpowers/specs/2026-12-04-eval-design.md) |
| Plan Eval | [`2026-12-04-eval.md`](superpowers/plans/2026-12-04-eval.md) |
| Phiếu kiểm Langfuse | [`eval/frames-review.md`](eval/frames-review.md) (Task 11 plan eval, đã duyệt 2026-12-09) |
| README | [`README.md`](../README.md) |

Số sau tên tài liệu là số mục, ví dụ "Spec Agent §10" là mục 10 của spec agent.

## 2. Tóm tắt một dòng

| Phần | Công nghệ chính | Trạng thái |
|---|---|---|
| Frontend | Vite, React 19, TypeScript strict, Tailwind v4, shadcn/ui, TanStack Query, Zustand | Đã chốt |
| API | FastAPI, uvicorn 1 worker, SSE qua `fetch` stream | Đã chốt |
| Agent | Python 3.12 asyncio, vòng lặp tự viết, tool khai báo bằng Pydantic | Đã chốt |
| LLM | Adapter API tương thích OpenAI, định tuyến nhiều provider free (Groq, Z.ai, Gemini, OpenRouter, Cohere) | Đã chốt |
| Retrieval | Cloudflare Workers AI `bge-m3` + pgvector (HNSW trên `law_chunks.embedding`, cập nhật 2026-12-16) trên Neon, BM25 trong Python, gộp RRF, lọc theo ngày hiệu lực | Đã chốt |
| Quy tắc | YAML trong `rules/`, `checklists/`; engine Python thuần, code trích dữ kiện, LLM chỉ ra đoạn khi code không tìm thấy | Đã chốt |
| Eval | Bộ chạy Python tự viết `src/evals/`, chấm code + LLM giám khảo; Langfuse Cloud xem trace và kết quả | Đã chốt |
| Lưu trữ | Postgres free bên ngoài, SQLAlchemy 2 async, Alembic | Đã chốt |
| Triển khai | Docker, nền tảng free có ngủ máy; frontend host tĩnh | Đã chốt; host cụ thể chưa |

## 3. Theo từng phần

### 3.1. Frontend (`frontend/`)

| Mục | Công nghệ | Trạng thái | Nguồn |
|---|---|---|---|
| Build, dev server | Vite | Đã chốt | Spec FE §4, §6.1 |
| UI | React 19 | Đã chốt | Spec FE §6.1 |
| Ngôn ngữ | TypeScript `strict` | Đã chốt | Spec FE §6.1 |
| CSS | Tailwind CSS v4; màu qua CSS variable trong `@theme` | Đã chốt | Spec FE §5.4, §6.1; Plan FE Task 1 |
| Component | shadcn/ui (Radix) | Đã chốt | Spec FE §6.1 |
| Dữ liệu REST | TanStack Query | Đã chốt | Spec FE §6.1 |
| Trạng thái stream | Zustand + reducer thuần (`run-reducer.ts`) | Đã chốt | Spec FE §6.1; Plan FE |
| Định tuyến | React Router | Đã chốt | Spec FE §6.1 |
| Đọc SSE | `fetch` + `ReadableStream` (không `EventSource`, vì lượt chạy bắt đầu bằng `POST`) | Đã chốt | Spec FE §6.1 |
| Kiểu sự kiện | Discriminated union trong `src/lib/events.ts` | Đã chốt | Spec FE §6.2; `CLAUDE.md` §9 |
| Font | Be Vietnam Pro (giao diện), Lora (câu trả lời, tiêu đề báo cáo); không fallback Georgia | Đã chốt | Spec FE §5.4; `CLAUDE.md` §8 |
| Test | Vitest, Testing Library, jsdom | Đã chốt | Spec FE §6.1; Plan FE |
| Mock API | MSW 3 phát lại `src/mocks/fixtures/*.jsonl` | Đã chốt | Spec FE §6.1; Plan FE Task 4 |
| Lint, format | ESLint, Prettier | Đã chốt | Spec FE §6.2 |
| Hiển thị Markdown câu trả lời | `react-markdown` (`src/features/chat/AgentMessage.tsx`) | Theo plan | Spec FE §7; `frontend/package.json` |
| i18n | Không dùng; chuỗi tiếng Việt viết thẳng | Đã chốt | Spec FE §6.2 |

### 3.2. API và lượt chạy (`src/api/`, `src/runs/`, `src/quota/`, `src/jobs/`)

| Mục | Công nghệ | Trạng thái | Nguồn |
|---|---|---|---|
| Web framework | FastAPI | Đã chốt | Spec BE §5; `CLAUDE.md` §9 |
| Server | uvicorn, `--workers 1` (bắt buộc vì `Broadcaster` trong bộ nhớ) | Đã chốt | Spec BE §5 |
| Cấu hình | Biến môi trường; pydantic-settings | Đã chốt; thư viện theo plan | Spec BE §12; Plan BE |
| Upload multipart | python-multipart; kiểm magic bytes, không tin đuôi file | Theo plan | Spec BE §7.2, §17; Plan BE Task 5 |
| Đếm trang PDF | pypdf | Theo plan | Plan BE Task 5 |
| SSE | `StreamingResponse` `text/event-stream`, `id` = `seq`, `: ping` mỗi 15 giây | Đã chốt | Spec BE §8.3; Plan BE |
| Chạy lượt chạy | `asyncio.Task` qua `RunManager`; `Broadcaster` dùng `asyncio.Queue` (tối đa 1000) | Đã chốt | Spec BE §4, §8.2 |
| Danh tính | UUIDv4 trong `localStorage`, header `X-Client-Id`, server lưu SHA-256 | Đã chốt | Spec BE §6 |
| Quota | Bảng `quota_usage`, `INSERT ... ON CONFLICT DO UPDATE`; IP lưu HMAC-SHA256 | Đã chốt | Spec BE §9 |
| Log | JSON có cấu trúc qua middleware riêng; tắt `uvicorn.access` | Đã chốt | Spec BE §14 |
| Dọn dữ liệu | Task trong tiến trình, khi khởi động và mỗi 60 phút (không cron ngoài) | Đã chốt | Spec BE §11 |

### 3.3. Agent (`src/agent/`, `src/tools/`, `src/prompts/`, `src/guardrails/`, `src/report/`)

| Mục | Công nghệ | Trạng thái | Nguồn |
|---|---|---|---|
| Ngôn ngữ | Python 3.12, `asyncio` | Đã chốt | Spec Agent §17; `CLAUDE.md` §9 |
| Vòng lặp | Tự viết, không dùng framework agent; cách lai (code giữ B1→B5, LLM tool use trong B3, B4) | Đã chốt | Spec Agent §4, §5 |
| Kiểu dữ liệu, schema | Pydantic v2 | Đã chốt | Spec Agent §9.2, §13 |
| Tool | Hàm async thuần + `ToolSpec` registry; JSON schema cho LLM sinh từ model Pydantic | Đã chốt | Spec Agent §9.2 |
| Prompt | Markdown có frontmatter `version`, thân Jinja2 (`StrictUndefined`); file khóa hash `versions.lock` | Đã chốt | Spec Agent §11; Plan Agent |
| Đọc file cấu hình | PyYAML | Theo plan | Plan Agent |
| Đọc `.docx` | python-docx (đoạn văn rồi bảng, theo thứ tự) | Theo plan | Plan Agent Task 7 |
| Đọc `.pdf` có lớp chữ | pypdf | Theo plan | Plan Agent Task 7 |
| OCR PDF scan | Tesseract `vie` hoặc VietOCR. Tạm thời: PDF dưới 20 ký tự/trang trả lỗi `scanned_pdf` | Chưa chốt | Spec Agent §19; Plan Agent Task 7; `CLAUDE.md` H4 |
| Chuẩn hóa Unicode | NFC (`unicodedata`) ngay khi đọc | Đã chốt | Spec Agent §3; `CLAUDE.md` §8 |
| Mã miền | Một nguồn `rules/codes.yaml` (loại hợp đồng, chủ đề điều khoản) | Theo plan | Plan Agent Task 1 |
| Báo cáo | `Report` Pydantic + bản Markdown theo mẫu README §3 | Đã chốt | Spec Agent §13 |
| Xuất HTML/PDF | — | Chưa chốt | Spec Agent §2; `CLAUDE.md` H10 |
| CLI | `python -m src.agent.cli run ...`, in sự kiện JSONL; đọc `.env` bằng python-dotenv | Đã chốt; dotenv theo plan | Spec Agent §6.3; Plan Agent |
| Tracing | JSONL qua `TraceSink`; backend cài `PostgresTraceSink` | Đã chốt | Spec Agent §15; Spec BE §14 |
| Exporter tracing ngoài | `LangfuseTraceSink` qua `CompositeTraceSink`, Python SDK `langfuse>=5.3.0` (`pyproject.toml`, API v5 qua `SdkLangfuse`); Langfuse Cloud gói Hobby (50k billable units/tháng, giữ dữ liệu 30 ngày, vùng EU `https://cloud.langfuse.com`, không có chia sẻ link công khai); mặc định chỉ metadata, chế độ nội dung chỉ cho eval | Đã chốt (đã kiểm Task 11, 2026-12-09) | Spec Eval §9; Phiếu kiểm Langfuse |

### 3.4. LLM (`src/llm/`)

| Mục | Công nghệ | Trạng thái | Nguồn |
|---|---|---|---|
| Giao thức | API tương thích OpenAI Chat Completions | Đã chốt | Spec Agent §10 |
| Client | SDK `openai` (`AsyncOpenAI` với `base_url` từng provider), `httpx` | Theo plan | Plan Agent Task 10 |
| JSON có cấu trúc | `response_format` hoặc tool khi provider hỗ trợ; validate Pydantic; sửa đúng 1 lần | Đã chốt | Spec Agent §10 |
| Định tuyến | Theo `purpose` (`b1.metadata`, `b2.plan`, `b3.extract`, `b3.loop`, `b4.loop`, `b5.critique`, `qa.loop`) trong `config/llm.yaml` | Đã chốt | Spec Agent §10 |
| Chuyển provider | 429, 5xx, quá thời gian: thử lại 2 lần có backoff rồi chuyển provider kế tiếp | Đã chốt | Spec Agent §10 |
| Giới hạn tốc độ | RPM/RPD phía client qua `UsageStore`; backend cài bản Postgres (`llm_usage`) | Đã chốt | Spec Agent §10; Spec BE §9 |
| Chặn dữ liệu upload | Cờ `trains_on_data` từng provider; `allow_training_providers_for_upload` mặc định `false` | Đã chốt | Spec Agent §10; Spec BE §13 |
| Danh sách provider và cờ của từng provider | Groq, Z.ai, Gemini, OpenRouter, Cohere trial; chỉ Groq `trains_on_data: false`; `config/llm.example.yaml` | Đã chốt (2026-12-06) | `CLAUDE.md` H1 |
| Model nội bộ | Để ngỏ qua interface adapter, chưa làm | Chưa chốt | Spec Agent §2, §10 |
| Test | `FakeLLM` theo kịch bản `purpose`; `httpx.MockTransport` cho adapter | Đã chốt; MockTransport theo plan | Spec Agent §16; Plan Agent |

### 3.5. Kho luật và retrieval (`laws/`, `src/retrieval/`, `scripts/`)

| Mục | Công nghệ | Trạng thái | Nguồn |
|---|---|---|---|
| Đơn vị lưu | Theo **điều**, có số hiệu, số điều, nguyên văn, `effective_from`, `effective_to` | Đã chốt | `CLAUDE.md` H5; README §4 |
| Interface | `LawStore.search`, `LawStore.get`, chỉ trả bản có hiệu lực tại `on_date` | Đã chốt | Spec Agent §9.3 |
| Bản tạm | `InMemoryLawStore` với luật giả ghi rõ là giả (`01/2026/TEST`) | Đã chốt | Spec Agent §9.3; Spec BE §15.1 |
| Cách tìm | BM25 + cosine, gộp bằng Reciprocal Rank Fusion (k = 60), gộp đoạn về điều; `prefer_laws` cộng điểm | Đã chốt | Spec KL §9.2 |
| Nguồn văn bản | vbpl.vn, chinhphu.vn, congbao.chinhphu.vn | Đã chốt | README §7 |
| Phạm vi kho | Đủ 18 luật và nghị định trong README §4, nạp ngay, không chia đợt; luật sửa đổi chưa xác nhận số hiệu không nạp | Đã chốt | Spec KL §2, §2.1 |
| Định dạng file `laws/` | YAML: `sources.yaml`, `raw/` (HTML gốc), `parsed/` (sinh tự động), `effective/` (hiệu lực: nháp từ chú thích văn bản hợp nhất + sửa tay, người dùng duyệt ngoại lệ); YAML là nguồn sự thật | Đã chốt | Spec KL §5, §6 |
| Quy trình nạp | `scripts/laws/`: `fetch` → `parse` (selectolax, đọc cả chú thích sửa đổi) → `validate` → `review_sheet` → người dùng duyệt → `sync_db` (chỉ văn bản đã duyệt); làm theo từng văn bản | Đã chốt | Spec KL §7 |
| Đơn vị index | Mỗi khoản một đoạn, trả kết quả theo điều | Đã chốt | Spec KL §8.1 |
| Embedding | Cloudflare Workers AI `@cf/baai/bge-m3` qua endpoint tương thích OpenAI; `trains_on_data: false` | Đã chốt | Spec KL §4, §9.1 |
| Vector store | pgvector 0.8.7 trên Neon (chung DB backend; đủ 18/18 văn bản, 9.398 đoạn đồng bộ 73 MB); index HNSW `ix_law_chunks_embedding_hnsw` (migration 0003), `hnsw.iterative_scan = 'strict_order'`, `hnsw.ef_search = 60` gộp một câu `SELECT set_config(...)`; `pool_pre_ping = False`, `pool_recycle = 240` (tối ưu 2026-12-20) | Đã chốt | Spec KL §8.2, §8.4; `CLAUDE.md` H5 |
| BM25 | Tự viết trong Python, posting lưu bằng `array`, dựng trong RAM khi khởi động (đo thực tế 0,72 giây, working set tiến trình ~228 MB trên 9.398 đoạn, dưới ngân sách 512 MB); Neon không dùng `pg_search` | Đã chốt | Spec KL §8.3, §16 |
| Tách từ tiếng Việt cho BM25 | `syllable_bigram@1` (đã so bằng recall@k với `pyvi` và `underthesea` trên 149 câu ngày 2026-12-17; chênh hybrid recall@10 dưới 0,02 nên không thêm thư viện ngoài lúc chạy) | Đã chốt (2026-12-17) | Spec KL §8.3, §16; `CLAUDE.md` H5 |
| Đồng bộ | `sync_db.py` chỉ embed đoạn mới hoặc đổi chữ (`content_hash`); cập nhật nóng qua `corpus_hash` | Đã chốt | Spec KL §8.5, §9 |
| Hạ chế độ | Embedding lỗi hoặc hết quota thì chỉ dùng BM25 | Đã chốt | Spec KL §9.3 |
| Reranker | Chưa dùng; thêm khi recall@k cho thấy cần | Đã chốt | Spec KL §2 |
| Đo chất lượng retrieval | `evals/retrieval/queries.yaml` có 165 câu `reviewed` (10 `must_not`, 23 `cross_doc`, 59 `contract_type`); recall@5/10, MRR theo chế độ và theo văn bản (`evals/results/retrieval-2026-12-20.json`: `must_not` = 0, hybrid recall@10 = 0,932 với `--use-prefer-laws`) | Đã chốt | Spec KL §11; `CLAUDE.md` §2 |

### 3.6. Quy tắc và checklist (`rules/`, `checklists/`, `src/rules_engine/`)

| Mục | Công nghệ | Trạng thái | Nguồn |
|---|---|---|---|
| Định dạng quy tắc | YAML một quy tắc một file, có `facts`, `params`, `condition`, `tests`; đã duyệt đủ 9 quy tắc đợt 1–2 (`6 illegal`, `3 unfavorable`), `validate.py --strict` 0 lỗi | Đã chốt (xong đợt 1–2, 2026-12-21) | Spec Quy tắc §8; `CLAUDE.md` H6 |
| Interface | `RulesEngine.prepare_facts`, `accept_llm_facts`, `run(..., facts)`; `Checklists.get` | Đã chốt | Spec Agent §9.3; Spec Quy tắc §13 |
| Bản tạm | `StubRulesEngine`, `StubChecklists` đọc từ `tests/fixtures/` | Đã chốt | Spec Agent §9.3 |
| Trích dữ kiện | Bộ trích theo `kind` (`percent`, `money`, `duration`, `amount_pair`, `phrase`) lọc theo nhãn chủ đề; LLM `b3.extract` chỉ ra đoạn khi code không tìm thấy, code đọc lại con số | Đã chốt | Spec Quy tắc §7 |
| `condition` | Cú pháp con của biểu thức Python, phân tích bằng `ast` với danh sách trắng node, không `eval` | Đã chốt | Spec Quy tắc §8.3 |
| Kiểm tra | `validate.py` chạy trong pytest; `--strict` trước khi deploy | Đã chốt | Spec Quy tắc §9 |
| Định dạng `checklists/` | YAML mỗi loại hợp đồng một file; đã duyệt 3 checklist đợt 1–2 (`mua_ban_hang_hoa`, `dich_vu`, `lao_dong`) | Đã chốt (2026-12-21) | Spec Quy tắc §11; `CLAUDE.md` H6 |
| Phân tích số và phần trăm kiểu Việt (`5.310.000 đ`, `7,5%`, chữ) | `vn_numbers.py` tự viết, test từng dạng | Đã chốt | Spec Quy tắc §7.2 |

### 3.7. Eval (`evals/`, `src/evals/`, `scripts/eval/`)

| Mục | Công nghệ | Trạng thái | Nguồn |
|---|---|---|---|
| Đường chạy | CLI của agent, ra JSONL; không đi qua API | Đã chốt | Spec Agent §6.3 |
| Dữ liệu cho chỉ số trích dẫn sai | Quyết định của guardrail ghi trong trace | Đã chốt | Spec Agent §15 |
| Ghi version | Trace và kết quả eval ghi `{prompt_id: version}` | Đã chốt | Spec Agent §11 |
| Định dạng dataset, gán nhãn | `contract.txt` + `manifest.yaml` (Pydantic) mỗi hợp đồng; cả 6 loại dùng khung LLM (`llm_frame`, duyệt 2026-12-09), cài lỗi theo `coverage.yaml`, tách `dev`/`holdout`; đã đủ 24 hợp đồng (`mb/ld/dv/tm/tt/vay`, `clean-01..03`, `rb-01..03`) với 89/89 nhãn `reviewed` (`evals validate` 0 lỗi) | Đã chốt | Spec Eval §4; Phiếu kiểm Langfuse |
| Chỉ số | Recall, precision theo nhóm L1–L5, B1–B5; precision Sai luật; báo nhầm trên bản sạch; trước/sau B5; trích dẫn từ trace guardrail; vận hành; 3 lần mỗi hợp đồng | Đã chốt | Spec Eval §7 |
| Cách chấm | Khớp bằng code theo `anchor` + `category` + `group` (+ bên); LLM giám khảo thang 1–3 cho giải thích và đề xuất, khác họ model, được dùng model trả phí (chạy free `gemini`/`groq` trước), hiệu chỉnh bằng Cohen's kappa | Đã chốt | Spec Eval §7, §8; Phiếu kiểm Langfuse |
| Tracing & điểm eval (Langfuse) | Python SDK `langfuse>=5.3.0` (`pyproject.toml`, API v5 qua `SdkLangfuse` trong `src/llm/langfuse_client.py`); Langfuse Cloud gói Hobby: 50k billable units/tháng, giữ dữ liệu 30 ngày, vùng EU (`https://cloud.langfuse.com`), không có tính năng chia sẻ link công khai (kiểm 2026-12-09) | Đã chốt | Spec Eval §9; Plan Eval Task 11, Task 15 Step 5; Phiếu kiểm Langfuse |
| Công cụ, CI, nơi lưu baseline | CLI `src.evals.cli`; chạy tay, CI chỉ `validate` + unit test; tóm tắt commit trong `evals/results/`, `runs/` không commit; baseline do người dùng chốt, bảng trong README (chưa có baseline — chờ chạy Task 15 Step 1) | Đã chốt | Spec Eval §6, §10; Plan Eval Task 15 |

### 3.8. Lưu trữ (`src/storage/`)

| Mục | Công nghệ | Trạng thái | Nguồn |
|---|---|---|---|
| CSDL | Postgres free bên ngoài (`DATABASE_URL`); Neon là nền tảng tham chiếu, không phụ thuộc riêng | Đã chốt | Spec BE §3, §10 |
| ORM, driver | SQLAlchemy 2 async + `asyncpg` | Đã chốt | Spec BE §10 |
| Migration | Alembic, chạy `alembic upgrade head` khi container khởi động | Đã chốt | Spec BE §10 |
| Pooler | `statement_cache_size=0` để an toàn với PgBouncer chế độ transaction | Theo plan | Spec BE §10, §17; Plan BE Task 4 |
| File upload | `bytea` trong bảng `session_sources` (không kho file riêng) | Đã chốt | Spec BE §10 |
| Xóa | `ON DELETE CASCADE` theo `sessions.id` | Đã chốt | Spec BE §10 |
| Test | `Store` Protocol + `InMemoryStore`; test Postgres khi có `TEST_DATABASE_URL` | Đã chốt | Spec BE §10 |

### 3.9. Triển khai

| Mục | Công nghệ | Trạng thái | Nguồn |
|---|---|---|---|
| Đóng gói backend | Docker, `python:3.12-slim`, `uv sync --frozen --no-dev` | Đã chốt; image gốc theo plan | Spec BE §12; Plan BE Task 9 |
| Nền tảng backend | Web service free có ngủ máy, đánh thức khi có người vào (Render là tham chiếu) | Đã chốt (kiểu nền tảng) | Spec BE §3, §4 |
| Nền tảng cụ thể backend | — | Chưa chốt (người triển khai chọn) | Spec BE §17 |
| Frontend | Host tĩnh có fallback SPA về `index.html` (`frontend/vercel.json`, `frontend/public/_redirects`); `VITE_API_BASE` | Đã chốt (yêu cầu) | Spec BE §12 |
| Host cụ thể frontend | — | Chưa chốt (người triển khai chọn) | Spec BE §17 |
| Giữ máy thức | Script ping là tùy chọn vận hành, không nằm trong code | Đã chốt | Spec BE §12 |
| Bí mật | `.env` (đã ignore); commit `.env.example`, `config/llm.example.yaml` với giá trị giả | Đã chốt | `CLAUDE.md` §7; Plan Agent |

### 3.10. Công cụ phát triển chung

| Mục | Công nghệ | Trạng thái | Nguồn |
|---|---|---|---|
| Quản lý gói Python | `uv` | Đã chốt | `CLAUDE.md` §9 |
| Test Python | `pytest`, `pytest-asyncio`; `httpx` `ASGITransport` cho API | Đã chốt; ASGITransport theo plan | `CLAUDE.md` §9; Plan BE |
| Lint, type check Python | `ruff`, `mypy --strict` | Đã chốt | `CLAUDE.md` §9 |
| Quản lý gói frontend | `npm` | Theo plan | Plan FE |
| Commit | Conventional Commits, message tiếng Anh | Đã chốt | `CLAUDE.md` §13 |
| Dòng mới | `.gitattributes` cho `.jsonl` và file so khớp nguyên văn | Theo plan | `CLAUDE.md` §8; Plan Agent Task 1 |

## 4. Theo từng bước của agent

`B1`–`B5` ở đây là **bước** (`AgentStep`), không phải nhóm Bất lợi (`UnfavorableGroup`).

| Bước | Phần code: công nghệ | Phần LLM: `purpose`, cách gọi | Tool | Guardrail chính | Nguồn |
|---|---|---|---|---|---|
| **B1** Hiểu hợp đồng | python-docx, pypdf, `unicodedata` NFC; tách điều khoản bằng Python thuần, không LLM; đặt giả định bằng code | `b1.metadata`: 1 lời gọi, JSON, không tool; nhãn chủ đề lấy từ `rules/codes.yaml` | `read_contract`, `segment_clauses`, `extract_metadata` | NFC; bọc `<contract_data>`; thay chuỗi giống thẻ; OCR chưa có thì báo lỗi rõ | Spec Agent §7.1, §11; Plan Agent Task 7, 13 |
| **B2** Lập kế hoạch | Lọc theo `signed_date` nằm trong `LawStore` (không vượt qua được); quy tắc, checklist lọc theo loại hợp đồng | `b2.plan`: 1 lời gọi, JSON, không tool; kiểm `clause_ids` tồn tại, cắt `plan_max_items` | — | `reason` của LLM không vào `summary` sự kiện | Spec Agent §7.2 |
| **B3** Sai luật | `RulesEngine` cho L1 (code trích dữ kiện, `b3.extract` khi code không tìm thấy, Spec Quy tắc §7); `search_law` tìm sẵn top-k (BM25 + pgvector, Spec KL §9) | `b3.extract`: 0–1 lời gọi, JSON, không tool; `b3.loop`: vòng lặp tool use theo lô 3 mục, tối đa 6 vòng, 10 tool call | `run_rules`, `search_law`, `get_article` | Chỉ 2 tool chỉ đọc cho LLM; validate tham số Pydantic; LLM không tạo L1; `Budget` | Spec Agent §7.3, §9, §14 |
| **B4** Bất lợi | `Checklists` so với nhãn chủ đề; `RulesEngine` nhóm Bất lợi | `b4.loop`: như B3; bắt buộc `disadvantaged_parties` | `get_checklist`, `run_rules`, `search_law`, `get_article` | Như B3; một vòng lặp cho mọi bên | Spec Agent §7.4 |
| **B5** Tự kiểm chứng | 6 kiểm tra bằng code (schema, trích dẫn nguyên văn, căn cứ qua nhật ký `get_article` và hiệu lực, bên có thật, trùng lặp); `write_report` dựng `Report` Pydantic + Markdown | `b5.critique`: phản biện theo lô 5 finding Sai luật do LLM tạo | `get_article`, `write_report` | Phần code luôn chạy kể cả khi hết ngân sách; dòng miễn trừ trách nhiệm | Spec Agent §7.5, §13 |
| **QA** Hỏi tiếp | Đối chiếu trích dẫn mẫu `[Điều <số> <số hiệu>]` với nhật ký `get_article` | `qa.loop`: vòng lặp tool use, stream qua `message_delta` | `search_law`, `get_article` | Trích dẫn chưa kiểm chứng thì thêm dòng lưu ý; dòng miễn trừ trách nhiệm | Spec Agent §8 |

Mọi bước: lời gọi LLM đi qua `LLMClient` (định tuyến, chuyển provider, đếm token, chặn `trains_on_data`); sự kiện phát qua `EventSink`; trace ghi qua `TraceSink` không có nội dung hợp đồng. Ngân sách chung: 40 lời gọi LLM, 360 giây mỗi lượt (Spec Agent §14).

## 5. Phần chưa chốt, gom theo nơi quyết định

| Nơi quyết định | Câu hỏi |
|---|---|
| Spec Kho luật §16 | Số hiệu và nội dung luật sửa đổi Luật Thương mại, Bộ luật Lao động (thay override cắt cả văn bản khi có); điều khoản chuyển tiếp trần 8%; theo dõi Luật Đất đai (sửa đổi) |
| Spec Quy tắc §16 | Chuyển tiếp trần 8%; phạt theo ngày, phạt bằng số tiền (nếu mở rộng sau đợt 2) |
| Spec Eval §16 | Provider trả phí thật cho `eval.judge` (hiện chạy free `gemini`/`groq` trước); hiệu chỉnh giám khảo và ngưỡng kappa (Task 14); chạy và chốt baseline (Task 15 Step 1) |
| Spec Agent §19 | OCR (Tesseract `vie` hay VietOCR) và cách cài trên Windows và server; giới hạn `tpm` cho rate limiter |
| Chưa có spec | Xuất báo cáo HTML/PDF; model nội bộ |
| Người triển khai | Host backend và frontend cụ thể |

## 6. Bảo trì tài liệu này

- Một spec được duyệt hoặc một plan đổi thư viện: sửa dòng tương ứng ở đây trong cùng thay đổi, đổi Trạng thái và cột Nguồn.
- Một dòng "Chưa chốt" được quyết định: chuyển sang "Đã chốt", link tới spec mới. Đồng bộ với `CLAUDE.md` mục 5.
- Chỉ ghi tên công nghệ và lý do ngắn nhất cần để hiểu. Lý do đầy đủ và các phương án đã loại nằm trong spec.
- Không ghi số phiên bản thư viện ở đây, trừ mốc phiên bản major ảnh hưởng trực tiếp tới tương thích API (như `langfuse>=5.3.0`); danh sách phiên bản đầy đủ nằm trong `pyproject.toml`, `uv.lock`, `package.json`.

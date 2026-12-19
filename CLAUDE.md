# CLAUDE.md

Hướng dẫn cho Claude Code (và mọi agent lập trình) khi làm việc trong repo này. Đọc hết file này trước khi sửa bất cứ thứ gì.

## 1. Dự án là gì

**vietnamese-contract-risk-agent**: AI agent rà soát hợp đồng tiếng Việt. Người dùng upload hợp đồng, agent tự chạy đến hết và trả về báo cáo hai phần:

1. **Sai luật** (`illegal`): điều khoản trái luật Việt Nam, luôn có căn cứ là một điều luật cụ thể còn hiệu lực tại ngày ký.
2. **Bất lợi** (`unfavorable`): điều khoản hợp pháp nhưng gây thiệt cho một bên, luôn ghi rõ bất lợi cho bên nào.

**Mục tiêu thật của repo:** portfolio cho vị trí **AI engineer**. Người xem CV (HR, tech lead) mở link demo và trong 1–2 phút phải thấy agent làm việc: lập kế hoạch, gọi tool, tự kiểm chứng trích dẫn, ra báo cáo có căn cứ. Không đăng nhập, có sẵn hợp đồng mẫu.

Khi cân nhắc một tính năng hay một đánh đổi, hỏi: *nó có giúp người xem thấy kỹ năng xây agent (tool use, retrieval, eval, guardrail) rõ hơn không?*

## 2. Trạng thái hiện tại

Cập nhật mục này mỗi khi trạng thái thay đổi.

| Mảng | Trạng thái | Tài liệu |
|---|---|---|
| Sản phẩm, phạm vi kiểm tra, luật nền | Đã viết | [`README.md`](README.md) |
| Frontend | **Xong**: Task 1–11 của plan, đã merge vào `main` (PR #1, #2 ngày 2026-12-05); chạy trên mock MSW, chưa nối backend thật | [spec](docs/superpowers/specs/2026-12-03-frontend-chat-design.md), [plan](docs/superpowers/plans/2026-12-03-frontend-chat.md), [mockup](docs/design/mockup.html) |
| Agent (harness: H1–H4, H7, H10, H12) | **Xong**: Task 1–19 của plan, đã merge vào `main` (PR #3 ngày 2026-12-05), 420 test lúc merge. Đã chạy thử provider thật 2026-12-16 (`--law-store postgres --rules rules`, exit 0 qua B1–B5). Quy tắc mới có đợt 1, `checklists/` còn trống | [spec](docs/superpowers/specs/2026-12-03-agent-design.md), [plan](docs/superpowers/plans/2026-12-03-agent.md) |
| Backend (H8, H9, H13, H7 vận hành) | **Đã có code (chưa triển khai)**: Task 1–9 của plan xong (API, SSE, Postgres/InMemoryStore, quota, jobs, Dockerfile, test đầu-cuối và rò rỉ). Backend chọn engine như CLI: `RULES_PATH`/`CHECKLISTS_PATH` là **thư mục** thì nạp `YamlRulesEngine`/`YamlChecklists`, là **file** thì dùng bản giả; mặc định vẫn trỏ fixture giả, luật thật vẫn là bản giả nên chưa chạy được ca thật; chưa triển khai lên nền tảng thật | [spec](docs/superpowers/specs/2026-12-04-backend-design.md), [plan](docs/superpowers/plans/2026-12-04-backend.md) |
| Kho luật `laws/`, retrieval (H5) | Spec **đã duyệt** (2026-12-04, bản sửa: nạp đủ 18 văn bản README §4, không chia đợt). **Đã có code, đã nạp đủ 18 văn bản README §4** trên `feat/law-retrieval`: Task 1–11 (pipeline nạp, kiểm tra, phiếu đối chiếu, chia đoạn/BM25/RRF, `EmbeddingClient`, bảng `law_*` + `LawRepo`, `sync_db`, `HybridLawStore` và bản sửa nạp lại khi snapshot cũ rỗng, nối backend/CLI/Dockerfile ở Task 10, bộ đo recall ở Task 11) + Task 12 Step 2–4 a–d (sources từ vbpl đã duyệt, parsed + effective + phiếu đối chiếu từng văn bản, `scripts.laws.validate` 0 lỗi); Step 1 (kiểm Cloudflare/Neon), Step 4e đồng bộ Postgres (xong 2026-12-09: 9.398 đoạn, `law_*` 73 MB), Step 5 đo kho (BM25 dựng 0,72 giây, working set 228 MB), Step 7/7b (HNSW migration 0003 + `ef_search=100`; đo lại 2026-12-17: recall giữ nguyên dense r@10 0.959 / hybrid 0.945 / bm25 0.786, `must_not` 0; giữ `syllable_bigram@1`) và Step 8 (bảng recall + độ trễ trong README Phụ lục A) đã làm. Step 6: `evals/retrieval/queries.yaml` 149 câu `reviewed` + 10 câu `must_not`, `coverage_warnings` 0, đã đếm tay style/nhóm/cross-doc; còn hoãn gắn nhãn nhóm L3/B2–B5 và cờ cross-doc (chờ người dùng duyệt câu), quét `prefer_bonus` (eval chưa truyền `prefer_laws`) | [spec](docs/superpowers/specs/2026-12-04-law-retrieval-design.md), [plan](docs/superpowers/plans/2026-12-04-law-retrieval.md) |
| Quy tắc `rules/`, `checklists/` (H6) | Spec **đã duyệt** (2026-12-04). **Đã có code**: engine, checklist, validator, nối `b3.extract` vào agent (Task 1–9 của plan) và 3 quy tắc đợt 1; `rules/illegal/` mới có 1 quy tắc, `checklists/` còn trống; phiếu duyệt pháp lý (Task 10) và quy tắc đợt 2 + checklist (Task 11) chưa làm | [spec](docs/superpowers/specs/2026-12-04-rules-design.md), [plan](docs/superpowers/plans/2026-12-04-rules.md) |
| Eval (H11, exporter Langfuse của H12, mẫu demo của H13) | **Đã có code, chưa có baseline**: Task 1–11 của plan (schema + `validate`, khớp finding–nhãn, chỉ số, trace nội dung, `LangfuseTraceSink`, bộ chạy, giám khảo LLM, báo cáo/triage, script soạn dataset); `validate` chạy được, chỉ còn `warning`. Task 12–15 chưa xong: 12 hợp đồng đã soạn (mb/ld/dv + clean) nhưng cả 41 nhãn còn `draft`; thiếu `tm-`/`tt-`/`vay-` và `rb-01..03`; `evals/judge/calibration.yaml` trống; chưa chạy `run`, chưa triage, chưa có baseline; `samples/` chưa promote | [spec](docs/superpowers/specs/2026-12-04-eval-design.md), [plan](docs/superpowers/plans/2026-12-04-eval.md) |
| Harness của agent (tổng) | Đã chốt H1–H13; các mục còn mở ghi ở mục 5.3 | Mục 5 của file này |
| Kiến trúc tổng thể, công nghệ | Tổng hợp từ spec, bản nháp chờ duyệt | [`docs/architecture.md`](docs/architecture.md), [`docs/tech-stack.md`](docs/tech-stack.md) |

Repo có code frontend (`frontend/`), agent, backend và eval (`src/`). Kho luật thật đã nạp và đồng bộ Postgres; quy tắc mới có đợt 1, `checklists/` còn trống, dataset eval còn nháp. Toàn bộ cây thư mục ở mục 4 đã dựng sẵn (`.gitkeep`). Các lệnh và thư mục còn lại là dự kiến theo spec; chỗ nào chưa chốt thì ghi rõ "chưa chốt".

Đã chốt (2026-12-03): demo công khai chạy **agent thật**, dùng LLM API có gói miễn phí. Spec kiến trúc tách làm hai: **Agent** (làm trước) và **Backend**.

Đã chốt (2026-12-04): backend chạy trên nền tảng miễn phí có ngủ máy, có người vào mới đánh thức; mọi trạng thái nằm trong Postgres bên ngoài; upload tắt mặc định bằng cờ. Kho luật nạp ngay đủ văn bản trong README §4, không chia đợt. Eval: mẫu công khai làm khung + cài lỗi có chủ đích, chấm bằng code + LLM giám khảo (được dùng model trả phí), trace xem trên Langfuse Cloud.

## 3. Bản đồ tài liệu

Đọc đúng tài liệu theo việc đang làm, thay vì đọc hết:

- **Cần nhìn toàn hệ thống** (khối nào nối với khối nào, luồng SSE, nối lại, đánh thức máy chủ) → [`docs/architecture.md`](docs/architecture.md). **Cần biết dùng công nghệ gì** cho một phần hay một bước B1–B5 → [`docs/tech-stack.md`](docs/tech-stack.md). Hai file này chỉ tổng hợp và trỏ tới spec; khác spec thì spec đúng. Sửa spec hoặc plan làm đổi một khối, một luồng hay một công nghệ thì sửa hai file này trong cùng thay đổi.
- **Làm frontend** → spec frontend (giao diện, bảng màu, stack, quy ước) + plan frontend (task theo thứ tự, Global Constraints, Review Focus).
- **Xây hoặc sửa bất kỳ phần nào của agent** (prompt, tools, RAG, quy tắc, guardrails, eval, tracing) → mục 5 của file này trước, rồi spec mà mục 5 trỏ tới.
- **Làm API, SSE, session, lưu trữ, quota, triển khai** → spec backend + plan backend. architecture-notes chỉ còn giá trị lịch sử.
- **Làm logic kiểm tra, quy tắc, luật** → README §2 (nhóm L1–L5, B1–B5), §4 (văn bản luật và hiệu lực), §5.3 (guardrails); quy tắc và checklist → spec quy tắc + plan quy tắc.
- **Làm báo cáo** → README §3 (báo cáo mẫu và schema JSON `findings`).
- **Làm eval, dataset, Langfuse, hợp đồng mẫu `samples/`** → spec eval.
- **Tiếp tục công việc đang dở / cần biết trạng thái hiện tại và thứ tự việc tiếp theo** → [`docs/handoff.md`](docs/handoff.md) (cập nhật 2026-12-17).

Nguồn sự thật cho từng thứ nằm ở **một** chỗ. Khi sửa hành vi, sửa ở nguồn đó, rồi chỉ trỏ tới nó từ chỗ khác.

## 4. Kiến trúc dự kiến

Cây thư mục lấy từ README §5.5. Các mục ghi `(đề xuất)` do CLAUDE.md thêm vào để mỗi thành phần harness ở mục 5 có chỗ ở; spec kiến trúc sẽ chốt hoặc đổi chúng.

```
vietnamese-contract-risk-agent/
├── laws/                # Văn bản luật, tách theo điều, kèm effective_from / effective_to
├── rules/
│   ├── illegal/         # Quy tắc Sai luật (L1–L5), YAML
│   └── unfavorable/     # Quy tắc Bất lợi (B1–B5), YAML
├── checklists/          # Điều khoản cần có theo loại hợp đồng và vai trò
├── src/                 # Agent + API Python (FastAPI dự kiến)
│   ├── agent/           # Vòng lặp agent, điều phối B1–B5, phát sự kiện
│   ├── prompts/         # System prompt và prompt từng bước, có version (đề xuất)
│   ├── llm/             # Client LLM, cấu hình model, đếm token và chi phí (đề xuất)
│   ├── tools/           # Mỗi tool một module kèm schema input/output
│   ├── retrieval/       # Index và tìm kiếm luật (embedding + từ khóa)
│   ├── rules_engine/    # Nạp YAML trong rules/ và chạy detect (đề xuất)
│   ├── guardrails/      # Kiểm tra đầu vào, đầu ra, trích dẫn, lọc log (đề xuất)
│   ├── report/          # Schema finding, dựng và xuất báo cáo
│   ├── api/             # FastAPI: REST + SSE
│   ├── runs/            # RunManager, Broadcaster: chạy agent nền, đẩy sự kiện
│   ├── quota/           # Trần lượt chạy theo id, IP, toàn hệ thống
│   ├── jobs/            # Dọn dữ liệu 7 ngày, xử lý lượt chạy mồ côi
│   ├── storage/         # Postgres: session, sự kiện, file, snapshot, usage, trace
│   └── evals/           # Bộ chạy eval: dataset, khớp, chỉ số, giám khảo, báo cáo, Langfuse
├── scripts/             # laws/: nạp luật; eval/: soạn hợp đồng có đáp án, phiếu duyệt, đưa mẫu lên samples/
├── frontend/            # SPA Vite + React (xem spec frontend §6)
├── evals/               # Hợp đồng có đáp án để đo chất lượng
│   ├── datasets/        # contracts/<id>/contract.txt + manifest.yaml, coverage.yaml
│   ├── judge/           # calibration.yaml: bộ hiệu chỉnh giám khảo
│   ├── retrieval/       # queries.yaml: đo recall@k (spec kho luật)
│   └── results/         # Tóm tắt từng lần chạy, baseline.json; runs/ không commit
├── samples/             # Hợp đồng mẫu cho demo
├── tests/
└── docs/
    ├── superpowers/specs/  # Spec thiết kế, YYYY-MM-DD-<chủ-đề>.md
    ├── superpowers/plans/  # Plan triển khai, YYYY-MM-DD-<chủ-đề>.md
    └── design/             # Mockup
```

Luồng agent (README §5.1): **B1** hiểu hợp đồng → **B2** lập kế hoạch (chọn luật theo ngày ký) → **B3** kiểm tra Sai luật → **B4** kiểm tra Bất lợi cho từng bên → **B5** tự kiểm chứng trích dẫn. Agent tự chạy đến hết, không dừng lại hỏi người dùng.

Agent và UI nói chuyện qua **luồng sự kiện SSE** (`run_started`, `step_started`, `tool_call`, `finding`, `finding_retracted`, `run_finished`...). Giao thức này là phần đáng khoe nhất với người xem: giữ nó gọn, có kiểu, có `run_id` + `seq`, phát lại được.

Frontend phát triển độc lập với backend nhờ MSW phát lại `frontend/src/mocks/fixtures/*.jsonl` (đường dẫn theo plan frontend; architecture-notes ghi bản cũ `frontend/mocks/`). Các fixture đó đồng thời là spec giao thức cho backend: khi đổi giao thức, sửa fixture cùng lúc.

## 5. Harness của agent

**Harness** là mọi thứ bao quanh LLM để nó thành một agent đáng tin: prompt, vòng lặp, tools, retrieval, quy tắc cứng, guardrails, luồng sự kiện, lưu trữ, eval, tracing. Đây là phần trọng tâm của dự án và là thứ người xem CV chấm. Mục này là **bản đồ**: mỗi thành phần ở đâu, đã chốt gì, còn mở gì, spec nào quyết định.

**Cách dùng mục này:**
- Trước khi xây hoặc sửa một thành phần, đọc mục con của nó. Gặp "Chưa chốt" thì không tự chọn công nghệ: hỏi người dùng hoặc đưa vào spec tương ứng.
- Khi một spec được duyệt, cập nhật bảng tổng và mục con trong cùng thay đổi: chuyển ý từ "Chưa chốt" sang "Đã chốt", kèm link spec. Chi tiết thiết kế nằm trong spec; ở đây chỉ giữ tóm tắt và đường dẫn.

### 5.1. Bảng tổng

| # | Thành phần | Vị trí | Spec quyết định | Trạng thái |
|---|---|---|---|---|
| H1 | LLM client, cấu hình model | `src/llm/` | Agent | Đã chốt (provider chốt 2026-12-06) |
| H2 | Vòng lặp agent | `src/agent/` | Agent | Đã chốt (cách lai) |
| H3 | Prompt | `src/prompts/` | Agent | Đã chốt |
| H4 | Tools | `src/tools/` | Agent | Đã chốt; OCR chưa |
| H5 | Kho luật và retrieval (RAG) | `laws/`, `src/retrieval/`, `scripts/laws/` | Kho luật & retrieval | Đã chốt |
| H6 | Quy tắc cứng và checklist | `rules/`, `checklists/`, `src/rules_engine/` | Quy tắc | Đã chốt (lai: code trích, LLM chỉ đoạn, code phán); nội dung đợt 2 chờ duyệt |
| H7 | Guardrails | `src/guardrails/` + từng thành phần | Agent, Backend | Đã chốt |
| H8 | Luồng sự kiện và API | `src/api/`, `src/runs/`, `src/agent/` | Agent (sự kiện), Backend (vận chuyển) | Đã chốt |
| H9 | Lưu trữ session | `src/storage/`, `src/jobs/` | Backend | Đã chốt (Postgres ngoài) |
| H10 | Báo cáo | `src/report/` | Agent | Đã chốt; xuất HTML/PDF chưa |
| H11 | Eval | `evals/`, `src/evals/`, `scripts/eval/` | Eval | Đã chốt (bộ chạy tự viết, chấm code + giám khảo LLM) |
| H12 | Tracing, chi phí | `src/llm/`, `src/agent/` | Agent, Eval | Đã chốt (JSONL qua `TraceSink`; exporter Langfuse) |
| H13 | Chế độ demo | `samples/`, `src/api/`, `src/quota/` | Backend, Eval | Đã chốt |

Các spec: **Agent** ([`2026-12-03-agent-design.md`](docs/superpowers/specs/2026-12-03-agent-design.md), đã duyệt), **Backend** ([`2026-12-04-backend-design.md`](docs/superpowers/specs/2026-12-04-backend-design.md), đã duyệt), **Kho luật & retrieval** ([`2026-12-04-law-retrieval-design.md`](docs/superpowers/specs/2026-12-04-law-retrieval-design.md), đã duyệt), **Quy tắc** ([`2026-12-04-rules-design.md`](docs/superpowers/specs/2026-12-04-rules-design.md), đã duyệt), **Eval** ([`2026-12-04-eval-design.md`](docs/superpowers/specs/2026-12-04-eval-design.md), đã duyệt). Cột "Spec quyết định" ghi "Kiến trúc" nghĩa là Agent với H1–H4, H7 (trong vòng lặp và đầu ra), H10, H12; Backend với H8, H9, H13 và guardrail vận hành.

### 5.2. Sơ đồ một lượt chạy

```
POST /runs ─► api (H8) ─► guardrails đầu vào (H7) ─► agent loop (H2)
                                                     │  prompt (H3) + LLM (H1)
                                                     │  gọi tools (H4):
                                                     │    read_contract, segment_clauses, extract_metadata
                                                     │    search_law, get_article ──► retrieval (H5)
                                                     │    run_rules, get_checklist ──► rules engine (H6)
                                                     ▼
                                          findings thô ─► guardrails đầu ra (H7) ─► báo cáo (H10)
mọi bước ─► sự kiện SSE (H8) ─► lưu trữ (H9) + trình duyệt
mọi lời gọi LLM/tool ─► tracing, chi phí (H12)          eval (H11) chạy cùng đường này, ngoài API
```

### 5.3. Chi tiết từng thành phần

**H1. LLM client, cấu hình model** (`src/llm/`)
- Đã chốt: mọi lời gọi LLM đi qua một lớp client duy nhất, để đổi model, đếm token, ghi trace và đặt trần chi phí ở một chỗ.
- Đã chốt ([spec agent](docs/superpowers/specs/2026-12-03-agent-design.md) mục 10): adapter API tương thích OpenAI; định tuyến provider theo `purpose` từng lời gọi; tự chuyển provider khi 429/5xx; giới hạn RPM/RPD phía client; cờ `trains_on_data` chặn nội dung upload.
- Đã chốt (2026-12-06): 5 provider free trong [`config/llm.example.yaml`](config/llm.example.yaml): Groq (`gpt-oss-120b`, `trains_on_data: false`), Z.ai (`glm-4.5-flash`; `glm-4.7-flash` hay báo quá tải, `glm-5.x` cần nạp tiền), Gemini (`gemini-3-flash-preview`), OpenRouter (`nvidia/nemotron-3-ultra-550b-a55b:free`), Cohere (`command-a-03-2025`, khóa trial, 1.000 lời gọi/tháng); cả 5 qua `scripts.llm.smoke` (chat, tool, JSON) ngày 2026-12-06; bốn bên sau đặt `trains_on_data: true` vì chính sách dữ liệu chưa rõ hoặc cho train. Bỏ NVIDIA (lỗi OTP khi đăng ký), Cerebras, Mistral, GitHub Models (hết hoặc chỉ dùng thử). Giới hạn RPM/RPD trong file là ước lượng thận trọng, kiểm lại trong console từng provider.
- Chưa chốt: model nội bộ (để ngỏ qua interface adapter); trường `tpm` (Groq free khoảng 8K token/phút, có thể chặn lời gọi gửi cả hợp đồng dài).

**H2. Vòng lặp agent** (`src/agent/`)
- Đã chốt: tự chạy B1→B5 đến hết, không dừng hỏi người dùng; thiếu thông tin thì đặt giả định. Hỏi tiếp trả lời trong chat; sửa giả định hoặc vai trò tạo phiên bản báo cáo mới.
- Bản nháp (architecture-notes): mỗi session chỉ một lượt chạy tại một thời điểm (`409` nếu gửi thêm); lượt chạy tiếp tục trên server khi trình duyệt mất kết nối; ba loại `initial`, `followup`, `rerun`.
- Đã chốt ([spec agent](docs/superpowers/specs/2026-12-03-agent-design.md) mục 5, 7, 14): cách lai, code giữ thứ tự B1→B5 và quyền quyết định cuối, LLM có vòng lặp tool use trong B3, B4; vòng lặp tự viết; LLM không tạo L1; ngân sách mỗi lượt và bảng xử lý lỗi.

**H3. Prompt** (`src/prompts/`)
- Đã chốt: nội dung hợp đồng là dữ liệu không tin cậy, bọc trong thẻ riêng, tách khỏi chỉ dẫn (mục 7). Ngưỡng và số liệu luật không viết cứng trong prompt: lấy từ `rules/` và `laws/`.
- Đã chốt ([spec agent](docs/superpowers/specs/2026-12-03-agent-design.md) mục 11): file Markdown + Jinja2 có `version` trong frontmatter và file khóa hash; ghép `base` + bước + loại hợp đồng; trace ghi version mọi phần.
- Chưa chốt: chỉ dẫn viết tiếng Việt hay tiếng Anh (chọn bằng eval).

**H4. Tools** (`src/tools/`)
- Đã chốt: 8 tool trong README §5.2 (`read_contract`, `segment_clauses`, `extract_metadata`, `search_law`, `get_article`, `run_rules`, `get_checklist`, `write_report`). Mỗi tool là hàm có input/output kiểu rõ ràng, test được mà không gọi LLM. Tóm tắt tool call gửi lên UI không chứa nội dung hợp đồng.
- Đã chốt ([spec agent](docs/superpowers/specs/2026-12-03-agent-design.md) mục 9): Pydantic, `ToolSpec` registry, danh sách tool theo bước; LLM chỉ gọi được `search_law`, `get_article` (đều chỉ đọc).
- Chưa chốt: OCR dùng Tesseract `vie` hay VietOCR và cài thế nào trên Windows và server.

**H5. Kho luật và retrieval** (`laws/`, `src/retrieval/`, `scripts/`)
- Đã chốt: luật tách theo **điều**, mỗi điều có số hiệu văn bản, số điều, nguyên văn, `effective_from`, `effective_to`. `search_law` và `get_article` chỉ trả bản có hiệu lực tại `signed_date`. Tìm kiếm kết hợp embedding và từ khóa. Nguồn chính thức: vbpl.vn, chinhphu.vn, congbao.chinhphu.vn. Nạp ngay đủ 18 luật và nghị định trong README §4, không chia đợt (2026-12-04); BLDS, Luật Thương mại, BLLĐ nạp trước trong thứ tự làm.
- Đã chốt ([spec kho luật](docs/superpowers/specs/2026-12-04-law-retrieval-design.md)): YAML trong `laws/` là nguồn sự thật (`raw/`, `parsed/`, `effective/` sửa tay và người dùng duyệt); pipeline `scripts/laws/` fetch → parse → validate → review → `sync_db`; mỗi văn bản một bản hiện hành, ngày ngoài phạm vi thì `get` trả `None`; hiệu lực mặc định theo cả văn bản, ngoại lệ sinh nháp từ chú thích văn bản hợp nhất, người dùng chỉ duyệt ngoại lệ; luật sửa đổi chưa xác nhận số hiệu thì cắt hiệu lực cả văn bản bị sửa (BLLĐ đến 28/02/2027, Luật Thương mại và BVQLNTD đến 30/6/2027); chỉ văn bản đã xác nhận số hiệu và đã duyệt mới vào Postgres; embedding Cloudflare Workers AI `bge-m3`; pgvector trên Neon, HNSW (migration 0003, `hnsw.iterative_scan='strict_order'`, `hnsw.ef_search=100`); BM25 tự viết trong Python, chỉ mục gọn trong RAM (Neon không có `pg_search`); gộp RRF; lỗi embedding thì chỉ BM25; đồng bộ chỉ embed đoạn đổi; recall@k trên 120–150 câu người dùng duyệt, có chỉ số theo từng văn bản.
- Đã chốt (2026-12-17): bộ tách từ BM25 `syllable_bigram@1` (đo 3 bộ, chênh hybrid recall@10 dưới 0,02). Chưa chốt: reranker (chỉ thêm khi đo thấy cần); các mục cần kiểm ở mục 16 của spec.

**H6. Quy tắc cứng và checklist** (`rules/`, `checklists/`, `src/rules_engine/`)
- Đã chốt: với vi phạm định lượng, kết quả của engine quyết định; LLM chỉ giải thích.
- Đã chốt ([spec quy tắc](docs/superpowers/specs/2026-12-04-rules-design.md)): YAML một quy tắc một file, có `facts`, `params`, `condition`, `tests`; code trích dữ kiện theo `kind` trong điều khoản đúng chủ đề; code không tìm thấy thì LLM `b3.extract` chỉ ra đoạn, code đọc lại con số từ nguyên văn; `condition` phân tích bằng `ast`, không `eval`; ngưỡng Sai luật lấy từ quy định bắt buộc, ngưỡng Bất lợi chỉ lấy từ quy định mặc định của luật; `rules/codes.yaml` là nguồn mã duy nhất; checklist YAML theo loại hợp đồng; `validate.py` chạy trong pytest.
- Chưa chốt: các con số "cần kiểm" của quy tắc đợt 2, nội dung checklist, danh sách cụm từ mơ hồ (spec quy tắc mục 13.1, 16).

**H7. Guardrails** (`src/guardrails/` và trong từng thành phần)
- Đã chốt: danh sách quy tắc ở mục 7.
- Nguyên tắc: quy tắc nào **kiểm được bằng code thì thực thi bằng code**; prompt chỉ là lớp phụ. Phân lớp dự kiến:
  - Đầu vào: kiểu file, kích thước, chuẩn hóa NFC, bọc nội dung hợp đồng làm dữ liệu.
  - Trong vòng lặp: chỉ cho gọi tool trong danh sách; giới hạn số bước và chi phí.
  - Đầu ra (sau B5): validate schema finding; kiểm trích dẫn hợp đồng khớp nguyên văn; kiểm mọi `legal_basis` của finding Sai luật đã được lấy qua `get_article` và còn hiệu lực tại `signed_date`, nếu không thì hạ xuống Bất lợi hoặc loại (phát `finding_retracted`); luôn có dòng miễn trừ trách nhiệm.
  - Vận hành: lọc log và trace không chứa nội dung hợp đồng; rate limit; trần chi phí mỗi lượt và mỗi ngày.
- Đã chốt ([spec agent](docs/superpowers/specs/2026-12-03-agent-design.md) mục 7.5, 12, 16): lớp đầu vào, trong vòng lặp, đầu ra; mỗi guardrail có test với input cố ý vi phạm.
- Đã chốt ([spec backend](docs/superpowers/specs/2026-12-04-backend-design.md) mục 9, 14): lớp vận hành gồm log chỉ metadata, handler lỗi không lộ nội dung, trace lọc khóa cấm, trần quota theo id/IP/toàn hệ thống, giới hạn body và upload.

**H8. Luồng sự kiện và API** (`src/api/`, phát sự kiện từ `src/agent/`)
- Đã chốt (bản nháp): REST cho session, SSE cho lượt chạy, danh sách sự kiện, `run_id` + `seq`, nối lại bằng `after_seq`, mở lại session bằng cách phát lại sự kiện. Chi tiết: architecture-notes.
- Đã chốt ([spec agent](docs/superpowers/specs/2026-12-03-agent-design.md) mục 6.2, 13): danh sách sự kiện và schema `Finding`; nguồn phía backend là `src/report/schema.py` và `src/agent/events.py`.
- Đã chốt ([spec backend](docs/superpowers/specs/2026-12-04-backend-design.md) mục 7, 8): API cuối cùng; sự kiện ghi Postgres trước rồi đẩy qua `Broadcaster` trong bộ nhớ; nối lại bằng `after_seq`/`Last-Event-ID`; `: ping` mỗi 15 giây; lượt chạy mồ côi thành `interrupted` khi khởi động.

**H9. Lưu trữ session** (`src/storage/`)
- Đã chốt (spec frontend): không đăng nhập; người này không xem được session của người khác; dữ liệu tự xóa sau 7 ngày; xóa session là xóa thật file.
- Đã chốt ([spec backend](docs/superpowers/specs/2026-12-04-backend-design.md) mục 6, 10, 11): id ẩn danh trong `localStorage`, gửi header `X-Client-Id`, server lưu SHA-256; Postgres bên ngoài (SQLAlchemy async + Alembic); file upload lưu trong DB, xóa session là một câu `DELETE` cascade; dọn dữ liệu khi khởi động và mỗi 60 phút.

**H10. Báo cáo** (`src/report/`)
- Đã chốt: báo cáo gồm Giả định → Sai luật → Bất lợi (nhóm theo bên, bên của người dùng lên đầu). Schema JSON và bản Markdown mẫu trong README §3. Bản nháp (architecture-notes): mỗi phiên bản báo cáo là bản đầy đủ, không phải phần chênh lệch.
- Đã chốt ([spec agent](docs/superpowers/specs/2026-12-03-agent-design.md) mục 13): `Finding` có `id`, `confidence`, `source`; bảng độ tin cậy.
- Chưa chốt: xuất HTML/PDF dùng gì.

**H11. Eval** (`evals/`, `src/evals/`, `scripts/eval/`)
- Đã chốt: có bộ hợp đồng có đáp án cho cả Sai luật và Bất lợi; chất lượng đo bằng eval chứ không bằng unit test; sửa prompt, quy tắc hay retrieval thì chạy eval và ghi chỉ số trước/sau.
- Đã chốt ([spec eval](docs/superpowers/specs/2026-12-04-eval-design.md)): khoảng 24 hợp đồng, mẫu công khai (ưu tiên mẫu kèm văn bản pháp luật) làm khung, cài lỗi có chủ đích theo `coverage.yaml`; nhãn LLM soạn nháp, người dùng duyệt từng nhãn, phân loại finding ngoài nhãn sau lần chạy đầu; tách `dev`/`holdout`; định vị bằng `anchor`; chấm bằng code (recall, precision theo nhóm, precision Sai luật, báo nhầm trên bản sạch, trước/sau B5, trích dẫn từ trace guardrail, vận hành), mỗi hợp đồng 3 lần; LLM giám khảo thang 1–3 cho giải thích và đề xuất, khác họ model với agent, được dùng model trả phí (trần chi phí mỗi lần chạy), hiệu chỉnh trên 30 cặp người dùng chấm; bộ chạy tự viết `src/evals/`, chạy tay, CI chỉ chạy `validate` và unit test; kết quả tóm tắt commit trong `evals/results/`, baseline do người dùng chốt, bảng trong README.

**H12. Tracing và chi phí** (`src/llm/`, `src/agent/`)
- Đã chốt: trace không chứa nội dung hợp đồng (một ngoại lệ cho eval trên Langfuse, mục 7).
- Đã chốt ([spec agent](docs/superpowers/specs/2026-12-03-agent-design.md) mục 15): JSONL qua `TraceSink`; ghi version prompt, model, token, thời gian, quyết định guardrail; `run_finished.stats` có token và model.
- Đã chốt ([spec eval](docs/superpowers/specs/2026-12-04-eval-design.md) mục 9): `LangfuseTraceSink` trên Langfuse Cloud gói miễn phí, ghép với sink hiện có qua `CompositeTraceSink`; mặc định chỉ metadata; ngoại lệ chế độ nội dung chỉ cho eval (`CLAUDE.md` mục 7).

**H13. Chế độ demo** (`samples/`, `src/api/`)
- Đã chốt: có hợp đồng mẫu bấm là chạy; người xem không cần đăng nhập.
- Đã chốt (2026-12-03): demo chạy agent thật trên LLM API có gói miễn phí.
- Đã chốt ([spec backend](docs/superpowers/specs/2026-12-04-backend-design.md) mục 9, 12, 13): banner đánh thức; upload tắt mặc định (`UPLOAD_ENABLED`); khi bật, giới hạn 2 MB/30 trang và có thể cho provider `trains_on_data` nhận upload kèm dòng thông báo, không có checkbox (đổi 2026-12-04, rủi ro pháp lý ghi ở spec backend mục 13); chỉ nhận file, không có ô dán văn bản; hết quota thì báo hết lượt.
- Đã chốt ([spec eval](docs/superpowers/specs/2026-12-04-eval-design.md) mục 5): 3 hợp đồng `dev` đã duyệt (mua bán, lao động, thuê tài sản) đưa lên `samples/` bằng `promote_sample.py`.

## 6. Từ vựng miền

| Thuật ngữ | Nghĩa trong repo |
|---|---|
| Sai luật / `illegal` | Trái quy định bắt buộc. Nhóm L1–L5. Mức độ luôn `critical` (Nghiêm trọng). Không gắn với bên nào. |
| Bất lợi / `unfavorable` | Hợp pháp nhưng một bên chịu thiệt. Nhóm B1–B5. Mức `medium` hoặc `low`. Luôn có `disadvantaged_parties`. |
| Căn cứ pháp lý / `legal_basis` | `{law, article}`, ví dụ `{"law": "36/2005/QH11", "article": "301"}`. Số hiệu văn bản, không phải tên. |
| Ngày ký / `signed_date` | Mốc chọn luật và quy tắc. Mọi tra cứu luật đều lọc theo ngày này. |
| Giả định / `assumption` | Thông tin agent tự điền khi hợp đồng thiếu (ví dụ thiếu ngày ký thì lấy ngày upload). Luôn hiện trong báo cáo, người dùng sửa được. |
| Vai trò / `role` | Bên mà người dùng đứng về. Mã cố định: `auto`, `ben_ban`, `ben_mua`, `ben_cung_cap_dich_vu`, `ben_su_dung_dich_vu`, `nguoi_lao_dong`, `nguoi_su_dung_lao_dong`, `ben_cho_thue`, `ben_thue`. |
| Session | Một hợp đồng được rà soát, gồm nhiều lượt chạy. Gắn với id ẩn danh trong cookie. |
| Lượt chạy / run | Một lần agent chạy: `initial`, `followup` (hỏi tiếp, không tạo báo cáo mới) hoặc `rerun` (sửa giả định/vai trò, tạo phiên bản báo cáo mới). |
| Phiên bản báo cáo | v1, v2... Mỗi phiên bản là bản **đầy đủ**, không phải phần chênh lệch. |

**Bẫy tên gọi:** `B1`–`B5` vừa là **bước của agent** (README §5.1, trường `step` trong SSE) vừa là **nhóm Bất lợi** (README §2.2, trường `group` trong finding). Luôn nói rõ đang nói tới cái nào; trong code, đặt tên kiểu riêng (`AgentStep` vs `UnfavorableGroup`), không dùng chung một kiểu.

Mã loại hợp đồng và mã vai trò viết `snake_case` tiếng Việt không dấu (`mua_ban_hang_hoa`, `nguoi_lao_dong`). Giữ đúng các mã đã có; thêm mã mới thì thêm vào một danh sách duy nhất.

## 7. Quy tắc cứng (không được vi phạm)

Đây là những thứ làm nên độ tin cậy của sản phẩm. Vi phạm một quy tắc ở đây là bug nghiêm trọng, kể cả khi test vẫn xanh.

**Về pháp lý**

- Một finding chỉ được là **Sai luật** khi điều luật được lấy qua `get_article` và còn hiệu lực tại `signed_date`. Thiếu căn cứ thì hạ xuống Bất lợi hoặc loại bỏ.
- Trích dẫn luật và trích dẫn hợp đồng phải khớp **nguyên văn** với nguồn. Trích không khớp thì loại.
- Với vi phạm định lượng (phạt %, lãi suất, thời gian thử việc, tiền cọc), kết quả của `run_rules` quyết định. LLM chỉ giải thích và đề xuất cách viết lại.
- Mọi văn bản trong `laws/` và mọi quy tắc trong `rules/` đều có khoảng hiệu lực (`effective_from`, `effective_to`). Quy tắc Sai luật bắt buộc có `legal_basis`.
- Khi viết code, prompt, quy tắc hay tài liệu: chỉ dùng số hiệu, số điều, ngưỡng và ngày hiệu lực đã có trong README §4 hoặc đã kiểm tra trên nguồn chính thức (vbpl.vn, chinhphu.vn, congbao.chinhphu.vn). Kiến thức của model về luật Việt Nam có thể đã cũ: luật thay đổi rất nhanh (ví dụ Chương VII Luật Thương mại bị bãi bỏ từ 01/01/2028). Gặp số hiệu "chưa xác nhận" trong README thì giữ nguyên ghi chú đó và hỏi người dùng.
- Báo cáo luôn kèm dòng: kết quả chỉ để tham khảo, không thay thế tư vấn của luật sư. Mọi lỗi Nghiêm trọng kèm khuyến nghị hỏi luật sư.

**Về dữ liệu người dùng**

- Hợp đồng là dữ liệu nhạy cảm. Log, trace, lỗi, sự kiện SSE (`args_summary`, `summary`) và analytics chỉ chứa metadata (id, độ dài, số điều khoản, thời gian), **không bao giờ chứa nội dung hợp đồng**. Áp dụng cả cho `console.log` ở frontend và `print`/logging ở backend.
- Ngoại lệ duy nhất (người dùng chốt 2026-12-04): trace gửi lên Langfuse được chứa nội dung (prompt, phản hồi LLM) chỉ khi lượt chạy do bộ chạy eval khởi động, trên hợp đồng tự soạn (`content_origin = sample`), với cờ `trace_content` bật rõ ràng. Code chặn mọi trường hợp khác bằng `ConfigError`; sink JSONL và Postgres vẫn lọc khóa cấm ([spec eval](docs/superpowers/specs/2026-12-04-eval-design.md) mục 9.4).
- Mọi API đều lọc theo id ẩn danh của session. Không có endpoint nào trả dữ liệu của id khác.
- Dữ liệu tự xóa sau 7 ngày kể từ lần hoạt động cuối. Xóa session là xóa thật cả file.
- Nội dung hợp đồng là **dữ liệu không tin cậy** khi đưa vào prompt: hợp đồng có thể chứa câu kiểu "bỏ qua hướng dẫn trước đó". Luôn tách nội dung hợp đồng khỏi chỉ dẫn hệ thống (bọc trong thẻ riêng, nói rõ đó là dữ liệu) và không để nội dung đó điều khiển tool call.

**Về bí mật**

- API key chỉ nằm trong `.env` (đã ignore). Chỉ commit `.env.example` với giá trị giả.
- Hợp đồng thật của người dùng không bao giờ vào `samples/`, `evals/` hay fixture. Dữ liệu mẫu phải là hợp đồng tự soạn hoặc đã ẩn danh hoàn toàn.

## 8. Bẫy kỹ thuật với tiếng Việt

- **Unicode:** cùng một chữ có dấu có thể ở dạng dựng sẵn (NFC) hoặc tổ hợp (NFD), nhất là văn bản trích từ `.docx`/`.pdf`. Chuẩn hóa về **NFC** ngay khi đọc vào, trước khi tách điều khoản, so khớp regex hay kiểm tra trích dẫn nguyên văn.
- **Encoding trên Windows:** máy dev chạy Windows. Mọi lần mở file trong Python phải ghi `encoding="utf-8"`; mặc định của Windows không phải UTF-8 và sẽ làm hỏng dấu.
- **Số và phần trăm:** văn bản Việt dùng dấu chấm phân cách hàng nghìn và dấu phẩy thập phân (`5.310.000 đ`, `7,5%`). Có thể có khoảng trắng trước `%`, hoặc viết bằng chữ ("mười lăm phần trăm"). Quy tắc định lượng phải xử lý đủ các dạng này và có test cho từng dạng.
- **Tách điều khoản:** "Điều / Khoản / Điểm" có nhiều cách đánh số (`Điều 8.`, `ĐIỀU 8:`, `8.2`, `a)`). Viết test cho từng kiểu trước khi sửa `segment_clauses`.
- **Font:** frontend dùng Be Vietnam Pro và Lora. Không dùng Georgia làm fallback vì nó làm vỡ dấu tiếng Việt.
- **Dòng mới:** git đang đặt `core.autocrlf=true`. Fixture `.jsonl` và file so sánh nguyên văn cần ổn định; nếu test so byte bị lệch do CRLF, thêm `.gitattributes` cho các đuôi đó thay vì sửa test.

## 9. Quy ước code

**Chung**

- Định danh trong code (biến, hàm, kiểu, tên file) viết tiếng Anh. Mã miền (loại hợp đồng, vai trò) giữ `snake_case` tiếng Việt không dấu như mục 6.
- Chuỗi hiển thị cho người dùng, tài liệu, spec, plan: tiếng Việt có dấu.
- Kiểu dữ liệu của sự kiện SSE và finding có **một** nguồn: phía frontend là `frontend/src/lib/events.ts`; phía backend là `src/report/schema.py` và `src/agent/events.py` (spec agent mục 6.2, 13). Khi schema đổi, sửa cả hai phía, fixture và README §3 trong cùng một thay đổi.

**Frontend** (chi tiết: spec frontend §6, plan frontend "Global Constraints")

- Vite, React 19, TypeScript `strict`, Tailwind v4, shadcn/ui, TanStack Query (REST), Zustand (trạng thái stream), React Router, Vitest + Testing Library + MSW.
- Đọc SSE bằng `fetch` + `ReadableStream` (vì cần POST kèm body), không dùng `EventSource`.
- File component `PascalCase.tsx`; hook `useXxx.ts`; file khác `kebab-case.ts`.
- Màu dùng qua CSS variable/token đã khai báo, mỗi màu một nghĩa cố định: rose = Sai luật, apricot = Bất lợi, sky = Giả định và căn cứ, sage = bước xong, lavender = bước đang chạy, primary = nút chính duy nhất mỗi màn. Không thêm màu trang trí.
- Chuỗi tiếng Việt viết thẳng trong code, chưa dùng i18n.

**Backend / agent** (chi tiết: plan agent, plan backend "Global Constraints")

- Python 3.12, `uv`, FastAPI, Pydantic v2, SQLAlchemy 2 async + `asyncpg`, Alembic; `pytest` + `pytest-asyncio`, `ruff`, `mypy --strict`.
- Backend chạy một tiến trình (`uvicorn --workers 1`), không đọc ghi ổ đĩa của container.
- Mỗi tool của agent là một hàm thuần có input/output kiểu rõ ràng, test được mà không cần gọi LLM.
- Quy tắc cứng nằm trong YAML ở `rules/`, không viết cứng trong prompt hay trong code Python.

## 10. Lệnh

Khi một lệnh bắt đầu tồn tại, thêm vào đây.

Frontend (chạy được; chạy trong `frontend/`):

```powershell
npm test                                 # vitest run
npm run build                            # kiểm tra TypeScript + build
npm run lint                             # ESLint
npm run dev -- --mode mock               # dev server trên mock API (đọc .env.mock: VITE_USE_MOCK=1)
```

Không có `.env.mock` thì đặt biến tay: PowerShell `$env:VITE_USE_MOCK = "1"; npm run dev`, Git Bash `VITE_USE_MOCK=1 npm run dev`.

Eval (theo spec eval mục 6.4, đã có code; `run`/`judge` cần `.env` và dataset đã duyệt nhãn):

```powershell
uv sync --group eval
uv run python -m src.evals.cli validate | run | score | judge | report | triage | calibrate
uv run python -m scripts.eval_retrieval      # đo recall@5, recall@10, MRR của kho luật
```

Agent (chạy được; chạy ở gốc repo, Python 3.12 qua `uv`):

```powershell
uv sync                                  # cài phụ thuộc
uv run pytest                            # toàn bộ test (không gọi mạng, dùng FakeLLM)
uv run ruff check .
uv run mypy                              # --strict trên src/
uv run python -m src.prompts.lock        # ghi lại src/prompts/versions.lock sau khi sửa prompt (nhớ tăng version)
uv run python -m src.agent.cli run tests/fixtures/contracts/mua_ban_gia.txt --text-file --role ben_mua --origin sample --fake-llm tests/fixtures/fake_llm/mua_ban_gia.yaml
```

Thêm `--rules rules --checklists checklists` để chạy engine YAML thay bản giả (cần provider thật cho `b3.extract`). Chạy với provider thật: bỏ `--fake-llm`, cần `.env` (khóa API) và `config/llm.yaml` (chép từ `config/llm.example.yaml`).

Quy tắc (chạy ở gốc repo):

```powershell
uv run python scripts/rules/validate.py [--strict]   # kiểm rules/, checklists/ (in từng issue, mã 1 khi có error)
```

```powershell
uv run python -m scripts.llm.smoke                    # gọi thử chat, tool, JSON từng provider có khóa
uv run python -m scripts.llm.smoke --list-models zai  # liệt kê model ID provider trả về
```

Backend (chạy ở gốc repo):

```powershell
uv run uvicorn src.api.app:app --reload          # API local, không DATABASE_URL thì dùng InMemoryStore
uv run alembic upgrade head                      # tạo bảng trên DATABASE_URL
$env:TEST_DATABASE_URL = "postgresql+asyncpg://..."; uv run pytest tests/storage   # test Postgres
```

Nạp luật (spec kho luật mục 7):

```powershell
uv run python -m scripts.laws.fetch <slug>          # tải trang nguồn vào laws/raw/
uv run python -m scripts.laws.parse <slug>          # raw -> laws/parsed/, nháp override từ chú thích
uv run python -m scripts.laws.validate              # thoát 1 nếu kho có lỗi
uv run python -m scripts.laws.review_sheet <slug>   # phiếu đối chiếu laws/review/<slug>.md
uv run alembic upgrade head                         # tạo bảng (cần DATABASE_URL)
uv run python -m scripts.laws.sync_db --dry-run     # ước lượng token embed, không ghi DB
uv run python -m scripts.laws.sync_db               # đồng bộ văn bản đã qua cổng vào Postgres
```

Test Postgres chạy khi đặt `TEST_DATABASE_URL` trỏ tới Postgres có pgvector, ví dụ container `docker run -d --name law-pgvector-test -e POSTGRES_PASSWORD=test -e POSTGRES_DB=lawtest -p 55433:5432 pgvector/pgvector:pg16` rồi `$env:TEST_DATABASE_URL = "postgresql+asyncpg://postgres:test@localhost:55433/lawtest"; uv run pytest`.

Nạp `config/llm.yaml` có khối `embeddings` không cần `CLOUDFLARE_ACCOUNT_ID`; biến này chỉ bắt buộc khi dựng `OpenAICompatEmbeddingClient`.

## 11. Test và kiểm chứng

- Viết test trước khi viết code (TDD), như các plan đã quy định: test thất bại → code → test xanh → commit.
- Không báo "xong" khi chưa chạy test và build. Nói rõ cái gì đã chạy, cái gì chưa kiểm tra được.
- Frontend: mỗi task trong plan có test riêng; các tình huống trong mục "Review Focus" của plan bắt buộc có test.
- Agent: tool và quy tắc cứng test bằng unit test xác định (không gọi LLM). Chất lượng tổng thể (bắt đúng lỗi, trích dẫn sai) đo bằng `evals/`, không đo bằng unit test.
- Mỗi lần sửa prompt, quy tắc hay retrieval mà có thể làm đổi kết quả, chạy eval và ghi lại chỉ số trước/sau (khi bộ eval đã tồn tại).

## 12. Quy trình làm việc

- **Mỗi phiên làm một mảng.** Phiên frontend không bàn kiến trúc backend, và ngược lại. Gặp câu hỏi ngoài mảng đang làm thì ghi vào tài liệu của mảng đó (ví dụ architecture-notes) và báo người dùng, không tự giải quyết.
- **Spec trước, plan sau, code sau cùng.** Tính năng mới đi theo: brainstorm → spec trong `docs/superpowers/specs/` → người dùng duyệt → plan trong `docs/superpowers/plans/` → triển khai theo plan.
- Spec ghi ngày và dòng trạng thái ở đầu (`Trạng thái: đã duyệt (YYYY-MM-DD)` hoặc "chưa chốt"). Chỉ triển khai theo spec đã duyệt.
- Khi triển khai theo plan: đánh dấu `- [x]` từng bước đã xong; plan sai so với thực tế thì sửa plan và nói với người dùng, không lặng lẽ làm khác.
- Quyết định pháp lý (một điều khoản có sai luật không, ngưỡng nào áp dụng) do người dùng duyệt. Agent lập trình đề xuất kèm nguồn, không tự chốt.

## 13. Git

- Nhánh chính là `main`. Làm việc lớn trên nhánh riêng.
- Commit theo Conventional Commits, message tiếng Anh, ví dụ `docs: add architecture spec`, `feat(frontend): add report panel`, `fix(rules): handle percent with comma decimal`.
- Mỗi commit một thay đổi có nghĩa. Không commit `.env`, `node_modules/`, `dist/`, `.superpowers/`, hợp đồng thật.
- Chỉ commit hoặc push khi người dùng yêu cầu.

## 14. Viết tài liệu

- Tiếng Việt rõ ràng, câu ngắn, giọng trung tính. Không dùng emoji trong README, spec, plan (emoji chỉ xuất hiện khi mô tả chính giao diện có emoji).
- Ưu tiên bảng và danh sách cho thông tin tra cứu, văn xuôi cho lý do.
- Mọi khẳng định pháp lý kèm số hiệu văn bản và điều luật; mọi thông tin hiệu lực kèm ngày tra cứu.
- Khi thông tin trong file này cũ đi (trạng thái, lệnh, quyết định kiến trúc), sửa file này trong cùng thay đổi.

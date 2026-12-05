# Kiến trúc tổng thể

Ngày: 2026-12-04
Trạng thái: bản nháp, chờ duyệt. Tổng hợp từ các spec đã duyệt; không đưa ra quyết định mới.

Tài liệu này là **bản đồ**: các khối của hệ thống, các khối bên trong agent và đường đi của tools qua từng bước, cách chúng nối với nhau, và các luồng chính (một lượt chạy, SSE, nối lại, đánh thức máy chủ). Chi tiết thiết kế nằm trong spec. Tên lớp và hàm bên trong agent (`RunContext`, `ToolRunner`, `run_tool_loop`…) lấy theo [plan agent](superpowers/plans/2026-12-03-agent.md); plan đổi tên thì sửa ở đây. Khi tài liệu này khác spec, **spec đúng**; sửa tài liệu này cho khớp.

| Spec nguồn | Trạng thái | Phần |
|---|---|---|
| [Agent](superpowers/specs/2026-12-03-agent-design.md) | Đã duyệt 2026-12-03 | Bên trong một lượt chạy: B1–B5, tools, LLM client, prompt, guardrail, `Finding`, sự kiện |
| [Backend](superpowers/specs/2026-12-04-backend-design.md) | Đã duyệt 2026-12-04 | API, SSE, nối lại, lưu trữ, quota, đánh thức, triển khai |
| [Frontend](superpowers/specs/2026-12-03-frontend-chat-design.md) | Đã duyệt 2026-12-03 | Giao diện chat, panel báo cáo, banner đánh thức |
| [Kho luật & retrieval](superpowers/specs/2026-12-04-law-retrieval-design.md) | Đã duyệt 2026-12-04 (bản sửa: đủ 18 văn bản README §4) | Nạp `laws/`, đồng bộ vào pgvector, `HybridLawStore` |
| [Quy tắc](superpowers/specs/2026-12-04-rules-design.md) | Đã duyệt 2026-12-04 | `rules/`, `checklists/`, `YamlRulesEngine`: code trích dữ kiện, LLM chỉ ra đoạn khi code không tìm thấy, code so ngưỡng |
| [Eval](superpowers/specs/2026-12-04-eval-design.md) | Đã duyệt 2026-12-04 | Dataset có đáp án, bộ chạy `src/evals/` gọi `run_agent` ngoài API, chấm code + giám khảo LLM, `LangfuseTraceSink`, `samples/` |

[`superpowers/specs/2026-12-03-architecture-notes.md`](superpowers/specs/2026-12-03-architecture-notes.md) chỉ còn giá trị lịch sử.

## 1. Mục đích

Người đọc (người xem CV, agent lập trình, chính tác giả) cần nắm toàn hệ thống trong 5 phút mà không phải đọc ba spec dài. Tài liệu trả lời:

- Có những khối nào, mỗi khối nằm ở thư mục nào, spec nào quyết định nó.
- Một lượt chạy đi qua những khối nào, theo thứ tự nào.
- Sự kiện đi từ agent tới trình duyệt thế nào, và vì sao không mất sự kiện khi mất kết nối hay khi máy chủ ngủ.
- Nội dung hợp đồng được phép nằm ở đâu.

## 2. Phạm vi

**Có trong tài liệu này**

- Sơ đồ khối và trách nhiệm từng khối.
- Kiến trúc bên trong agent: các khối của `run_agent`, dữ liệu và tools đi qua B1→B5, một lần gọi tool, vòng lặp tool use.
- Luồng: tạo session và lượt chạy, SSE, nối lại, phát lại, đánh thức, lượt chạy mồ côi, hỏi tiếp và chạy lại.
- Ranh giới dữ liệu nhạy cảm và lớp guardrail ở từng khối.

**Không có** (xem chỗ khác)

- Công nghệ và thư viện cụ thể: [`tech-stack.md`](tech-stack.md).
- Schema đầy đủ của sự kiện, `Finding`, bảng Postgres, mã lỗi: spec agent mục 6.2, 13, 14; spec backend mục 7, 10.
- Logic kiểm tra pháp lý (L1–L5, B1–B5 nhóm): README §2.

## 3. Sơ đồ khối

```mermaid
flowchart LR
    U["Trình duyệt"] -->|"tải trang"| SPA["Host tĩnh: SPA"]
    U -->|"fetch + X-Client-Id"| API

    subgraph BE["Backend: FastAPI, 1 tiến trình, container free"]
        API["api/: REST + SSE"]
        RUNS["runs/: RunManager, Broadcaster"]
        QUOTA["quota/: trần theo id, IP, hệ thống"]
        JOBS["jobs/: dọn 7 ngày, run mồ côi"]
        STORE["storage/: Store"]
        AGENT["agent/: run_agent B1-B5, QA"]
        TOOLS["tools/: 8 tool"]
        LLM["llm/: LLMClient"]
        GR["guardrails/"]
        REP["report/"]
        RET["retrieval/: LawStore"]
        RE["rules_engine/: RulesEngine, Checklists"]
    end

    API --> RUNS
    API --> QUOTA
    API --> STORE
    API -->|"popover điều luật"| RET
    RUNS -->|"asyncio.Task"| AGENT
    RUNS -->|"PersistingSink"| STORE
    JOBS --> STORE
    QUOTA --> STORE
    AGENT --> TOOLS
    AGENT --> LLM
    AGENT --> GR
    AGENT --> REP
    TOOLS --> RET
    TOOLS --> RE
    RET -->|"pgvector + bảng law_*"| PG
    RET -->|"embed truy vấn"| CF["Cloudflare Workers AI bge-m3"]
    LAWS[("laws/ YAML")] -.->|"sync_db.py, chạy tay"| PG
    RE --> RULES[("rules/, checklists/")]
    LLM -->|"API tương thích OpenAI"| PROV["Provider LLM có gói free"]
    LLM -->|"UsageStore: RPM/RPD"| STORE
    STORE --> PG[("Postgres bên ngoài")]
```

| Khối | Trách nhiệm | Thư mục | Mã harness | Spec |
|---|---|---|---|---|
| SPA | Màn Rà soát mới, chat, khối tiến trình, panel báo cáo, banner đánh thức; dựng trạng thái từ sự kiện bằng reducer | `frontend/` | — | Frontend mục 5, 6 |
| API | REST cho session, SSE cho lượt chạy, kiểm tra đầu vào, CORS, log chỉ metadata | `src/api/` | H8, H13 | Backend mục 6, 7, 14 |
| RunManager, Broadcaster | Chạy `run_agent` thành task nền; ghi sự kiện vào DB rồi đẩy tới các kết nối SSE | `src/runs/` | H8 | Backend mục 8.2 |
| Quota | Trần lượt chạy theo id, IP, toàn hệ thống; kiểm dung lượng provider trước khi chạy | `src/quota/` | H7, H13 | Backend mục 9 |
| Jobs | Dọn dữ liệu quá 7 ngày; đánh dấu run mồ côi khi khởi động | `src/jobs/` | H9 | Backend mục 8.4, 11 |
| Store | Mọi trạng thái: session, run, sự kiện, file, snapshot, trace, bộ đếm | `src/storage/` | H9 | Backend mục 10 |
| Agent | Giữ thứ tự B1→B5 và quyết định cuối; vòng lặp tool use trong B3, B4, QA; ngân sách; phát sự kiện | `src/agent/` | H2, H8 | Agent mục 5, 7, 8, 14 |
| Tools | 8 hàm thuần có input/output Pydantic; LLM chỉ gọi được `search_law`, `get_article` | `src/tools/` | H4 | Agent mục 9 |
| LLMClient | Một cửa cho mọi lời gọi LLM: định tuyến theo `purpose`, chuyển provider, giới hạn tốc độ, chặn `trains_on_data` với upload, đếm token | `src/llm/` | H1, H12 | Agent mục 10 |
| Prompt | File Markdown + Jinja2 có `version`, file khóa hash | `src/prompts/` | H3 | Agent mục 11 |
| Guardrails | Bọc dữ liệu không tin cậy, kiểm trích dẫn, kiểm căn cứ, lọc `summary` | `src/guardrails/` | H7 | Agent mục 12 |
| Report | Schema `Finding`, `Report`; dựng và sắp xếp báo cáo; bản Markdown | `src/report/` | H10 | Agent mục 13 |
| LawStore | Tìm (BM25 + pgvector, RRF) và lấy điều luật, **chỉ trả bản có hiệu lực tại ngày hỏi** | `src/retrieval/`, `laws/`, bảng `law_*` | H5 | Agent mục 9.3; Kho luật mục 8, 9 |
| RulesEngine, Checklists | Trích dữ kiện (số, tiền, thời hạn, cụm từ) bằng code, nhận dữ kiện LLM chỉ ra sau khi kiểm nguyên văn, chạy `condition` của quy tắc YAML; trả điều khoản cần có theo loại hợp đồng và vai trò | `src/rules_engine/`, `rules/`, `checklists/` | H6 | Agent mục 9.3; Quy tắc mục 7, 11 |

Ba ràng buộc định hình cả sơ đồ:

1. **Một tiến trình** (`uvicorn --workers 1`). `Broadcaster` nằm trong bộ nhớ, nên không chạy được nhiều instance. Đổi lại không cần hàng đợi ngoài hay worker riêng (backend mục 4).
2. **Không dùng ổ đĩa container.** Máy free mất ổ đĩa khi ngủ hoặc khởi động lại, nên mọi trạng thái nằm trong Postgres bên ngoài, kể cả file upload và bộ đếm RPM/RPD của provider (backend mục 3, 5, 9).
3. **Agent không biết gì về HTTP.** Agent chỉ nhận `RunInput`, phát `AgentEvent` vào `EventSink`, trả `RunResult`. Cùng một agent chạy được qua API, qua CLI (eval, sinh fixture) và trong test với `FakeLLM` (agent mục 6).

## 4. Luồng một lượt chạy `initial`

```mermaid
sequenceDiagram
    autonumber
    participant B as Trình duyệt
    participant A as api/
    participant Q as quota/
    participant R as runs/
    participant G as run_agent
    participant D as Postgres

    B->>A: POST /api/sessions, sample_id hoặc file hoặc text, role
    A->>D: INSERT sessions, session_sources nếu upload
    A-->>B: 201 session_id
    B->>A: POST /api/sessions/ID/runs, kind = initial
    A->>D: session thuộc client_hash? có run running?
    A->>Q: quota ngày và dung lượng provider
    Q->>D: INSERT ... ON CONFLICT DO UPDATE, cùng transaction tạo run
    A->>D: INSERT runs, status = running, report_version
    A->>R: start(run)
    R->>G: asyncio.Task, không gắn với request HTTP
    A-->>B: 200 text/event-stream
    loop mỗi AgentEvent
        G->>D: PersistingSink ghi run_events(run_id, seq)
        G->>R: đẩy vào Broadcaster
        R-->>B: event, id = seq, data = dòng JSONL
    end
    G-->>R: RunResult: status, report, stats, snapshot
    R->>D: runs.status, finished_at, run_snapshots
    R-->>B: đóng luồng sau run_finished hoặc error
```

Thứ tự kiểm tra trước khi chạy (backend mục 8.1): session thuộc id hiện tại (`404`) → không có run đang chạy (`409 run_in_progress`) → `kind` hợp lệ với snapshot đã có (`409 invalid_run_kind`) → quota (`429`) → còn provider phục vụ được (`429`). Quota bị trừ ngay khi run bắt đầu, kể cả khi run lỗi sau đó.

Bên trong `run_agent` (ô `G` ở sơ đồ trên): mục 5.

## 5. Kiến trúc bên trong agent

Nguyên tắc (agent mục 5): **code giữ khung và quyết định cuối; LLM tự quyết bên trong khung.** Code chạy B1→B5 theo thứ tự cố định. LLM chỉ có vòng lặp tool use thật trong B3, B4 và QA; ở B1, B2, B5 LLM được gọi một lần, trả JSON, không có tool.

### 5.1. Các khối của `run_agent`

```mermaid
flowchart TB
    IN["RunInput"] --> RA["run_agent: runner.py"]
    RA --> CTX["RunContext: findings, fallbacks, incomplete_reasons"]

    subgraph STEPS["Bước: agent/steps/"]
        B1["b1.py"] --> B2["b2.py"] --> B3["b3.py"] --> B4["b4.py"] --> B5["b5.py"]
        QA["qa.py"]
    end

    RA -->|"initial: B1-B5, rerun: B2-B5"| B1
    RA -->|"followup"| QA

    subgraph CORE["Cơ chế dùng chung"]
        LOOP["run_tool_loop: agent/loop.py"]
        TR["ToolRunner + ToolSpec registry: tools/registry.py"]
        LLM["LLMClient: llm/client.py"]
        PS["PromptSet + wrap_clauses: prompts/, guardrails/wrap.py"]
        CF["check_findings: guardrails/citations.py"]
        BR["build_report, render_markdown: report/"]
        BUD["Budget, CancelToken"]
    end

    STEPS -->|"B3, B4, QA"| LOOP
    STEPS -->|"code gọi tool, by = code"| TR
    STEPS -->|"B1, B2, B5: 1 lời gọi JSON"| LLM
    STEPS --> PS
    B5 --> CF
    B5 --> BR
    LOOP -->|"LLM gọi tool, by = llm"| TR
    LOOP --> LLM
    TR --> BUD
    LLM --> BUD

    subgraph OUT["Ra ngoài agent, thay được trong test"]
        TOOLS["8 tool: tools/"]
        STORES["LawStore, RulesEngine, Checklists"]
        AD["ChatAdapter: OpenAI-compat hoặc FakeLLM"]
        EM["Emitter gán seq, rồi EventSink"]
        TS["TraceSink"]
    end

    TR --> TOOLS
    TOOLS --> STORES
    LLM --> AD
    TR -->|"tool_call, tool_result"| EM
    STEPS -->|"step_*, metadata, finding..."| EM
    TR --> TS
    LLM --> TS
```

| Khối | File | Trách nhiệm |
|---|---|---|
| `run_agent` | `agent/runner.py` | Điểm vào. Phát `run_started`; chọn nhánh theo `kind`; gọi `cancel.raise_if_cancelled()` và `budget.check_time()` trước mỗi bước và mỗi lô; đổi lỗi thành sự kiện `error`; trả `RunResult` kèm `snapshot` |
| `RunContext` | `agent/context.py` | Trạng thái một lượt chạy: `emitter`, `budget`, `runner`, `tool_ctx`, `findings`, `fallbacks`, `incomplete_reasons`. `ctx.step(...)` phát cặp `step_started`/`step_finished` |
| `ToolContext` | `tools/registry.py` | Dữ liệu tool đọc chung: `signed_date`, `contract_text`, `clauses`, `topics`, `metadata`, `provenance`. Ngày lấy từ đây, không phải tham số, nên LLM không đổi được ngày tra luật |
| Các bước | `agent/steps/b1.py` … `b5.py`, `qa.py` | Mỗi bước một hàm `run_bN(ctx, ...)`. Bước quyết định gọi tool nào, gọi LLM thế nào, và lọc kết quả của LLM |
| `run_tool_loop` | `agent/loop.py` | Vòng lặp tool use có giới hạn (mục 5.5). Trả `LoopResult` với `stopped` là `final`, `max_iterations`, `max_tool_calls`, `budget` hoặc `llm_error` |
| `ToolRunner` | `tools/registry.py` | Một cửa cho mọi lần gọi tool, dù code hay LLM gọi (mục 5.4) |
| `LLMClient` | `llm/` | Một cửa cho mọi lời gọi LLM: `routing.candidates` chọn provider theo `purpose`, `RateLimiter` giữ RPM/RPD, `ChatAdapter` gọi API, thử lại rồi chuyển provider, validate JSON và sửa đúng 1 lần, trừ `Budget`, ghi trace |
| `PromptSet`, `wrap_clauses` | `prompts/loader.py`, `guardrails/wrap.py` | Ghép `base` + bước + loại hợp đồng; bọc điều khoản trong `<contract_data>` sau khi thay chuỗi giống thẻ |
| `check_findings` | `guardrails/citations.py` | Hàm thuần chạy 6 kiểm tra B5, trả `Decision` (`keep`, `retract`, `downgrade`) |
| `build_report` | `report/build.py`, `report/render_md.py` | Sắp xếp finding, dựng `Report`, bản Markdown kèm dòng miễn trừ trách nhiệm |
| `Budget`, `CancelToken` | `agent/budget.py`, `agent/cancel.py` | Trần lời gọi LLM, tool call, thời gian; token hủy |
| `Emitter`, `EventSink` | `agent/events.py` | Gán `seq` từ 1; `ListSink` (test), `JsonlSink` (CLI), `PersistingSink` (backend) |
| `TraceSink` | `agent/trace.py` | Ghi trace, ném lỗi nếu có khóa cấm (`text`, `content`, `prompt`, `quote`, `query`, `messages`) |

Mọi khối ở hàng "Ra ngoài agent" đi vào qua `AgentDeps` hoặc `run_agent(..., sink, ...)`, nên test thay được bằng `FakeLLM`, `InMemoryLawStore`, `StubRulesEngine`, `StubChecklists`, `ListSink`, `MemoryTraceSink`, không cần mạng (agent mục 6.1, 16).

### 5.2. Dữ liệu và tools qua B1→B5

Hình chữ nhật là tool hoặc việc của code; hình bo tròn là lời gọi LLM (kèm `purpose`).

```mermaid
flowchart TB
    SRC[/"ContractSource: file hoặc văn bản dán"/] --> S1

    subgraph S1["B1 Hiểu hợp đồng"]
        direction LR
        RC["read_contract: đọc, NFC"] --> SC["segment_clauses: c1..cn"] --> EX["extract_metadata"]
        EX --> L1(["b1.metadata: loại HĐ, các bên, ngày ký, nhãn chủ đề"])
        L1 --> AS["code kiểm tra, đặt giả định"]
    end

    subgraph S2["B2 Lập kế hoạch"]
        direction LR
        L2(["b2.plan: chọn điều khoản cần soi"]) --> P2["code bỏ clause_ids lạ, cắt 15 mục"]
    end

    subgraph S3["B3 Sai luật"]
        direction LR
        X3["prepare_facts: code trích dữ kiện"] --> E3(["b3.extract: chỉ ra đoạn code không tìm thấy"])
        E3 --> A3["accept_llm_facts: code đọc lại con số"]
        A3 --> R3["run_rules illegal: L1"] --> G3["get_article cho căn cứ của quy tắc"]
        Q3["search_law tìm sẵn theo điều khoản"] --> L3(["b3.loop: tự gọi search_law, get_article"])
        L3 --> F3["code bỏ L1, bỏ clause ngoài lô"]
    end

    subgraph S4["B4 Bất lợi"]
        direction LR
        C4["get_checklist mỗi bên: thiếu điều khoản"] --> R4["run_rules unfavorable"]
        R4 --> L4(["b4.loop: tự gọi search_law, get_article"])
        L4 --> F4["code kiểm bên chịu thiệt"]
    end

    subgraph S5["B5 Tự kiểm chứng"]
        direction LR
        K5["check_findings: 6 kiểm tra"] --> L5(["b5.critique: phản biện finding Sai luật do LLM tạo"])
        L5 --> W5["write_report"]
    end

    S1 -->|"B1Result: clauses, metadata, topics, assumptions"| S2
    S2 -->|"Plan: items, prefer_laws"| S3
    S3 -->|"finding Sai luật, fallbacks"| S4
    S4 -->|"finding Bất lợi"| S5
    S5 --> REP[/"Report: phiên bản N"/]
```

| Bước | Vào | Code làm | LLM làm | Ra | Sự kiện |
|---|---|---|---|---|---|
| B1 | `ContractSource`, `role`, `upload_date` | `read_contract`, `segment_clauses`; kiểm tra kết quả LLM; đặt giả định theo bảng agent mục 7.1 | `b1.metadata` (thêm lời gọi theo lô 25 điều khoản nếu hợp đồng dài) | `B1Result`; `ToolContext` được điền `signed_date`, `clauses`, `topics`, `metadata` | `metadata`, `assumption` |
| B2 | `B1Result` | Lọc kế hoạch; lấy `prefer_laws` theo loại hợp đồng | `b2.plan` | `Plan` | `step_finished` chỉ có số liệu |
| B3 | `B1Result`, `Plan` | Quy tắc Sai luật cho L1 (`source = rule`); tìm sẵn luật; lọc candidate | `b3.loop` theo lô 3 mục, kết luận L2–L5 kèm `fallback` | Finding Sai luật, `ctx.fallbacks` | `tool_call`, `tool_result`, `finding` |
| B4 | `B1Result`, `Plan`, finding Sai luật | Checklist (`source = checklist`); quy tắc Bất lợi; đổi vai trò thành id bên | `b4.loop`, không lặp lại điều đã nêu ở Sai luật | Finding Bất lợi | `tool_call`, `tool_result`, `finding` |
| B5 | Mọi finding, `provenance` | `check_findings`; áp quyết định; `write_report` | `b5.critique` theo lô 5, nếu còn ngân sách | `Report` | `finding_retracted`, `finding`, `report_ready`, `run_finished` |
| QA | Snapshot, câu hỏi | Đối chiếu trích dẫn `[Điều <số> <số hiệu>]` với `provenance`; thêm dòng miễn trừ | `qa.loop` | Câu trả lời, không tạo báo cáo | `message_delta` |

**`provenance` là sợi dây nối B3, B4 với B5.** Mỗi lần `get_article` tìm thấy điều luật (dù code hay LLM gọi), tool ghi `Article` vào `ToolContext.provenance[(law, article)]`. Kiểm tra thứ 3 ở B5 chỉ chấp nhận căn cứ có trong nhật ký này và còn hiệu lực tại `signed_date`. LLM vì vậy không thể trích một điều luật từ trí nhớ mà lọt qua: thiếu bản ghi thì finding bị hạ xuống Bất lợi (nếu có `fallback`) hoặc bị rút.

### 5.3. Tool nào ở bước nào, ai gọi

| Tool | Chỉ đọc | B1 | B2 | B3 | B4 | B5 | QA | Ghi chú |
|---|---|---|---|---|---|---|---|---|
| `read_contract` | Có | code | | | | | | PDF scan: lỗi `scanned_pdf` tới khi chốt OCR |
| `segment_clauses` | Có | code | | | | | | Không dùng LLM |
| `extract_metadata` | Có | code | | | | | | Bên trong gọi LLM `b1.metadata` |
| `search_law` | Có | | | code, LLM | LLM | | LLM | Ngày lấy từ `ToolContext`, không phải tham số |
| `get_article` | Có | | | code, LLM | LLM | (xem ghi chú) | LLM | Ghi `provenance`. Spec agent mục 9.1 ghi cả B5; plan cho B5 đọc nguyên văn điều luật từ `provenance` thay vì gọi lại |
| `run_rules` | Có | | | code | code | | | Kết quả quyết định vi phạm định lượng |
| `get_checklist` | Có | | | | code | | | |
| `write_report` | Có | | | | | code | | |

- B2 không gọi tool: lọc theo ngày nằm sẵn trong `search_law`, `get_article`, nên không cần bước nào "nhớ" lọc.
- Danh sách tool LLM được thấy ở mỗi bước là `allowed = {"search_law", "get_article"}`. Tool ngoài danh sách bị `ToolRunner` từ chối và trả lỗi cho LLM, vòng lặp chạy tiếp.

### 5.4. Một lần gọi tool

```mermaid
sequenceDiagram
    participant S as Bước hoặc run_tool_loop
    participant TR as ToolRunner
    participant B as Budget
    participant E as Emitter
    participant T as Hàm của tool
    participant TS as TraceSink

    S->>TR: run(name, args, step, by, allowed)
    TR->>B: charge_tool()
    TR->>E: tool_call: call_id, step, by, args_summary
    alt tool lạ, ngoài allowed, hoặc tham số sai
        Note over TR: không chạy tool, ghi lỗi ngắn tiếng Việt
    else hợp lệ
        TR->>T: asyncio.wait_for(fn(ctx, input), timeout_s)
        T-->>TR: output Pydantic, ToolError hoặc quá thời gian
    end
    TR->>E: tool_result: call_id, ok, summary, duration_ms
    TR->>TS: tool, by, step, duration_ms, ok, số kết quả
    TR-->>S: ToolOutcome: ok, output, error
```

- Mọi lần gọi đều có đúng một cặp `tool_call`/`tool_result` cùng `call_id`, kể cả khi bị từ chối. UI nhờ vậy vẽ được khối tiến trình mà không phải đoán.
- `ToolRunner` không bao giờ ném lỗi ra ngoài, trừ `BudgetExhausted` và `Cancelled`.
- `args_summary` do `summarize_args` của từng tool tạo, không chứa nội dung hợp đồng: `get_article` chỉ hiện số hiệu và số điều; `search_law` do LLM gọi chỉ hiện truy vấn khi không trùng 6 từ liên tiếp với hợp đồng (agent mục 9.2).

### 5.5. Vòng lặp tool use (B3, B4, QA)

```mermaid
sequenceDiagram
    participant St as Bước B3, B4 hoặc QA
    participant L as run_tool_loop
    participant C as LLMClient
    participant TR as ToolRunner

    St->>L: purpose, system prompt, user message có wrap_clauses, allowed, result_model
    loop tới khi có kết quả cuối hoặc chạm giới hạn
        L->>C: call(purpose, messages, tools = llm_tool_defs(allowed))
        alt phản hồi có tool_calls
            L->>TR: run(..., by = llm) cho từng tool call
            TR-->>L: output hoặc error
            Note over L: thêm message tool vào hội thoại
        else không có tool_calls
            Note over L: parse JSON theo result_model, sai thì sửa đúng 1 lần
        end
    end
    opt chạm 6 vòng hoặc 10 tool call
        L->>C: gọi thêm 1 lần không kèm tools, yêu cầu trả kết quả cuối
    end
    L-->>St: LoopResult: result, stopped
    Note over St: code lọc candidate, dựng Finding, phát sự kiện
```

- Kết quả cuối của LLM là **candidate**, chưa phải finding. Bước lọc rồi mới dựng `Finding`: B3 bỏ L1 và điều khoản ngoài lô; B4 kiểm id bên chịu thiệt.
- `stopped = llm_error` ở một lô: bỏ lô đó, thêm `batch_failed`, chạy lô tiếp. `stopped = budget`: dừng các lô còn lại, thêm `budget_exhausted`; B5 phần code vẫn chạy (agent mục 14).
- Giới hạn mỗi lô (`loop_max_iterations = 6`, `loop_max_tool_calls = 10`) và mỗi lượt (`max_llm_calls_per_run = 40`, `run_timeout_s = 360`) là giá trị khởi đầu, chỉnh sau khi đo.

## 6. Luồng sự kiện SSE

Giao thức sự kiện là phần người xem CV thấy rõ nhất ở backend, nên giữ bốn bất biến:

1. **Có kiểu.** Mỗi sự kiện là `{"event", "run_id", "seq", "data"}`, đúng dòng JSONL trong `frontend/src/mocks/fixtures/*.jsonl`. Nguồn kiểu: `src/agent/events.py`, `src/report/schema.py` (backend Python) và `frontend/src/lib/events.ts` (frontend).
2. **`seq` do agent gán**, tăng liên tục từ 1 trong mỗi lượt chạy. Backend chỉ lưu và truyền. CLI, eval và backend vì thế dùng chung một thứ tự (agent mục 6.1).
3. **Ghi DB trước, đẩy sau.** `PersistingSink` ghi `run_events` trong một transaction rồi mới đẩy vào `Broadcaster`. Client nối lại không bao giờ thấy lỗ hổng `seq` (backend mục 8.2).
4. **Lượt chạy không phụ thuộc kết nối.** Đóng tab không hủy task. Chỉ xóa session mới hủy lượt chạy.

Định dạng trên dây (backend mục 8.3):

```
event: finding
id: 12
data: {"event":"finding","run_id":"r_...","seq":12,"data":{...}}

: ping
```

- `id` = `seq`, để dùng được header `Last-Event-ID`.
- `: ping` mỗi 15 giây: giữ kết nối qua proxy của nền tảng, và tính là có traffic nên máy không ngủ giữa lượt chạy.
- Frontend đọc bằng `fetch` + `ReadableStream`, vì lượt chạy bắt đầu bằng `POST` có body (`EventSource` chỉ hỗ trợ `GET`).
- Luồng đóng sau sự kiện cuối (`run_finished` hoặc `error`).

## 7. Nối lại và phát lại

```mermaid
sequenceDiagram
    participant B as Trình duyệt
    participant A as api/
    participant R as Broadcaster
    participant D as Postgres

    Note over B: mất kết nối, sự kiện cuối đã nhận có seq = N
    B->>A: GET /api/sessions/ID/runs/RUN/events?after_seq=N
    A->>R: đăng ký subscriber trước
    A->>D: SELECT run_events WHERE seq > N
    A-->>B: gửi các sự kiện từ DB
    R-->>A: sự kiện mới trong hàng đợi
    A-->>B: chỉ gửi sự kiện có seq lớn hơn sự kiện cuối đã gửi
    Note over A,B: run đã xong thì chỉ gửi từ DB rồi đóng
```

- **Đăng ký trước, đọc DB sau.** Nếu đọc DB trước, sự kiện phát ra giữa hai thao tác sẽ mất. Đăng ký trước có thể nhận trùng; lọc theo `seq` loại bản trùng.
- **Subscriber chậm** (hàng đợi đầy 1000 sự kiện) bị ngắt; client nối lại bằng `after_seq`.
- **Mở lại session:** `GET /api/sessions/{id}` trả mọi sự kiện của mọi run. Frontend dựng lại màn hình bằng chính reducer dùng khi stream. Không có API riêng cho "trạng thái hiện tại"; trạng thái luôn là kết quả của việc phát lại sự kiện.

## 8. Đánh thức máy chủ và khởi động

Backend chạy trên nền tảng free: ngủ sau khoảng 15 phút không có request, thức mất khoảng 1 phút, có thể khởi động lại bất kỳ lúc nào (backend mục 3, tra cứu 2026-12-04). Frontend host tĩnh riêng nên trang luôn hiện ngay.

```mermaid
sequenceDiagram
    participant B as SPA
    participant P as Nền tảng free
    participant A as FastAPI
    participant D as Postgres

    B->>P: GET /api/health, timeout 5 s
    Note over P: máy đang ngủ
    Note over B: sau 2 s chưa có phản hồi, hiện banner đánh thức
    P->>A: khởi động container
    A->>D: alembic upgrade head
    A->>D: run còn running thành interrupted, thêm sự kiện error
    A->>D: dọn session quá 7 ngày
    B->>A: GET /api/health, lặp mỗi 3 s, tối đa 120 s
    A-->>B: status ok
    B->>A: GET /api/config
    A-->>B: upload_enabled, giới hạn, quota còn lại
    Note over B: mở khóa nút chạy mẫu và danh sách session
```

- `/api/health` không chạm DB, để trả lời được ngay khi tiến trình lên.
- Quá 120 giây: "Máy chủ chưa phản hồi" kèm nút Thử lại (backend mục 12, frontend mục 5.5).
- **Lượt chạy mồ côi:** khi khởi động, mọi run `running` thuộc tiến trình cũ đã mất. Backend ghi thêm `error {code: "interrupted", retryable: true}` với `seq` kế tiếp và đặt `status = interrupted`. Finding đã phát vẫn giữ; frontend hiện "chưa hoàn tất" và nút Thử lại (backend mục 8.4).
- **Dọn dữ liệu:** khi khởi động và mỗi 60 phút. Máy ngủ thì không dọn, cũng không cần: lần thức sau dọn ngay (backend mục 11).
- Script ping giữ máy thức là tùy chọn vận hành, không nằm trong code mặc định.

## 9. Hỏi tiếp và chạy lại

| `kind` | Điều kiện | Agent chạy | Kết quả |
|---|---|---|---|
| `initial` | Session chưa có snapshot | B1→B5 | Báo cáo v1, snapshot |
| `followup` | Có snapshot | Bước `QA`: vòng lặp `qa.loop`, trả lời qua `message_delta` | Không tạo phiên bản báo cáo, không tạo snapshot |
| `rerun` | Có snapshot | Áp `edits`, B1 chỉ phát lại `metadata`/`assumption`, chạy lại B2→B5 | Báo cáo phiên bản mới (đầy đủ, không phải phần chênh lệch), snapshot mới |

- **Snapshot** (`RunResult.snapshot`, bảng `run_snapshots`) chứa văn bản đã chuẩn hóa, điều khoản, metadata, giả định, chủ đề, báo cáo. `previous` của run sau luôn là snapshot gần nhất của session (backend mục 8.5).
- "Thử lại" sau lỗi: hỏng trước B1 thì gửi lại `initial`; hỏng sau B1 thì gửi `rerun` không kèm sửa đổi.
- Số phiên bản báo cáo do backend cấp; run hỏng trước `report_ready` không giữ số, nên không có lỗ hổng v1, v3.

## 10. Ranh giới dữ liệu nhạy cảm

Nội dung hợp đồng là dữ liệu nhạy cảm và không tin cậy (`CLAUDE.md` mục 7).

| Nơi | Được chứa nội dung hợp đồng | Ghi chú |
|---|---|---|
| `session_sources` | Có | File upload (`bytea`) hoặc văn bản dán. Hợp đồng mẫu đọc từ image, không lưu |
| `run_snapshots` | Có | Cần cho `followup`, `rerun` |
| `run_events` | Có, giới hạn | Trích dẫn trong `finding`, `metadata`, `message_delta`: thứ người dùng cần xem lại |
| `sessions.title` | Có, giới hạn | Tóm tắt từ `metadata.title`; chỉ lưu DB, không log |
| Prompt gửi provider LLM | Có | Bọc trong `<contract_data>`; provider `trains_on_data` không nhận upload, trừ khi bật cờ `UPLOAD_ALLOW_TRAINING_PROVIDERS` (frontend chỉ hiện dòng thông báo, không checkbox) |
| `args_summary`, `summary` của sự kiện | Không | Chỉ số liệu, số hiệu văn bản, số điều |
| `traces` | Không | Lọc khóa cấm `text`, `content`, `prompt`, `quote`, `query`, `messages` |
| Log, thông báo lỗi | Không | Log chỉ route template, status, thời gian, mã lỗi; không `str(exc)` |
| `console.log` frontend, analytics | Không | |

- Mọi bảng con có `ON DELETE CASCADE` theo `sessions.id`. Xóa session là một câu `DELETE`; không còn bản nào ở chỗ khác.
- Mọi truy vấn lọc theo `client_hash` (SHA-256 của `X-Client-Id`). Session của id khác trả `404`, không phải `403`.

## 11. Guardrail theo lớp

Quy tắc nào kiểm được bằng code thì thực thi bằng code; prompt chỉ là lớp phụ.

| Lớp | Ở đâu | Guardrail | Spec |
|---|---|---|---|
| Vận hành, trước agent | `api/`, `quota/` | Kiểm MIME bằng magic bytes, giới hạn 2 MB/30 trang, trần quota, rate limit theo phút, CORS | Backend mục 7.2, 9, 14 |
| Đầu vào | `agent/` B1, `guardrails/wrap.py` | NFC; bọc `<contract_data>`; thay chuỗi giống thẻ trong hợp đồng | Agent mục 11, 12 |
| Trong vòng lặp | `tools/registry.py`, `agent/budget.py`, `llm/` | Chỉ tool trong danh sách của bước; validate tham số; ngân sách; LLM không tạo L1; chặn `trains_on_data` | Agent mục 9.2, 10, 14 |
| Đầu ra | `agent/` B5, `guardrails/` | 6 kiểm tra code; phản biện bằng LLM; đối chiếu trích dẫn trong câu trả lời hỏi tiếp; dòng miễn trừ trách nhiệm | Agent mục 7.5, 8, 12 |
| Vận hành, sau agent | `storage/`, middleware log | Trace và log chỉ metadata; xóa thật | Backend mục 10, 14 |

Hai tool duy nhất LLM gọi được đều **chỉ đọc**. Nếu hợp đồng chèn lệnh vào prompt, hậu quả tệ nhất là một finding sai, và B5 lọc finding sai bằng code.

## 12. Phần chưa chốt

| Câu hỏi | Ảnh hưởng tới kiến trúc | Nơi quyết định |
|---|---|---|
| Ngày hiệu lực các văn bản chưa có ngày trong README; số hiệu gốc Luật Sở hữu trí tuệ; cấu trúc HTML và chú thích sửa đổi trên vbpl.vn; phiên bản pgvector thật trên Neon | Chỉ dữ liệu và cấu hình bên trong `LawStore` | Kho luật mục 16 |
| Con số "cần kiểm" của quy tắc đợt 2, nội dung checklist, danh sách cụm từ mơ hồ | Chỉ dữ liệu trong `rules/`, `checklists/` | Quy tắc mục 13.1, 16 |
| Mẫu chính thức cho từng loại hợp đồng; hạn mức và chia sẻ trace của Langfuse Cloud; provider giám khảo | Chỉ dữ liệu `evals/` và cấu hình `TraceSink`, định tuyến `eval.judge` | Eval mục 16 |
| Danh sách provider free và cờ `trains_on_data` | Chỉ cấu hình `config/llm.yaml` | Người dùng, khi cấu hình |
| OCR cho PDF scan | Bên trong `read_contract`; hiện trả lỗi `scanned_pdf` | Agent mục 19 |
| Host cụ thể cho backend và frontend | Chỉ triển khai; yêu cầu ở backend mục 3, 12 | Người triển khai |

Trước khi có kho luật thật, agent và endpoint điều luật dùng `InMemoryLawStore` với luật giả `01/2026/TEST`. Demo công khai chỉ triển khai khi đã có kho luật thật (backend mục 15.1).

## 13. Bảo trì tài liệu này

- Spec mới được duyệt, hoặc spec cũ đổi một khối hay một luồng ở đây: sửa tài liệu này trong cùng thay đổi.
- Chỉ ghi tóm tắt và link. Không chép bảng schema, mã lỗi hay giá trị cấu hình từ spec sang đây; trỏ tới mục của spec.
- Sơ đồ viết bằng Mermaid để GitHub hiển thị được. Nhãn trong sơ đồ dùng tiếng Việt có dấu, tên định danh giữ nguyên tiếng Anh.

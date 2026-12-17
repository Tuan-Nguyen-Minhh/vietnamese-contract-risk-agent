# Handoff — trạng thái và thứ tự việc tiếp theo

Ngày lập: 2026-12-17. Tài liệu này dành cho agent làm việc ở phiên sau: đọc file này trước khi làm tiếp để biết đã có gì, cái gì đang dở và nên làm gì theo thứ tự nào. Nguồn sự thật chi tiết vẫn là `CLAUDE.md`, các spec/plan trong `docs/superpowers/`, ledger `.superpowers/sdd/` và git.

## 1. Trạng thái tổng quan (đã kiểm chứng 2026-12-17)

| Mảng | Trạng thái | Còn lại |
|---|---|---|
| Frontend | Xong 58/58 step, đã merge `main`; chạy mock MSW, **chưa nối backend thật** | Nối API thật khi backend deploy |
| Agent | Xong 49 step code, đã chạy provider thật 2026-12-16 (exit 0 qua B1–B5) | 19 dòng checkbox "Commit ..." trong plan agent chưa tick (chỉ là sổ sách) |
| Backend | Xong 34/34 step code; **chưa deploy**, mặc định vẫn dùng fixture giả | Deploy, bật demo mẫu, nối frontend |
| Kho luật / retrieval | Đủ 18/18 văn bản, 9.398 đoạn đã sync Neon (73 MB); 149 câu `reviewed` + 10 câu `must_not` trong `evals/retrieval/queries.yaml` | Plan law-retrieval Step 6–9 |
| Quy tắc / checklist | 3 quy tắc đợt 1 (`rules/illegal/TM-301-PENALTY-CAP.yaml`, 2 quy tắc unfavorable); `checklists/` trống | Plan rules Task 10–11 (cần người dùng duyệt pháp lý) |
| Eval | Có code Task 1–11; 12 hợp đồng (mb/ld/dv + clean) đã soạn nhưng **cả 41 nhãn còn `draft`**; thiếu `tm-`/`tt-`/`vay-` và `rb-01..03`; `evals/judge/calibration.yaml` trống; chưa có baseline | Plan eval Task 12–15 |
| Kiểm chứng | `pytest`: 1328 passed, 46 skipped; `mypy`: sạch 130 file; `ruff`: sạch | Chạy lại sau mỗi thay đổi |

### Lưu ý môi trường

- Máy Windows: `uv run pytest` / `uv run mypy` có thể báo `uv trampoline failed to canonicalize script path`. Dùng:
  - `.venv/Scripts/python.exe -m pytest -q`
  - `.venv/Scripts/python.exe -m mypy`
  - `uv run ruff check .` (vẫn chạy được)
- `.env` và `config/llm.yaml` nằm trong máy, không commit. Neon/Cloudflare dùng khóa trong `.env`.
- HNSW migration `0003_law_hnsw` **đã được áp lên Neon** ngày 2026-12-16 (`alembic upgrade head` exit 0; EXPLAIN có `Index Scan using ix_law_chunks_embedding_hnsw`).

## 2. Việc các phiên trước đã làm

- **Claude Code (2026-12-03 → 12-06):** viết README, CLAUDE.md, `docs/architecture.md`, `docs/tech-stack.md`, toàn bộ spec + plan (frontend, agent, backend, law-retrieval, rules, eval); triển khai frontend (PR #1, #2), agent (PR #3), backend Task 1–9; chọn 5 provider LLM free; bắt đầu law-retrieval Task 1–6; merge nhánh rules.
- **Opencode (2026-12-06 → 12-16):** hoàn tất law-retrieval Task 7–11, nạp 18 văn bản và sync Postgres; viết code eval Task 1–11; làm dở eval Task 12 (12 hợp đồng + 9 phiếu review + frames + coverage.yaml); cập nhật CLAUDE.md mục 2; sửa `evals/retrieval/queries.yaml` lên 149 câu reviewed; đo recall baseline; thêm HNSW; điều tra độ trễ embedding Cloudflare.
- **Session cuối 2026-12-16 tối:** đo embedding `bge-m3` trên Cloudflare mất **7–11 giây/lời gọi** (8 lời gọi song song ~9,8 giây so với 25,1 giây tuần tự). Đã thảo luận các hướng xử lý nhưng **chưa chốt phương án, chưa sửa code**. Đây là câu hỏi còn treo.

## 3. Thay đổi chưa commit (tính đến 2026-12-17)

Nhánh hiện tại `feat/law-retrieval` (hơn `main` 2 commit: `02b4529`, `36bdf63`). Working tree có 72 mục chưa commit, gồm:

- **HNSW:** `migrations/versions/0003_law_hnsw.py` (mới), `src/retrieval/repo.py` (`HNSW_SESSION_SETTINGS`, `SET LOCAL hnsw.iterative_scan='strict_order'`, `hnsw.ef_search=100`), `src/retrieval/tables.py` (khai báo index), `tests/retrieval/test_repo_contract.py` (test migration 0002/0003 + GUC).
- **Tài liệu:** `CLAUDE.md` (cập nhật trạng thái), `docs/superpowers/specs/2026-12-04-law-retrieval-design.md`, `docs/superpowers/plans/2026-12-04-law-retrieval.md` (thêm Step 7b), `docs/tech-stack.md`.
- **Retrieval queries + kết quả:** `evals/retrieval/queries.yaml` (149 reviewed, 10 must_not), `evals/retrieval/review/` (18 phiếu + INDEX + 5 proposals), `evals/results/retrieval-2026-12-16.json`.
- **Eval dataset Task 12:** `evals/datasets/contracts/{mb,ld,dv}-01..03`, `clean-01..03`, `evals/datasets/coverage.yaml`, `evals/datasets/frames/`, `docs/eval/review/` (9 phiếu).

Chưa commit vì CLAUDE.md §13 quy định chỉ commit khi người dùng yêu cầu.

## 4. Số liệu retrieval hiện có

Baseline 2026-12-16 (`evals/results/retrieval-2026-12-16.json`, 149 câu reviewed, tokenizer `syllable_bigram@1`, trước HNSW):

| mode | recall@5 | recall@10 | MRR | must_not vi phạm | dense p95 |
|---|---|---|---|---|---|
| bm25 | 0.752 | 0.786 | 0.671 | 0 | — |
| dense | 0.897 | 0.959 | 0.816 | 0 | ~1.802 ms |
| hybrid | 0.903 | 0.945 | 0.814 | 0 | ~1.799 ms |

Probe HNSW sau đó (145 câu có `expected`, raw asyncpg, 6 worker):

- `seq_exact`: r@10 = 0.9586; `hnsw strict ef=40`: 0.9517; `ef=60/100`: **0.9586 (bằng exact)**; luôn đủ 50 dòng.
- Dense query ấm ~240 ms/câu (so với ~1,8 giây khi quét tuần tự), 145 câu ~73 giây.
- Chưa chạy lại `scripts.eval_retrieval` chính thức sau HNSW để ghi số vào file kết quả/README.

Điểm yếu recall: BLDS `91/2015/QH13` (r@10 hybrid ~0.75), `143/2025/QH15` (~0.67).

## 5. Thứ tự việc tiếp theo (đề xuất)

| Ưu tiên | Việc | Ghi chú |
|---|---|---|
| 0 | **Chốt và commit working tree** thành các commit nhỏ trên `feat/law-retrieval`: (a) HNSW + migration + test + docs, (b) `queries.yaml` + review INDEX + results, (c) dataset eval Task 12 + review sheets | Cần người dùng cho phép commit. Không để mất việc đang dở |
| 1 | **Hoàn tất plan law-retrieval Step 6–9:** chốt cross-doc/coverage (Step 6), quét `prefer_bonus` hoặc ghi rõ hoãn (Step 7), chạy lại `eval_retrieval` sau HNSW và ghi số vào spec §16 + README (Step 7b, Step 8), tick plan, cập nhật CLAUDE.md, chạy test/ruff/mypy cuối (Step 9), merge vào `main` | Step 7/7b có thể ghi rõ phần đã làm và phần hoãn; `must_not_violations` phải bằng 0 |
| 2 | **Xử lý embedding chậm (~8 giây/lần `search_law`):** dùng chung `httpx.AsyncClient` keep-alive, đặt deadline tổng + bỏ retry dài ở đường query, cache/pre-warm câu demo, gom batch/dedupe `search_law`; đo lại rồi mới cân nhắc đổi provider/model | Ảnh hưởng trực tiếp thời gian chạy agent và trải nghiệm demo. Đây là việc còn treo từ session 2026-12-16 |
| 3 | **Eval Task 12:** người dùng duyệt 9 phiếu `docs/eval/review/*.md` (41 nhãn) → chuyển `reviewed` → commit batch 1 → chạy `run --split dev --repeats 3 --trace-content`, triage, chốt baseline, thêm bảng eval vào README, promote 3 hợp đồng mẫu vào `samples/` | Không phụ thuộc quy tắc đợt 2; tạo bằng chứng chất lượng cho CV |
| 4 | **Rules Task 10–11:** viết `docs/legal-review/2026-12-rules-batch2.md` kèm nguồn vbpl, người dùng duyệt → viết 5–6 quy tắc đợt 2 + 3 checklist → `validate.py --strict` → commit | Quyết định pháp lý phải do người dùng duyệt (CLAUDE.md §12) |
| 5 | **Eval Task 13–15:** bổ sung `tm-`/`tt-`/`vay-`, `clean`, `rb`; duyệt nhãn; điền `evals/judge/calibration.yaml`; chạy lại eval + baseline đầy đủ | Chờ rules đợt 2 cho coverage checklist |
| 6 | **Deploy backend + nối frontend thật:** deploy backend (nền tảng free + Neon), bật demo mẫu, đổi frontend từ MSW sang API thật, smoke test bằng `samples/`, cập nhật link demo + bảng eval vào README | Mục tiêu cuối của repo |
| 7 | **Dọn sổ sách:** tick 19 dòng commit còn sót trong `docs/superpowers/plans/2026-12-03-agent.md`, cập nhật trạng thái cuối, xoá worktree/nhánh cũ nếu không dùng | Không ảnh hưởng code |

## 6. Việc cần người dùng quyết

1. Cho phép commit các thay đổi đang có (và push/merge vào `main` khi nào).
2. Duyệt 41 nhãn eval batch 1 và phiếu pháp lý rules đợt 2.
3. Chọn hướng xử lý embedding chậm: deadline + fallback BM25 + cache/pre-warm, hay đổi provider/model (nếu đổi model phải re-sync toàn bộ 9.398 đoạn và đo lại recall).
4. Thời điểm deploy backend.

## 7. Lệnh kiểm chứng nhanh

```powershell
.venv/Scripts/python.exe -m pytest -q          # 1328 passed, 46 skipped (khi không có TEST_DATABASE_URL)
.venv/Scripts/python.exe -m mypy               # sạch 130 file
uv run ruff check .                            # sạch
uv run python -m src.evals.cli validate        # chỉ còn warning
uv run python scripts/rules/validate.py        # 0 lỗi
uv run python -m scripts.eval_retrieval        # đo recall (cần .env, Neon, Cloudflare; chạy lâu)
```

Quy trình cho tính năng mới (superpowers): brainstorm → spec trong `docs/superpowers/specs/` → người dùng duyệt → plan trong `docs/superpowers/plans/` → triển khai theo plan; ledger tiến độ ghi trong `.superpowers/sdd/`.

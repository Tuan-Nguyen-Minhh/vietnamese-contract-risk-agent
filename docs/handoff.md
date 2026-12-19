# Handoff — trạng thái và thứ tự việc tiếp theo

Ngày lập: 2026-12-17. Tài liệu này dành cho agent làm việc ở phiên sau: đọc file này trước khi làm tiếp để biết đã có gì, cái gì đang dở và nên làm gì theo thứ tự nào. Nguồn sự thật chi tiết vẫn là `CLAUDE.md`, các spec/plan trong `docs/superpowers/`, ledger `.superpowers/sdd/` và git. Cập nhật cuối: 2026-12-19 (đã commit kết quả sau HNSW, bổ sung + kiểm chứng Step 6 phủ đủ L1–L5/B1–B5 + 23 cross_doc + hỗ trợ `--use-prefer-laws`; đính chính nguyên nhân gốc của độ trễ ~7,2s).

## 1. Trạng thái tổng quan (đã kiểm chứng 2026-12-17)

| Mảng | Trạng thái | Còn lại |
|---|---|---|
| Frontend | Xong 58/58 step, đã merge `main`; chạy mock MSW, **chưa nối backend thật** | Nối API thật khi backend deploy |
| Agent | Xong 49 step code, đã chạy provider thật 2026-12-16 (exit 0 qua B1–B5) | 19 dòng checkbox "Commit ..." trong plan agent chưa tick (chỉ là sổ sách) |
| Backend | Xong 34/34 step code; **chưa deploy**, mặc định vẫn dùng fixture giả | Deploy, bật demo mẫu, nối frontend |
| Kho luật / retrieval | Đủ 18/18 văn bản, 9.398 đoạn đã sync Neon (73 MB); **165 câu `reviewed`** (10 `must_not`, phủ đủ L1–L5 & B1–B5, 23 `cross_doc`, 59 `contract_type`); đo sau HNSW 2026-12-17: recall giữ nguyên, `must_not` 0; giữ `syllable_bigram@1`; đã có `--use-prefer-laws`/`--prefer-bonus` | Push/merge `feat/law-retrieval` vào `main`; tối ưu độ trễ Neon/UsageStore (ưu tiên 2) |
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
- Eval sau HNSW chạy 2026-12-17 bằng runner tạm `.superpowers/tmp_eval_runner.py` (không commit; pre-warm embedding song song 8 luồng, cache vector trong RAM): `prewarm` 149 câu unique mất 140,1 giây, 149/149 ok, mean 7351 ms/lời gọi; toàn bộ eval 3 tokenizer mất ~40 phút (round-trip Neon chậm, không phải embedding). Kết quả `evals/results/retrieval-2026-12-17.json`.

## 2. Việc các phiên trước đã làm

- **Claude Code (2026-12-03 → 12-06):** viết README, CLAUDE.md, `docs/architecture.md`, `docs/tech-stack.md`, toàn bộ spec + plan (frontend, agent, backend, law-retrieval, rules, eval); triển khai frontend (PR #1, #2), agent (PR #3), backend Task 1–9; chọn 5 provider LLM free; bắt đầu law-retrieval Task 1–6; merge nhánh rules.
- **Opencode (2026-12-06 → 12-16):** hoàn tất law-retrieval Task 7–11, nạp 18 văn bản và sync Postgres; viết code eval Task 1–11; làm dở eval Task 12 (12 hợp đồng + 9 phiếu review + frames + coverage.yaml); cập nhật CLAUDE.md mục 2; sửa `evals/retrieval/queries.yaml` lên 149 câu reviewed; đo recall baseline; thêm HNSW; điều tra độ trễ embedding Cloudflare.
- **Session 2026-12-16 tối (đính chính 2026-12-19 từ log probe `opencode.db`):** Thực chất **Cloudflare `bge-m3` chỉ mất ~172–238 ms/lời gọi ấm** (cold 406 ms, batch 8 câu 181 ms). Con số **7,2 giây/lời gọi** khi chạy `OpenAICompatEmbeddingClient + PostgresUsageStore` là do **4 round-trip SQL tuần tự lên Neon** (`usage.get/incr` × 4 ≈ 4 × 1.720 ms vì `pool_pre_ping=True` tốn 947 ms/checkout + transaction)! Tương tự `dense_search` mất ~2,18 s là do `pool_pre_ping=True` + 2 lệnh `SET LOCAL` (giảm còn **243 ms** khi bỏ `pre_ping` + gộp `set_config` vào 1 câu SQL, đã kiểm chứng bằng `probe_opt.py` & `probe_settings.py` ngày 2026-12-16 nhưng chưa đưa vào code).
- **Session 2026-12-17 (CodeBuddy — MiniMax + Deepseek + Kimi):** chia working tree thành 5 commit (`32bafa0`, `23f8f13`, `8f39577`, `5675b32`, `2af84f9`); chạy lại `eval_retrieval` sau HNSW cho 3 tokenizer (`evals/results/retrieval-2026-12-17.json`); dừng sáng 18/12 do hết credit.
- **Session 2026-12-19:** commit 6 file sau HNSW (`0f8cecb`); bổ sung schema `cross_doc`/`contract_type` + cờ `--use-prefer-laws`/`--prefer-bonus` kèm unit test; bổ sung và kiểm chứng tận nơi nguyên văn 16 câu `q153`–`q168` (phủ đủ L3, B2–B5) + 43 câu cũ gắn `group`/`cross_doc`/`contract_type` (tổng 165 `reviewed`, 23 `cross_doc`).

## 3. Thay đổi đã commit (tính đến 2026-12-17)

Nhánh hiện tại `feat/law-retrieval` (hơn `main` 7 commit). Working tree **có thay đổi chưa commit** (2026-12-17): `CLAUDE.md`, `README.md`, `docs/superpowers/plans/2026-12-04-law-retrieval.md`, `docs/superpowers/specs/2026-12-04-law-retrieval-design.md`, `docs/handoff.md` và file mới `evals/results/retrieval-2026-12-17.json`; 72 mục chưa commit lúc lập handoff trước đó đã chia thành 4 commit nhỏ:

| Commit | Nội dung |
|---|---|
| `32bafa0` | HNSW: `migrations/versions/0003_law_hnsw.py`, `src/retrieval/repo.py` (`HNSW_SESSION_SETTINGS`, `SET LOCAL hnsw.iterative_scan='strict_order'`, `hnsw.ef_search=100`), `src/retrieval/tables.py` (khai báo index), `tests/retrieval/test_repo_contract.py` (test migration 0002/0003 + GUC); spec §8.2/§8.4 và `docs/tech-stack.md` |
| `23f8f13` | Retrieval queries + kết quả: `evals/retrieval/queries.yaml` (149 reviewed, 10 must_not), `evals/retrieval/review/` (18 phiếu + INDEX + 5 proposals), `evals/results/retrieval-2026-12-16.json`; plan Step 7 + Step 7b |
| `8f39577` | Eval dataset Task 12: `evals/datasets/contracts/{mb,ld,dv}-01..03`, `clean-01..03`, `evals/datasets/coverage.yaml`, `evals/datasets/frames/`, `docs/eval/review/` (9 phiếu) |
| `5675b32` | `CLAUDE.md` (cập nhật trạng thái) + `docs/handoff.md` |

Chưa push, chưa merge vào `main` (cần người dùng quyết, mục 6.1).

## 4. Số liệu retrieval hiện có

Baseline trước HNSW 2026-12-16 (`evals/results/retrieval-2026-12-16.json`, 149 câu reviewed, tokenizer `syllable_bigram@1`):

| mode | recall@5 | recall@10 | MRR | must_not vi phạm | dense mean/p95 |
|---|---|---|---|---|---|
| bm25 | 0.752 | 0.786 | 0.671 | 0 | — |
| dense | 0.897 | 0.959 | 0.816 | 0 | 1822 / 1802 ms |
| hybrid | 0.903 | 0.945 | 0.814 | 0 | 1763 / 1799 ms |

Sau HNSW 2026-12-17 (`evals/results/retrieval-2026-12-17.json`, cùng 149 câu, `syllable_bigram@1`, 3 tokenizer):

| mode | recall@5 | recall@10 | MRR | must_not vi phạm | dense mean/p95 |
|---|---|---|---|---|---|
| bm25 | 0.752 | 0.786 | 0.671 | 0 | — |
| dense | 0.897 | 0.959 | 0.816 | 0 | 2428 / 2805 ms |
| hybrid | 0.903 | 0.945 | 0.814 | 0 | 2384 / 2538 ms |

- Recall giữ nguyên trước/sau HNSW; `must_not` = 0 mọi tổ hợp. So tokenizer: hybrid recall@10 `syllable_bigram` 0.9448, `underthesea` 0.9448, `pyvi` 0.9379; bm25 0.7862/0.7655/0.7724 → giữ `syllable_bigram@1`.
- Độ trễ dense đo qua SQLAlchemy/Neon (mỗi search vài round-trip, `pool_pre_ping`) dao động và tăng so với baseline; probe raw asyncpg 6 worker lúc ấm đo ~240 ms/câu, `ef=60/100` cho recall@10 bằng exact (0.9586). Nguyên nhân chậm là round-trip mạng/độ ổn định Neon, không phải chỉ mục; đã ghi spec §16.
- Probe HNSW (145 câu có `expected`, raw asyncpg, 6 worker): `seq_exact` r@10 = 0.9586; `hnsw strict ef=40`: 0.9517; `ef=60/100`: 0.9586 (bằng exact); luôn đủ 50 dòng.

Điểm yếu recall (hybrid, `syllable_bigram`): `91/2015/QH13` r@10 0.778, `143/2025/QH15` r@10 0.667, `91/2025/QH15` 0.875, `210/2026/NĐ-CP` 0.889, `356/2025/NĐ-CP` 0.800 (đủ bảng trong README Phụ lục A).

## 5. Thứ tự việc tiếp theo (đề xuất)

| Ưu tiên | Việc | Ghi chú |
|---|---|---|
| 0 | ~~**Chốt và commit working tree**~~ — **xong 2026-12-17**, 4 commit trên `feat/law-retrieval` (xem mục 3). Chưa push, chưa merge | Cần người dùng quyết khi nào push/merge vào `main` |
| 1 | ~~**Plan law-retrieval Step 6–9**~~ — **xong code & dữ liệu 2026-12-19** (165 câu reviewed phủ đủ L1–L5/B1–B5, 23 cross_doc, `--use-prefer-laws`/`--prefer-bonus`, 1331+ passed, mypy/ruff sạch) | Chờ người dùng chốt push/merge `feat/law-retrieval` vào `main` |
| 2 | **Tối ưu độ trễ retrieval trên Neon + Cloudflare `bge-m3` (không đổi model free):** (a) tắt `pool_pre_ping` (dùng `pool_recycle=240`) + `AUTOCOMMIT` hoặc cache/batch `PostgresUsageStore` (vì backend chạy 1 worker) → cắt `embed()` từ **7,25 s → ~205–450 ms**; (b) gộp HNSW `set_config` vào 1 câu SQL + chỉnh `ef_search` (40/60 dùng Index Scan 1,8 ms thay vì 100 bị Seq Scan 46 ms) → cắt `dense_search` từ **2,18 s → ~243 ms**; (c) giữ chung `httpx.AsyncClient` keep-alive + batch `embed` trong `b3._collect_law_hints` (8 câu chỉ 181 ms thay vì 8 lượt tuần tự) | Đã có số liệu kiểm chứng thật từ các probe ngày 2026-12-16 (`embed_latency_probe.py`, `probe_usage_store.py`, `probe_neon.py`, `probe_hnsw_matrix.py`, `probe_opt.py`, `probe_settings.py`) |
| 3 | **Eval Task 12:** người dùng duyệt 9 phiếu `docs/eval/review/*.md` (41 nhãn) → chuyển `reviewed` → commit batch 1 → chạy `run --split dev --repeats 3 --trace-content`, triage, chốt baseline, thêm bảng eval vào README, promote 3 hợp đồng mẫu vào `samples/` | Không phụ thuộc quy tắc đợt 2; tạo bằng chứng chất lượng cho CV |
| 4 | **Rules Task 10–11:** viết `docs/legal-review/2026-12-rules-batch2.md` kèm nguồn vbpl, người dùng duyệt → viết 5–6 quy tắc đợt 2 + 3 checklist → `validate.py --strict` → commit | Quyết định pháp lý phải do người dùng duyệt (CLAUDE.md §12) |
| 5 | **Eval Task 13–15:** bổ sung `tm-`/`tt-`/`vay-`, `clean`, `rb`; duyệt nhãn; điền `evals/judge/calibration.yaml`; chạy lại eval + baseline đầy đủ | Chờ rules đợt 2 cho coverage checklist |
| 6 | **Deploy backend + nối frontend thật:** deploy backend (nền tảng free + Neon), bật demo mẫu, đổi frontend từ MSW sang API thật, smoke test bằng `samples/`, cập nhật link demo + bảng eval vào README | Mục tiêu cuối của repo |
| 7 | **Dọn sổ sách:** tick 19 dòng commit còn sót trong `docs/superpowers/plans/2026-12-03-agent.md`, cập nhật trạng thái cuối, xoá worktree/nhánh cũ nếu không dùng | Không ảnh hưởng code |

## 6. Việc cần người dùng quyết

1. Push/merge `feat/law-retrieval` vào `main` khi nào (7 commit đã có + các sửa đổi tài liệu/eval ngày 2026-12-17 chưa commit).
2. Duyệt 41 nhãn eval batch 1 và phiếu pháp lý rules đợt 2.
3. Chọn hướng xử lý embedding chậm: deadline + fallback BM25 + cache/pre-warm, hay đổi provider/model (nếu đổi model phải re-sync toàn bộ 9.398 đoạn và đo lại recall).
4. Thời điểm deploy backend.
5. Có bổ sung câu hỏi/gắn nhãn nhóm L3, B2–B5, cờ cross-doc và `contract_type` cho `queries.yaml` để quét `prefer_bonus` không (mọi thay đổi bộ câu cần người dùng duyệt từng câu theo spec §11.1).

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

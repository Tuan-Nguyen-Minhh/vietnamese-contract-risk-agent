# Kho luật và retrieval (H5) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Nạp toàn văn mọi luật và nghị định trong README §4 (18 văn bản, spec §2.1; không chia đợt) vào `laws/` có kiểm tra, hiệu lực mặc định theo văn bản và ngoại lệ sinh từ chú thích văn bản hợp nhất, đồng bộ vào Postgres (pgvector + HNSW từ 2026-12-16, trước là quét tuần tự) trên Neon, và cài `HybridLawStore` (BM25 + cosine, RRF, lọc theo ngày) thay `InMemoryLawStore` khi chạy thật, kèm bộ đo recall@k.

**Architecture:** YAML trong `laws/` là nguồn sự thật; `scripts/laws/` là pipeline chạy tay (fetch → parse → validate → review → sync). Logic thuần nằm trong `src/retrieval/` (mô hình, parse, validate, chunk, tách từ, BM25, RRF, eval) và test không cần DB. `HybridLawStore` chỉ chứa logic xếp hạng và hạ chế độ; mọi truy cập dữ liệu đi qua `LawRepo` Protocol với hai bản cài: `MemoryLawRepo` (numpy, cho test) và `PgLawRepo` (pgvector). Embedding đi qua `EmbeddingClient` trong `src/llm/`.

**Tech Stack:** Python 3.12, uv, Pydantic v2, PyYAML, selectolax (parse HTML), httpx, numpy, SQLAlchemy 2 async + asyncpg, `pgvector` (gói Python), Alembic, SDK `openai`; tùy chọn để đo: `pyvi`, `underthesea` (`[dependency-groups] eval` trong `pyproject.toml`); pytest, pytest-asyncio, ruff, mypy.

**Spec:** `docs/superpowers/specs/2026-12-04-law-retrieval-design.md` (đã duyệt 2026-12-04, bản sửa bỏ chia đợt). "Spec §N" là mục của spec này. "Spec agent §N", "spec backend §N" là hai spec kia.

**Tiền đề:** plan agent đã xong Task 1–10 (đặc biệt Task 5 `TraceSink`, Task 8 `ArticleHit`/`Article`/`LawStore`/`InMemoryLawStore`/`normalize_*`, Task 9 `UsageStore`/`load_llm_config`, Task 10 `OpenAICompatAdapter`). Plan backend đã xong Task 4 (`src/storage/tables.py` với `metadata`, `make_engine`, Alembic `0001_initial`, `PostgresUsageStore`) và Task 8 (`cleanup`, `/api/health`). Task 1–4 của plan này (pipeline nạp) không cần tiền đề, làm song song được.

## Global Constraints

- Không có nguyên văn luật nào được gõ tay hay sinh bằng LLM. Nguyên văn chỉ đến từ `laws/raw/` qua `parse.py`. Test dùng văn bản giả ghi rõ là giả (`01/2026/TEST`, "Luật Thử nghiệm ... (văn bản giả dùng cho test)").
- Mọi lần mở file ghi `encoding="utf-8"`. Mọi văn bản luật và truy vấn chuẩn hóa NFC trước khi so, tách từ, băm hay embed.
- Truy vấn (`query`) không bao giờ vào log, trace, file, Postgres. `TraceSink` đã chặn khóa `query`, `text`, `content` (plan agent Task 5); trace của retrieval chỉ ghi số liệu.
- Hiệu lực: `effective_from <= on_date` và (`effective_to` rỗng hoặc `on_date <= effective_to`); `effective_to` tính cả ngày đó.
- Giá trị cố định: model `@cf/baai/bge-m3`, `EMBED_DIM = 1024` (kiểm ở Task 12), RRF hằng số `60`, top `50` mỗi nhánh, `prefer_bonus = 1/65`, snippet `300` ký tự, timeout embedding `3` giây + `1` lần thử lại, cache LRU `512` mục, kiểm `corpus_hash` mỗi `60` giây, BM25 `k1 = 1.5`, `b = 0.75`, `tokens_per_day = 8000000`, `rpm = 3000`.
- `<slug>` = số hiệu viết thường, bỏ dấu (`đ` thành `d`), `/` thành `-` (`36-2005-qh11`, `145-2020-nd-cp`); trường `law` giữ số hiệu có dấu.
- Override chỉ thu hẹp hiệu lực: nhiều override cùng một điều lấy `effective_from` muộn nhất, `effective_to` sớm nhất, không phụ thuộc thứ tự. `articles: "*"` là cả văn bản.
- Cổng đồng bộ: `sync_db` chỉ ghi văn bản có `number_confirmed: true` và `reviewed_by` khác rỗng (spec §6.1).
- Số hiệu, số điều, ngày hiệu lực chỉ lấy từ README §4 hoặc trang nguồn chính thức; ngày chưa có thì dừng hỏi người dùng (Task 12).
- Chỉ provider `trains_on_data: false` được nằm trong `embeddings.routes["retrieval.query"]`; vi phạm thì `load_llm_config` ném.
- Bảng `law_*` dùng chung `metadata` của `src/storage/tables.py`, migration Alembic riêng `0002_law_tables`. Job dọn 7 ngày không đụng bảng `law_*`.
- Test không gọi mạng ngoài. Embedding trong test là `FakeEmbeddingClient`. Test Postgres chạy khi có `TEST_DATABASE_URL` trỏ tới Postgres có pgvector (`pytest.mark.skipif`); thiếu thì ghi rõ SKIP trong báo cáo.
- Commit theo Conventional Commits, message tiếng Anh. Chỉ commit khi người dùng yêu cầu thực thi plan.

## Review Focus

- **Người gọi viết số điều khác cách lưu** (`"Điều 10A"`, `" 10a. "`, số hiệu viết thường): `get` vẫn tìm thấy điều `10a`. Test ở Task 9.
- **Truy vấn không còn token BM25 nào** (chỉ dấu câu, chỉ số, hoặc toàn từ không có trong kho): `search` không ném, trả kết quả của nhánh dense (hoặc `[]` nếu dense cũng lỗi). Test ở Task 9.
- **API embedding trả vector sai số chiều hoặc có NaN:** coi như lỗi embedding, hạ `bm25_only`, không ghi vector hỏng vào DB khi đồng bộ. Test ở Task 6 và Task 8.
- **Đồng bộ hỏng giữa chừng** (embedding lỗi ở lô thứ 2): DB giữ nguyên trạng thái cũ; chạy lại chỉ embed phần còn thiếu. Test ở Task 8.
- **Đồng bộ lại khi store đang phục vụ:** các lượt `search` đang chạy không thấy chỉ mục BM25 nửa cũ nửa mới (thay bằng một phép gán). Test ở Task 9.
- **Thứ tự override:** đảo thứ tự các override trong file không đổi khoảng hiệu lực của điều nào. Test ở Task 1.
- **`parse.py` chạy lại sau khi người dùng đã duyệt:** không ghi đè override `manual` hay override đã có `reviewed_by`. Test ở Task 2.
- **Văn bản chưa qua cổng:** không vào DB, và đoạn cũ của nó (nếu đã từng đồng bộ) bị xóa. Test ở Task 8.
- **Kho cỡ thật trên máy 512 MB:** chỉ mục BM25 15.000 đoạn dưới 64 MB. Test ở Task 5.

---

### Task 1: Mô hình dữ liệu và dựng phiên bản điều luật

**Files:**
- Create: `src/retrieval/models.py`, `src/retrieval/corpus.py`, `tests/fixtures/laws_pipeline/` (`sources.yaml`, `parsed/01-2026-test.yaml`, `effective/01-2026-test.yaml`, `parsed/02-2026-nd-test.yaml`)
- Modify: `pyproject.toml` (thêm `pyyaml`)
- Test: `tests/retrieval/test_corpus.py`

**Interfaces:**
- Consumes: `normalize_law`, `normalize_article` (plan agent Task 8).
- Produces (`models.py`, Pydantic, `frozen=True`):
  - `DocType = Literal["luat", "nghi_dinh"]`.
  - `LawSource(law, slug, doc_type: DocType, name, short_label, source_url, consolidated: str | None, known_amendments: list[str] = [], fetched_at: date | None, effective_from: date, number_confirmed: bool = False, expected_articles: int | None = None, reviewed_by: str | None = None)`; thuộc tính `gated: bool` = `number_confirmed and reviewed_by`.
  - `ParsedClause(clause: str, text: str)`; `ParsedArticle(article: str, title: str, chapter: str | None, text: str, clauses: list[ParsedClause])`; `AmendmentNote(article: str, kind: Literal["amended", "repealed"], amending_law: str | None, effective_date: date | None, raw: str)`; `ParsedLaw(law: str, detected_law: str | None = None, articles: list[ParsedArticle], notes: list[AmendmentNote] = [])`.
  - `Override(articles: str, effective_from: date | None = None, effective_to: date | None = None, reason: str, source: str, origin: Literal["manual", "vbhn_footnote"] = "manual", reviewed_by: str | None = None)`; `VersionOverride(article, effective_from: date, effective_to: date | None, text: str, source: str)`; `EffectiveFile(law, overrides: list[Override], versions: list[VersionOverride])`.
  - `slugify_law(law: str) -> str`: viết thường, `đ` thành `d`, bỏ dấu còn lại, `/` thành `-`.
  - `ArticleVersion(law, article, version_id: str, title, text, clauses: list[ParsedClause], effective_from: date, effective_to: date | None)`; `version_id` = `"{law}:{article}:{effective_from.isoformat()}"`.
- Produces (`corpus.py`):
  - `expand_articles(spec: str, available: list[str]) -> list[str]`: `"301"`, `"292-319"`, `"5, 7, 10a"`, `"*"` (trả `available`); khoảng chỉ nhận số thuần.
  - `load_sources(laws_dir: Path) -> list[LawSource]`; `load_parsed(laws_dir, slug) -> ParsedLaw`; `load_effective(laws_dir, slug) -> EffectiveFile` (thiếu file thì rỗng).
  - `build_versions(source: LawSource, parsed: ParsedLaw, eff: EffectiveFile) -> list[ArticleVersion]`: mặc định mỗi điều một phiên bản từ `source.effective_from`, không ngày hết; với mỗi điều, `effective_from` = ngày muộn nhất trong `source.effective_from` và các override có `effective_from` áp lên điều đó, `effective_to` = ngày sớm nhất trong các override có `effective_to` (không phụ thuộc thứ tự); override thiếu cả hai ngày bị bỏ qua ở đây (validate báo); `versions` thêm phiên bản. Ném `CorpusError` khi hai phiên bản cùng điều chồng khoảng.
  - `load_corpus(laws_dir, gated_only: bool = False) -> tuple[list[LawSource], list[ArticleVersion]]`: `gated_only=True` chỉ trả văn bản có `source.gated`.
  - `corpus_hash(laws_dir) -> str`: SHA-256 trên nội dung đã sắp xếp theo đường dẫn của `sources.yaml`, `parsed/*.yaml`, `effective/*.yaml` (đọc bytes, đổi `\r\n` thành `\n` trước khi băm).
- Fixture: `01/2026/TEST` "Luật Thử nghiệm 01/2026 (văn bản giả dùng cho test)", `doc_type: luat`, `number_confirmed: true`, `reviewed_by: "test"`, `effective_from: 2020-01-01`, Điều 1–5 và `5a`; Điều 2 có ba khoản; override `articles: "3-4"`, `effective_to: 2025-12-31`; override `articles: "5"`, `effective_from: 2024-07-01` (điều đã bị sửa); override `articles: "*"`, `effective_to: 2030-06-30` (cắt cả văn bản); mọi override có `reviewed_by: "test"`. Văn bản giả thứ hai `02/2026/NĐ-TEST` "Nghị định thử nghiệm (văn bản giả dùng cho test)", `slug: 02-2026-nd-test`, `doc_type: nghi_dinh`, `number_confirmed: false`, Điều 1–2.

- [x] **Step 1: Viết test thất bại:**
  - `expand_articles("292-319", av)` có 28 phần tử, đầu `"292"`, cuối `"319"`; `expand_articles("5, 7, 10a", av) == ["5","7","10a"]`; `expand_articles("*", ["1","2"]) == ["1","2"]`; `expand_articles("10a-12", av)` ném `ValueError`.
  - `slugify_law("145/2020/NĐ-CP") == "145-2020-nd-cp"`; `slugify_law("36/2005/QH11") == "36-2005-qh11"`.
  - `build_versions` trên fixture: Điều 3 có `effective_to == date(2025,12,31)` (sớm hơn ngày cắt cả văn bản); Điều 5 có `effective_from == date(2024,7,1)`; Điều 1 có `effective_from == date(2020,1,1)` và `effective_to == date(2030,6,30)`.
  - Đảo thứ tự ba override: mọi `ArticleVersion` giữ nguyên.
  - `load_corpus(..., gated_only=True)` không có phiên bản nào của `02/2026/NĐ-TEST`; `gated_only=False` có.
  - Thêm `VersionOverride` Điều 1 từ `2019-06-01` tới `2020-06-30`: ném `CorpusError` (chồng khoảng).
  - `corpus_hash` không đổi khi đổi `\n` thành `\r\n` trong một file; đổi khi sửa một ký tự.
- [x] **Step 2:** `uv run pytest tests/retrieval/test_corpus.py -v`. Kỳ vọng FAIL (module chưa có).
- [x] **Step 3:** Viết `models.py`, `corpus.py`.
- [x] **Step 4:** Chạy lại. Kỳ vọng PASS.
- [x] **Step 5:** Commit `feat(retrieval): law corpus models and article versions`.

### Task 2: Parse HTML văn bản luật

**Files:**
- Create: `src/retrieval/parse_html.py`, `src/retrieval/amendments.py`, `scripts/laws/__init__.py`, `scripts/laws/parse.py`, `tests/fixtures/laws_pipeline/raw/01-2026-test.html`, `tests/fixtures/laws_pipeline/raw/03-2026-vbhn-test.html`
- Modify: `pyproject.toml` (thêm `selectolax`)
- Test: `tests/retrieval/test_parse_html.py`, `tests/retrieval/test_amendments.py`

**Interfaces:**
- Produces:
  - `parse_law_html(html: str, law: str) -> ParsedLaw`: lấy văn bản thô từ HTML (bỏ thẻ, giữ xuống dòng giữa khối), NFC, rồi tách bằng regex theo dòng:
    - Chương: dòng bắt đầu `Chương <La Mã>` (không phân biệt hoa thường).
    - Mục: dòng bắt đầu `Mục <số>` là tiêu đề, không thuộc nội dung điều nào.
    - Điều: dòng bắt đầu `Điều <số>[chữ]` theo sau bởi `.` hoặc `:`; phần còn lại của dòng là `title`.
    - Khoản: dòng bắt đầu `<số>.` bên trong một điều.
    - Điểm `a)`, `đ)`: thuộc khoản đang mở, không tách riêng.
    - Dòng bắt đầu `Phụ lục` (không phân biệt hoa thường) ở ngoài thân điều: dừng, phần sau không vào `parsed` (spec §2).
    - `text` của điều = các dòng của điều nối bằng `\n`, giữ nguyên chữ; chú thích văn bản hợp nhất không nằm trong `text`.
    - `detected_law`: số hiệu tìm thấy ở phần đầu văn bản (dòng `Luật số:`, `Số:`), `None` nếu không thấy. Chỉ để hiện trên phiếu đối chiếu, không tự điền `law`.
    - `notes`: chú thích sửa đổi, bổ sung, bãi bỏ của văn bản hợp nhất, qua `extract_amendment_notes`.
  - `amendments.py`:
    - `extract_amendment_notes(html: str) -> list[AmendmentNote]`: đọc chú thích theo định dạng của fixture `03-2026-vbhn-test.html` (định dạng thật của vbpl.vn kiểm ở Task 12); lấy điều bị tác động, loại (`amended`/`repealed`), số hiệu luật sửa đổi, ngày hiệu lực nếu chú thích có.
    - `draft_overrides(notes: list[AmendmentNote]) -> list[Override]`: `amended` cho `effective_from = effective_date`; `repealed` cho `effective_to = effective_date - 1 ngày`; thiếu ngày thì để `None`; `origin="vbhn_footnote"`, `reviewed_by=None`, `reason` theo loại, `source` = `raw` của chú thích (chép nguyên văn).
    - `merge_effective(existing: EffectiveFile, drafts: list[Override]) -> EffectiveFile`: giữ mọi override `origin == "manual"` và mọi override có `reviewed_by`; thay các override `vbhn_footnote` chưa duyệt bằng `drafts`; không đụng `versions`.
  - `scripts/laws/parse.py <slug> [--laws-dir laws]`: đọc `raw/<slug>.html` và `sources.yaml`, ghi `parsed/<slug>.yaml` (`allow_unicode=True`, `sort_keys=False`); có `notes` thì ghi lại `effective/<slug>.yaml` bằng `merge_effective`.
- Fixture HTML giả `01-2026-test.html` có đủ: `Điều 1.`, `ĐIỀU 2:`, khoản `1.` `2.` `3.`, điểm `a)` `b)` `đ)`, một điều không có khoản, `Điều 5a.`, chữ ở dạng NFD trong một điều, `<br>` và `<p>` lẫn nhau, một dòng `Chương II`, một dòng `Mục 1`, phần `Phụ lục` cuối văn bản.
- Fixture `03-2026-vbhn-test.html` "Văn bản hợp nhất thử nghiệm (văn bản giả dùng cho test)": ba chú thích giả, một điều được sửa có ngày, một điều bị bãi bỏ có ngày, một điều được sửa không có ngày; luật sửa đổi giả `99/2026/TEST`.

- [x] **Step 1: Viết test thất bại:**
  - Fixture cho 6 điều với số `["1","2","3","4","5","5a"]`.
  - Điều 2 có 3 khoản; khoản 2 chứa nguyên dòng `"a) ..."` và `"đ) ..."`.
  - Điều không có khoản có `clauses == []` và `text` khác rỗng.
  - Mọi `text` thỏa `unicodedata.is_normalized("NFC", text)`.
  - Một dòng trong thân khoản bắt đầu bằng `"Điều này"` (không theo sau bởi số) không mở điều mới.
  - Điều 4 có `chapter == "II"`; dòng `Mục 1` không có trong `text` của điều nào; chữ trong phần `Phụ lục` không có trong `text` của điều nào.
  - `extract_amendment_notes` trên `03-2026-vbhn-test.html` trả 3 ghi chú đúng điều, loại, `amending_law == "99/2026/TEST"`; chú thích không vào `text` của điều.
  - `draft_overrides`: điều bị bãi bỏ ngày `2026-07-01` cho `effective_to == date(2026,6,30)`; điều sửa không ngày cho override có cả hai ngày `None`.
  - (Review Focus) `merge_effective` với một override `manual` và một override `vbhn_footnote` đã có `reviewed_by`: cả hai giữ nguyên; override `vbhn_footnote` chưa duyệt bị thay.
- [x] **Step 2–4:** FAIL → viết → PASS.
- [x] **Step 5:** Commit `feat(laws): parse law html, amendment notes and draft overrides`.

Ghi chú: cấu trúc HTML thật của vbpl.vn (luật, nghị định, văn bản hợp nhất) và định dạng chú thích chưa kiểm (spec §16). Task 12 cắt fixture từ trang thật và chỉnh parser nếu cần; các hàm giữ nguyên chữ ký.

### Task 3: Kiểm tra kho luật

**Files:**
- Create: `src/retrieval/validate.py`, `scripts/laws/validate.py`
- Test: `tests/retrieval/test_validate.py`

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `Issue(code: str, law: str, article: str | None, detail: str)`.
  - `validate_corpus(laws_dir: Path) -> list[Issue]`. Mã lỗi:
    - `numbering_gap`, `numbering_duplicate`: số thuần không liên tục từ 1 hoặc trùng; số có chữ (`5a`) bỏ qua khi xét liên tục nhưng vẫn xét trùng.
    - `empty_text`, `replacement_char` (`�`), `not_nfc`.
    - `article_count`: `expected_articles` khác `None` và khác số điều.
    - `override_unknown_article`, `override_missing_reason`, `override_missing_source`.
    - `override_incomplete`: override không có `effective_from` lẫn `effective_to`.
    - `amendment_unaccounted`: một số hiệu trong `known_amendments` không xuất hiện trong `source` của override nào của văn bản đó, và văn bản không có override `"*"` đặt `effective_from` (ngày sàn).
    - `slug_mismatch`: `slug != slugify_law(law)`; `duplicate_source`: hai văn bản trùng `law` hoặc `slug`.
    - `unreviewed_override`: văn bản có `reviewed_by` mà còn override `reviewed_by: null`.
    - `version_overlap` (bắt `CorpusError`).
  - `scripts/laws/validate.py [--laws-dir laws]`: in từng `Issue` một dòng, thoát mã `1` nếu có lỗi, `0` nếu không.

- [x] **Step 1: Viết test thất bại:** fixture Task 1 không có lỗi; mỗi mã lỗi có một fixture vi phạm tạo trong `tmp_path` (chép fixture rồi sửa) và `validate_corpus` trả đúng mã đó.
- [x] **Step 2–4:** FAIL → viết → PASS.
- [x] **Step 5:** Commit `feat(laws): corpus validation`.

### Task 4: Tải văn bản và phiếu đối chiếu

**Files:**
- Create: `scripts/laws/fetch.py`, `scripts/laws/review_sheet.py`, `src/retrieval/review.py`
- Modify: `pyproject.toml` (thêm `httpx` nếu chưa có)
- Test: `tests/retrieval/test_fetch.py`, `tests/retrieval/test_review.py`

**Interfaces:**
- Produces:
  - `async def fetch_source(source: LawSource, out_dir: Path, client: httpx.AsyncClient) -> Path`: GET `source_url`, header `User-Agent: contract-law-loader/0.1`, không gửi cookie hay thông tin cá nhân; ghi bytes nguyên trạng vào `raw/<slug>.html`; HTTP ≠ 200 thì ném `FetchError` kèm mã. `scripts/laws/fetch.py <slug>...` gọi tuần tự, nghỉ 1 giây giữa hai request.
  - `render_review_sheet(source: LawSource, parsed: ParsedLaw, versions: list[ArticleVersion], eff: EffectiveFile, seed: int) -> str`: Markdown gồm `source.law` và `parsed.detected_law` (cảnh báo khi khác nhau hoặc `None`), trạng thái cổng (`number_confirmed`, `reviewed_by`), số điều, **mọi** override (điều, ngày, `origin`, `reason`, `source`, `reviewed_by`), bảng `known_amendments` kèm override tương ứng, 10 điều chọn ngẫu nhiên theo `seed` kèm nguyên văn và `source_url`, ô đánh dấu "Đã đối chiếu". `scripts/laws/review_sheet.py <slug> [--seed N]` ghi `laws/review/<slug>.md`.

- [x] **Step 1: Viết test thất bại:**
  - `fetch_source` với `httpx.MockTransport` trả 200: file có đúng bytes trả về; request có `User-Agent` trên và không có header `Cookie`. Trả 403: ném `FetchError`.
  - `render_review_sheet` trên fixture với `seed=1` hai lần cho cùng chuỗi; chứa `"3-4"`, `"2025-12-31"` và override `"*"`; chứa tối đa 10 tiêu đề điều; `detected_law = None` thì có dòng cảnh báo.
- [x] **Step 2–4:** FAIL → viết → PASS.
- [x] **Step 5:** Commit `feat(laws): fetch sources and render review sheet`.

### Task 5: Chia đoạn, tách từ, BM25, RRF

**Files:**
- Create: `src/retrieval/chunking.py`, `src/retrieval/tokenize.py`, `src/retrieval/bm25.py`, `src/retrieval/fusion.py`
- Modify: `pyproject.toml` (`[dependency-groups]` thêm `eval = ["pyvi", "underthesea"]`)
- Test: `tests/retrieval/test_chunking.py`, `tests/retrieval/test_tokenize.py`, `tests/retrieval/test_bm25.py`, `tests/retrieval/test_fusion.py`

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `Chunk(chunk_id: str, version_id, law, article, clause: str | None, embed_text: str, content_hash: str)`. `build_chunks(versions, sources, model: str) -> list[Chunk]`: mỗi khoản một đoạn, điều không khoản thì một đoạn; `embed_text = f"{short_label} Điều {article}. {title}\n{clause_text}"`; `content_hash = sha256(f"{model}\n{version_id}\n{clause or ''}\n{embed_text}")` (duy nhất theo phiên bản và khoản; `build_chunks` ném `ValueError` nếu vẫn trùng `chunk_id`); `chunk_id = content_hash[:16]`.
  - `Tokenizer = Callable[[str], list[str]]`; `TOKENIZERS: dict[str, Tokenizer]` có `"syllable_bigram"` (chữ thường, NFC, bỏ dấu câu, âm tiết + bigram nối bằng `_`), `"pyvi"`, `"underthesea"`. Hai cái sau import lười; thiếu gói thì ném `TokenizerUnavailable`. `DEFAULT_TOKENIZER = "syllable_bigram"` (Task 12 có thể đổi sau khi đo).
  - `BM25Index.build(docs: list[tuple[str, list[str]]], k1=1.5, b=0.75)`; `search(tokens: list[str], allowed: set[str] | None, limit: int) -> list[tuple[str, float]]`: chỉ xét id trong `allowed`; điểm bằng 0 thì không trả. Bên trong, id đoạn đổi thành số nguyên; posting của mỗi từ là hai `array.array` (id kiểu `"I"`, tần suất kiểu `"H"`), độ dài đoạn là một `array.array`; không dùng dict hay tuple cho từng posting (spec §8.3).
  - `rrf(rankings: list[list[str]], k: int = 60) -> dict[str, float]`.
  - `aggregate_articles(chunk_scores: dict[str, float], chunk_meta: dict[str, Chunk], prefer_laws: list[str] | None, prefer_bonus: float) -> list[tuple[tuple[str, str], float, str]]`: trả `((law, article), điểm, chunk_id tốt nhất)` xếp giảm dần; điểm điều = điểm đoạn cao nhất, cộng `prefer_bonus` nếu `law in prefer_laws`.

- [x] **Step 1: Viết test thất bại:**
  - Điều 2 của fixture cho 3 đoạn; điều không khoản cho 1 đoạn; đổi `model` thì mọi `content_hash` đổi.
  - `TOKENIZERS["syllable_bigram"]("Mức phạt, vi phạm!")` == `["mức","phạt","vi","phạm","mức_phạt","phạt_vi","vi_phạm"]`; đầu vào NFD cho cùng kết quả.
  - BM25 trên 3 văn bản giả: văn bản chứa từ hiếm đứng đầu; `allowed` loại một id thì id đó không xuất hiện; truy vấn toàn token lạ trả `[]`.
  - (Review Focus) Kho giả 15.000 đoạn, mỗi đoạn 120 token rút ngẫu nhiên (seed cố định) từ từ vựng 30.000 token: `build` dưới 3 giây, `tracemalloc` đo phần cấp phát cho chỉ mục dưới 64 MB. Đánh dấu `pytest.mark.slow`.
  - `rrf([["a","b"],["b","c"]])["b"] == 1/62 + 1/61`.
  - `aggregate_articles`: hai đoạn cùng điều điểm 0.3 và 0.5 cho điều 0.5; `prefer_laws` đẩy một điều lên trên điều khác có điểm thấp hơn nó dưới `1/65` nhưng vẫn giữ điều kia trong danh sách.
- [x] **Step 2–4:** FAIL → viết → PASS.
- [x] **Step 5:** Commit `feat(retrieval): chunking, vietnamese tokenizers, bm25 and rrf`.

### Task 6: `EmbeddingClient` và cấu hình embedding

**Files:**
- Create: `src/llm/embeddings.py`
- Modify: `src/llm/config.py` (mục `embeddings`), `config/llm.example.yaml`, `src/llm/ratelimit.py` (`UsageStore.incr` thêm `amount`), `src/quota/usage.py` (`PostgresUsageStore.incr` cộng `amount`), `.env.example` (`CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` giá trị giả)
- Test: `tests/llm/test_embeddings.py`, `tests/llm/test_routing.py` (bổ sung), `tests/quota/test_usage.py` (bổ sung)

**Interfaces:**
- Consumes: `load_llm_config`, `UsageStore`, `TraceSink`, `ProviderError` (plan agent Task 9, 10).
- Produces:
  - `UsageStore.incr(self, provider, window, start, amount: int = 1) -> int` (chữ ký cũ vẫn chạy). `InMemoryUsageStore` và `PostgresUsageStore` cộng `amount`.
  - `EmbeddingProviderConfig(name, base_url, api_key_env, model, trains_on_data: bool, rpm: int, tokens_per_day: int)`; `EmbeddingConfig(providers: list[EmbeddingProviderConfig], routes: dict[str, list[str]])`; `LLMConfig.embeddings: EmbeddingConfig | None = None`. `load_llm_config` thay `${VAR}` trong `base_url` bằng biến môi trường và ném khi một provider `trains_on_data: true` nằm trong `routes["retrieval.query"]`.
  - `EmbeddingClient` Protocol: `async def embed(self, purpose: str, texts: list[str]) -> list[list[float]]`; `model: str`; `dim: int`.
  - `EmbeddingUnavailable(reason: Literal["error","timeout","rate_limited","quota","bad_vector"])`.
  - `OpenAICompatEmbeddingClient(cfg: EmbeddingConfig, usage: UsageStore, trace: TraceSink, dim: int = 1024, http_client: httpx.AsyncClient | None = None, clock=time.time)`: `AsyncOpenAI(...).embeddings.create(model=..., input=texts)`, timeout 3 giây, thử lại 1 lần với lỗi retryable; ước lượng token = `sum(len(t) for t in texts) // 3 + 1`; trước khi gọi, nếu đã đạt `tokens_per_day` (cửa sổ ngày UTC, khóa `"{provider}:tokens"`) thì ném `quota`; vector sai số chiều hoặc có NaN/inf thì ném `bad_vector`; trả vector đã chuẩn hóa L2. Trace `embedding_call`: `purpose`, `provider`, `model`, `n_texts`, `tokens_in`, `latency_ms`, `ok`, `error_code`.
  - `FakeEmbeddingClient(dim: int = 1024, fail: EmbeddingUnavailable | None = None)`: vector xác định từ SHA-256 của văn bản NFC (cùng văn bản cùng vector), chuẩn hóa L2; ghi `calls: list[tuple[str, int]]` (purpose, số văn bản).
- `config/llm.example.yaml` thêm khối `embeddings` đúng mẫu ở spec §9.1.

- [x] **Step 1: Viết test thất bại:**
  - Cấu hình có provider `trains_on_data: true` trong `retrieval.query`: `load_llm_config` ném; trong `retrieval.index` thì không ném.
  - `OpenAICompatEmbeddingClient` với `httpx.MockTransport`: trả 2 vector 1024 chiều thì kết quả có chuẩn L2 bằng 1 (sai số 1e-6); trả vector 768 chiều thì ném `bad_vector`; có `NaN` thì ném `bad_vector`; 503 hai lần thì ném `error` sau đúng 2 request; quá 3 giây thì `timeout`.
  - `tokens_per_day=10`, gọi với văn bản 60 ký tự thì lần sau ném `quota` mà không gửi request.
  - Trace `embedding_call` không có khóa `text`, `query`, `input`.
  - `InMemoryUsageStore.incr("p","day",0, amount=5)` trả `5`; gọi tiếp không `amount` trả `6`. Cùng kiểm với `PostgresUsageStore` (skipif).
- [x] **Step 2–4:** FAIL → viết → PASS.
- [x] **Step 5:** Commit `feat(llm): embedding client with quota, validation and fake`.

Ghi chú (2026-12-06, cập nhật sau khi backend có code): `PostgresUsageStore.incr` đã nhận `amount` (`src/quota/usage.py`) và `tests/quota/test_usage.py` có test cho `amount` (bản Postgres skipif khi thiếu `TEST_DATABASE_URL`). Task 6 không còn phần nào bị treo.

### Task 7: Bảng Postgres và `LawRepo`

**Files:**
- Create: `src/retrieval/tables.py`, `src/retrieval/repo.py`, `migrations/versions/0002_law_tables.py`
- Modify: `pyproject.toml` (thêm `pgvector`, `numpy`), `migrations/env.py` (import `src.retrieval.tables` để `metadata` có bảng luật)
- Test: `tests/retrieval/test_repo_contract.py`

**Interfaces:**
- Consumes: `metadata`, `make_engine` (plan backend Task 4); `Chunk`, `ArticleVersion`, `LawSource` (Task 1, 5).
- Produces:
  - Bảng đúng spec §8.4 trên `metadata` chung: `law_documents` (có `doc_type`), `law_article_versions` (`version_id` duy nhất, chuỗi `law:article:effective_from`; duy nhất `(law, article, effective_from)`, index `(law, article, effective_from)`), `law_chunks` (`version_id` khóa ngoại tới `law_article_versions.version_id` `ON DELETE CASCADE`, `content_hash` duy nhất, `tokens ARRAY(Text)`, `embedding Vector(EMBED_DIM)`, `embedding_model`, index `(version_id)`), `law_index_meta` (một dòng, khóa `id = 1`). `EMBED_DIM = 1024` ở `src/retrieval/tables.py`.
  - Migration `0002_law_tables`: `CREATE EXTENSION IF NOT EXISTS vector`, các bảng và index B-tree. Không tạo index trên `embedding` (spec §8.2).
  - `IndexMeta(corpus_hash, embedding_model, dim, tokenizer, chunk_count, synced_at: datetime)`; `DenseHit(chunk_id, version_id, law, article)`; `ChunkRow(chunk_id, version_id, law, article, clause, embed_text, tokens: list[str], effective_from: date, effective_to: date | None)`.
  - `LawRepo` Protocol:
    - `async def meta(self) -> IndexMeta | None`
    - `async def chunk_rows(self) -> list[ChunkRow]`
    - `async def dense_search(self, q: list[float], on_date: date, limit: int) -> list[DenseHit]`
    - `async def count_valid_chunks(self, on_date: date) -> int`
    - `async def get_version(self, law: str, article: str, on_date: date) -> tuple[ArticleVersion, LawSource] | None`
  - `PgLawRepo(engine: AsyncEngine)`: `dense_search` chạy câu SQL đúng spec §8.2 (lọc ngày rồi `ORDER BY embedding <=> :q LIMIT :limit`). Tham số vector truyền bằng kiểu `pgvector`, không nội suy chuỗi.
  - `MemoryLawRepo(sources, versions, chunks: list[Chunk], tokens: dict[str, list[str]], vectors: dict[str, list[float]], meta: IndexMeta)`: cùng hành vi, dense bằng numpy quét toàn bộ. Dùng cho test của Task 9–11.

- [x] **Step 1: Viết test thất bại** `test_repo_contract.py`, tham số hóa `memory` và `postgres` (skipif; tạo bảng bằng `alembic upgrade head` trên `TEST_DATABASE_URL`, xóa sau mỗi test), dữ liệu là fixture Task 1 nạp bằng `load_corpus(..., gated_only=True)` (chỉ `01/2026/TEST`) + `FakeEmbeddingClient`:
  - `get_version("01/2026/TEST","3", date(2026,3,15))` là `None`; với `date(2025,12,31)` trả phiên bản; `get_version(...,"5", date(2024,6,30))` là `None`.
  - `dense_search` với vector của đúng `embed_text` một đoạn Điều 2 trả đoạn đó đầu tiên; không trả đoạn của Điều 3 khi `on_date=2026-03-15`.
  - `count_valid_chunks(date(2026,3,15))` bằng tổng đoạn trừ đoạn của Điều 3, 4.
  - (postgres) `alembic check` không báo khác biệt sau `upgrade head`.
  - Lọc ngày ở nhánh dense: thêm 60 đoạn giả của Điều 3 (hết hiệu lực) có vector gần truy vấn hơn mọi đoạn khác; `dense_search(q, date(2026,3,15), 50)` không trả đoạn nào của Điều 3 và trả đủ `min(50, count_valid_chunks)` dòng.
- [x] **Step 2:** `$env:TEST_DATABASE_URL = "postgresql+asyncpg://..."; uv run pytest tests/retrieval/test_repo_contract.py -v`. Kỳ vọng FAIL. Không có DB: chỉ bản `memory` chạy, ghi rõ SKIP.
- [x] **Step 3:** Viết `tables.py`, migration (viết tay khớp `tables.py`), `repo.py`.
- [x] **Step 4:** Chạy lại. Kỳ vọng PASS.
- [x] **Step 5:** Commit `feat(retrieval): law tables with pgvector and law repo`.

### Task 8: Đồng bộ YAML vào Postgres

**Files:**
- Create: `src/retrieval/sync.py`, `scripts/laws/sync_db.py`
- Test: `tests/retrieval/test_sync.py`

**Interfaces:**
- Consumes: Task 1, 3, 5, 6, 7.
- Produces:
  - `SyncPlan(to_embed: list[Chunk], keep: list[str], to_delete: list[str])`; `plan_sync(chunks: list[Chunk], existing_hashes: set[str]) -> SyncPlan` (thuần).
  - `SyncReport(added: int, kept: int, deleted: int, tokens_embedded: int, tokens_estimated: int, synced_laws: list[str], skipped_laws: list[tuple[str, Literal["number_unconfirmed", "not_reviewed"]]], ungated_issues: int, dry_run: bool)`. `tokens_estimated` dùng cùng công thức ước lượng của `OpenAICompatEmbeddingClient`.
  - `async def sync_corpus(engine: AsyncEngine, laws_dir: Path, embedder: EmbeddingClient, tokenizer: str, *, dry_run: bool = False, batch_size: int = 64) -> SyncReport`, theo spec §8.5:
    1. `validate_corpus`; chỉ lỗi có `law` thuộc văn bản đã qua cổng thì ném `SyncAborted(issues)` trước mọi thao tác DB; lỗi của văn bản chưa qua cổng chỉ đếm vào `SyncReport.ungated_issues`, không chặn.
    2. `load_corpus(laws_dir, gated_only=True)` (cổng, spec §6.1), `build_chunks(..., model=embedder.model)`, tách từ bằng `TOKENIZERS[tokenizer]`. Ghi lại văn bản bị bỏ qua và lý do.
    3. Đọc `content_hash` hiện có; `plan_sync` (đoạn của văn bản chưa qua cổng rơi vào `to_delete`). `dry_run` thì trả báo cáo kèm `tokens_estimated`, không embed, không ghi.
    4. Embed `to_embed` theo lô (`purpose="retrieval.index"`), ngoài transaction. Bất kỳ lô nào lỗi thì ném, không ghi gì.
    5. Một transaction: upsert `law_documents` theo `law` và `law_article_versions` theo `version_id`; xóa `law_documents` và phiên bản không còn trong tập văn bản đã qua cổng (văn bản bị bỏ cổng cũng bị xóa; đoạn của chúng xóa theo cascade); insert đoạn mới; xóa đoạn trong `to_delete`; ghi đè `law_index_meta` (`corpus_hash(laws_dir)`, `embedding_model`, `dim`, `tokenizer`, `chunk_count`, `synced_at`).
  - `scripts/laws/sync_db.py [--laws-dir laws] [--tokenizer syllable_bigram] [--dry-run]`: đọc `DATABASE_URL` và `config/llm.yaml`, in `SyncReport` một dòng.

- [x] **Step 1: Viết test thất bại:**
  - `plan_sync` thuần: hash có sẵn vào `keep`, hash mới vào `to_embed`, hash cũ không còn vào `to_delete`.
  - (postgres, skipif) Lần đầu `added == chunk_count`, `FakeEmbeddingClient.calls` khác rỗng; chạy lại không đổi gì: `added == 0`, không gọi embed; sửa một khoản trong `parsed/` ở `tmp_path`: `added == 1`, `deleted == 1`; xóa một điều: số đoạn của điều đó vào `deleted`; `dry_run=True`: DB không đổi, không gọi embed.
  - (Review Focus, postgres) `FakeEmbeddingClient` ném `bad_vector` ở lô thứ 2 khi `batch_size=2`: `sync_corpus` ném, số dòng và `law_index_meta` giữ như trước; chạy lại với embedder bình thường thành công.
  - Kho có lỗi validate của văn bản đã qua cổng: ném `SyncAborted`, không mở kết nối ghi (dùng engine giả đếm `begin()`).
  - (postgres) Lỗi validate chỉ ở `02/2026/NĐ-TEST` (chưa qua cổng): không ném, `ungated_issues > 0`, văn bản qua cổng vẫn đồng bộ.
  - (postgres) Sửa một khoản rồi đồng bộ lại: các đoạn giữ nguyên của cùng điều vẫn còn trong `law_chunks` (không bị cascade), chỉ đoạn đổi bị xóa và thêm.
  - (postgres) `02/2026/NĐ-TEST` (`number_confirmed: false`) không có dòng nào trong `law_documents`, `law_chunks`; `skipped_laws` có `("02/2026/NĐ-TEST", "number_unconfirmed")`.
  - (Review Focus, postgres) Đồng bộ khi `02/2026/NĐ-TEST` đã qua cổng, rồi đặt lại `reviewed_by: null` và đồng bộ lần nữa: đoạn của nó vào `deleted`, không còn dòng nào của nó trong `law_documents`, `law_article_versions`, `law_chunks`.
  - `dry_run=True` cho `tokens_estimated > 0` và `tokens_embedded == 0`.
- [x] **Step 2–4:** FAIL → viết → PASS.
- [x] **Step 5:** Commit `feat(laws): incremental sync of law corpus into postgres`.

### Task 9: `HybridLawStore`

**Files:**
- Create: `src/retrieval/hybrid.py`
- Test: `tests/retrieval/test_hybrid.py`, `tests/retrieval/test_law_store_contract.py`

**Interfaces:**
- Consumes: `LawStore`, `ArticleHit`, `Article`, `normalize_*` (plan agent Task 8); `LawRepo`, `MemoryLawRepo`, `PgLawRepo` (Task 7); `EmbeddingClient`, `EmbeddingUnavailable` (Task 6); `BM25Index`, `TOKENIZERS`, `rrf`, `aggregate_articles` (Task 5); `TraceSink`.
- Produces:
  - `LawStoreStatus = Literal["ok", "empty", "bm25_only"]`.
  - `HybridLawStore(repo: LawRepo, embedder: EmbeddingClient | None, trace: TraceSink, clock: Callable[[], float] = time.monotonic, prefer_bonus: float = 1/65)` cài `LawStore`:
    - `async def start(self) -> None`: đọc `meta`; `None` hoặc `chunk_count == 0` thì `status = "empty"`; `embedding_model`/`dim` khác `embedder` thì `status = "bm25_only"` cho tới lần nạp lại kế tiếp; dựng `BM25Index` từ `chunk_rows()` với `meta.tokenizer`. Log lỗi chỉ metadata.
    - `status: LawStoreStatus` (thuộc tính, không chạm DB).
    - Mỗi `search`/`get`: nếu `clock() - last_check >= 60` thì đọc `meta`; khác bản đang giữ thì dựng chỉ mục mới rồi gán **một lần** vào thuộc tính (một tuple `(bm25, chunk_meta, version_dates)`). So cả `IndexMeta` (`corpus_hash`, `embedding_model`, `dim`, `tokenizer`, `chunk_count`, `synced_at`), không chỉ `corpus_hash`: spec §9.3 cần nạp lại khi model/dim/tokenizer đổi.
    - `search` theo spec §9.2. Dense bỏ qua khi `status == "bm25_only"` hoặc `embedder.embed` ném `EmbeddingUnavailable`. Cache LRU 512 mục khóa `sha256(query_nfc)`, giá trị vector.
    - Trace `retrieval_search` mỗi lần: `mode` (`"hybrid"`/`"bm25_only"`/`"dense_only"`/`"empty"`; `"empty"` khi kho trống hoặc không nhánh nào dùng được), `k`, `n_hits`, `latency_ms`, `fallback_reason` (`None`, mã `EmbeddingUnavailable.reason`, hoặc `"model_mismatch"`, `"no_embedder"`, `"tokenizer_unavailable"`), `dense_latency_ms`, `ok`, `error_code` (`"error"` cho lỗi không phải `AgentError`). Không có khóa `query`.
    - Bộ tách từ: `meta.tokenizer` có dạng `"tên@phiên bản"` (`TOKENIZER_VERSIONS` trong `tokenize.py`); không khớp bản cài (thiếu gói hoặc lệch phiên bản) thì lúc `start` không dựng BM25, `search` chạy dense (`status` `"ok"` nếu dense dùng được, ngược lại `"empty"`), `get` vẫn chạy vì kho có dữ liệu; lúc nạp lại thì giữ bản cũ.
    - `get` theo spec §9.5; `label = f"Điều {article} {short_label}"`; Postgres lỗi kết nối thì ném `AgentError(code="law_store_unavailable", message="Không truy cập được kho luật", retryable=True)`.
  - `test_law_store_contract.py`: hàm `law_store_contract(make_store)` chạy các test hiện có của `InMemoryLawStore` (plan agent Task 8, chuyển sang file này) trên `InMemoryLawStore`, `HybridLawStore(MemoryLawRepo)` và `HybridLawStore(PgLawRepo)` (skipif).

- [x] **Step 1: Viết test thất bại** (`MemoryLawRepo` + `FakeEmbeddingClient` trừ khi ghi khác):
  - Bộ hợp đồng chạy trên ba bản cài; mọi test cũ của `InMemoryLawStore` qua.
  - Lọc ngày: `search(..., on_date=2026-03-15, k=10)` không có Điều 3, 4; `on_date=2025-12-31` có thể có; `get("01/2026/TEST","3",2025-12-31)` khác `None`, `2026-01-01` là `None`.
  - `k=10` khi chỉ còn 4 điều hợp lệ: trả 4, không ném.
  - Hạ chế độ: `FakeEmbeddingClient(fail=EmbeddingUnavailable("rate_limited"))` → kết quả khác rỗng cho truy vấn có từ trong kho, trace `mode == "bm25_only"`, `fallback_reason == "rate_limited"`. `meta.embedding_model = "khac"` → `status == "bm25_only"`, không gọi embedder.
  - Cache: cùng truy vấn hai lần → `FakeEmbeddingClient.calls` có 1 lần `retrieval.query`.
  - Bảo mật: sau `search("MARKER-91c2 phạt 77%", ...)`, mọi bản ghi `MemoryTraceSink.records` và `caplog` không chứa `"MARKER-91c2"`.
  - (Review Focus) `get("01/2026/test", "Điều 5A", 2025-01-01)` và `get(..., " 5a. ", ...)` cùng trả điều `5a`.
  - (Review Focus) `search("!!! 123 ...", ...)` không ném; với embedder lỗi trả `[]`.
  - (Review Focus) Đổi `meta.corpus_hash` và dữ liệu của repo, tăng `clock` thêm 61 giây, chạy 20 `search` đồng thời bằng `asyncio.gather` trong lúc nạp lại: mỗi kết quả chỉ chứa `chunk_id` của toàn bộ bản cũ hoặc toàn bộ bản mới.
  - `meta` rỗng: `status == "empty"`, `search` trả `[]`, `get` trả `None`.
- [x] **Step 2–4:** FAIL → viết → PASS.
- [x] **Step 5:** Commit `feat(retrieval): hybrid law store with fallback, safety net and hot reload`.

### Task 10: Nối vào backend và CLI agent

**Files:**
- Modify: `src/api/services.py` (`build_services`), `src/api/app.py` (`lifespan` gọi `law_store.start()`, `/api/health`), `src/agent/cli.py` (`--law-store`), `Dockerfile`, `tests/jobs/test_cleanup.py`, `tests/api/test_app.py`
- Test: `tests/api/test_services_laws.py`

**Interfaces:**
- Consumes: Task 6, 7, 9; `Services`, `build_services`, `cleanup` (plan backend Task 4, 8).
- Produces:
  - `build_services(settings)`: có `database_url` và `llm_cfg.embeddings` thì `law_store = HybridLawStore(PgLawRepo(engine), OpenAICompatEmbeddingClient(llm_cfg.embeddings, usage, trace), trace)`; có `database_url` mà thiếu `embeddings` thì `HybridLawStore(PgLawRepo(engine), None, trace)` (`bm25_only`); không có `database_url` thì `InMemoryLawStore.load(settings.laws_path)` như cũ.
  - `lifespan` gọi `await law_store.start()` nếu store có `start`, trước khi nhận request.
  - `GET /api/health` → `{"status": "ok", "laws": "ok" | "empty" | "bm25_only" | "fixture"}`, đọc `law_store.status` đã giữ, không chạm DB.
  - `python -m src.agent.cli run ... --law-store postgres` dùng `DATABASE_URL` và cấu hình embedding như backend; mặc định giữ `--laws <fixture>`.
  - `Dockerfile`: bỏ copy `tests/fixtures/laws/`; không copy `laws/`.

- [x] **Step 1: Viết test thất bại:**
  - `build_services` với `database_url=None` dựng `InMemoryLawStore`; với `database_url` giả và engine giả dựng `HybridLawStore`.
  - `/api/health` với `InMemoryLawStore` trả `laws == "fixture"`; với `HybridLawStore` trên `MemoryLawRepo` rỗng trả `"empty"`.
  - (postgres, skipif) Sau `sync_corpus` fixture rồi `cleanup(store, now + 30 ngày)`: số dòng mọi bảng `law_*` không đổi.
- [x] **Step 2–4:** FAIL → viết → PASS.
- [x] **Step 5:** Commit `feat(api): wire hybrid law store into services and health`.

### Task 11: Bộ đo retrieval

**Files:**
- Create: `src/retrieval/eval.py`, `scripts/eval_retrieval.py`, `scripts/laws/draft_queries.py`, `evals/retrieval/queries.yaml` (rỗng: `[]`), `src/prompts/eval/draft_queries.md`
- Modify: `config/llm.example.yaml` (route `eval.draft_queries`)
- Test: `tests/retrieval/test_eval.py`

**Interfaces:**
- Consumes: Task 5, 7, 9; `LLMLike`, `PromptSet` (plan agent Task 10, 11).
- Produces:
  - `EvalQuery` theo schema spec §11.1, thêm `must_not: list[LawRef] = []`; `LawRef(law, article)`. `load_queries(path) -> list[EvalQuery]`; `scored(qs) -> list[EvalQuery]` chỉ giữ `status == "reviewed"`.
  - `recall_at(hits: list[LawRef], expected: list[LawRef], k: int) -> float | None` (`None` khi `expected` rỗng); `mrr(hits, expected) -> float | None`; `must_not_violations(hits, must_not) -> int`.
  - `HybridLawStore` cần thêm tham số `mode: Literal["bm25","dense","hybrid"] = "hybrid"` và một bộ tách từ ghi đè (tách lại `ChunkRow.embed_text` trong RAM, không đụng `tokens` trong DB) để `run_eval` đổi chế độ và tokenizer mà không đồng bộ lại.
  - `async def run_eval(queries, make_store: Callable[[str, str], HybridLawStore], modes=("bm25","dense","hybrid"), tokenizers=("syllable_bigram","pyvi","underthesea")) -> dict`: mỗi tổ hợp cho `recall@5`, `recall@10`, `mrr`, `must_not_violations`, `n`, `dense_latency_ms_mean`, `dense_latency_ms_p95` (đọc từ trace), và `by_law: {law: {recall@5, recall@10, mrr, n}}` theo văn bản của điều mong đợi đầu tiên; tokenizer thiếu gói thì ghi `"unavailable"`. Chế độ `dense` bỏ BM25 khỏi RRF.
  - `coverage(qs: list[EvalQuery], laws: list[str]) -> dict[str, int]`: số câu `reviewed` theo văn bản; `scripts/eval_retrieval.py` in cảnh báo khi một văn bản dưới 4 câu, hoặc 91/2015/QH13, 36/2005/QH11, 45/2019/QH14 dưới 15 câu, hoặc dưới 10 câu `must_not` (spec §11.1).
  - `scripts/eval_retrieval.py [--queries evals/retrieval/queries.yaml]`: dựng store từ `DATABASE_URL`, ghi `evals/results/retrieval-YYYY-MM-DD.json` kèm `corpus_hash`, `model`, `prefer_bonus`; in bảng Markdown.
  - `scripts/laws/draft_queries.py --per-law N [--law <số hiệu>]... [--per-law-override <số hiệu>=M]...`: chọn điều ngẫu nhiên từ phiên bản điều luật của văn bản đã qua cổng, gửi **nguyên văn điều đó** (không phải hợp đồng) cho `LLMLike.call(purpose="eval.draft_queries", content_origin="sample")`, nhận JSON `{query, style, group}`, nối vào `queries.yaml` với `status: draft`, `reviewed_by: null`, `expected` là điều đã chọn, `on_date` = `2026-09-15` nếu phiên bản có hiệu lực ngày đó, không thì `effective_from` của phiên bản (`pick_on_date(version, default=date(2026,9,15))`). Prompt `draft_queries.md` yêu cầu: điều khoản hợp đồng giả (`style: clause`) hoặc câu hỏi bằng ngôn ngữ luật (`style: legal`); không chép quá 6 từ liên tiếp từ điều luật; dùng tên bên giả.

- [x] **Step 1: Viết test thất bại:**
  - `recall_at([A,B,C], [C], 2) == 0.0`, `k=3` cho `1.0`; `mrr([A,C],[C]) == 0.5`; `expected=[]` cho `None`; `must_not_violations([A,B],[B]) == 1`.
  - `scored` bỏ câu `draft` và `rejected`.
  - `run_eval` trên `MemoryLawRepo` fixture với 3 câu `reviewed`: kết quả có khóa `"hybrid|syllable_bigram"` và `"dense|syllable_bigram"`; câu `must_not` Điều 3 với `on_date=2026-03-15` có `must_not_violations == 0`.
  - `draft_queries` với `FakeLLM` ghi đúng 2 mục `status: draft` và không ghi đè mục cũ.
  - `pick_on_date`: phiên bản hiệu lực từ `2027-01-01` cho `date(2027,1,1)`; phiên bản `2020-01-01`–`2030-06-30` cho `date(2026,9,15)`.
  - `run_eval` có `by_law["01/2026/TEST"]["n"] == 3`; `coverage` đếm đúng và bỏ câu `draft`.
- [x] **Step 2–4:** FAIL → viết → PASS.
- [x] **Step 5:** Commit `feat(evals): retrieval eval harness and query drafting`.

### Task 12: Nạp luật thật, đo baseline, cập nhật tài liệu

Task này có bước **người dùng phải làm**. Dừng và hỏi ở các bước đánh dấu.

**Files:**
- Create: `laws/sources.yaml`, `laws/raw/*.html`, `laws/parsed/*.yaml`, `laws/effective/*.yaml`, `laws/review/*.md`, `tests/fixtures/laws_pipeline/raw/vbpl_sample_luat.html`, `vbpl_sample_nghi_dinh.html`, `vbpl_sample_vbhn.html`, `evals/results/retrieval-YYYY-MM-DD.json`
- Modify: `src/retrieval/parse_html.py` (nếu cần), `src/retrieval/tables.py` + migration (chỉ nếu số chiều khác 1024), `README.md` (bảng recall), `CLAUDE.md` (mục 2, 10), spec §16 (ghi kết quả kiểm), `docs/superpowers/plans/2026-12-04-law-retrieval.md` (đánh dấu bước)

- [x] **Step 1: Kiểm các mục mở của spec §16 và ghi kết quả vào spec:** (kiểm trên DB dự án + đồng bộ thật ngày 2026-12-09: dim 1024, giới hạn 60.000 token/request, pgvector 0.8.7 có `halfvec`, `pg_search` có trong `pg_available_extensions` nhưng chưa cài — giữ BM25 trong RAM; xem spec §16)
  - Gọi thật `@cf/baai/bge-m3` qua `/v1/embeddings` với một câu tiếng Việt, in số chiều. Khác 1024 thì sửa `EMBED_DIM` và migration trước khi đi tiếp.
  - Cùng lời gọi, thử gửi nhiều văn bản trong một request (ví dụ 64 văn bản ngắn) để biết số văn bản tối đa provider nhận; ghi vào spec §16 (mục 4 đang ghi "cần kiểm").
  - Trên Neon: `SELECT extversion FROM pg_extension WHERE extname = 'vector'` (sau `CREATE EXTENSION`); ghi phiên bản, có `halfvec` không; `SELECT * FROM pg_available_extensions WHERE name = 'pg_search'`.
  - Bản quyền (spec §7, §16): đối chiếu Điều 15 Luật Sở hữu trí tuệ về văn bản quy phạm pháp luật; chỉ ghi kết quả vào spec §16, không chặn việc nạp.
- [x] **Step 2: Soạn `laws/sources.yaml`** (xong 2026-12-08) cho đủ 18 văn bản ở spec §2.1, theo thứ tự nhóm ở spec §7.1, với `source_url` trên vbpl.vn, `doc_type`, `known_amendments` (chỉ số hiệu có trong README §4), `number_confirmed: false`, `reviewed_by: null`. Luật Sở hữu trí tuệ: mở trang văn bản trên vbpl.vn, chép số hiệu gốc từ trang vào `law` (và `slug` theo `slugify_law`), giữ `number_confirmed: false`; không điền số hiệu từ trí nhớ. **Dừng, hỏi người dùng** duyệt: URL, dùng văn bản gốc hay hợp nhất (số VBHN; đã biết 60/VBHN-VPQH cho 54/2010/QH12), `effective_from` của mọi văn bản chưa có ngày trong spec §2.1 (36/2005/QH11 là `2006-01-01` theo README §5.4).
- [x] **Step 3: Kiểm parser trên trang thật trước khi nạp hàng loạt.** (xong 2026-12-08; VBHN Trọng tài tải thật ở Step 4 nhóm 3 qua DOCX, không có chú thích `[n]` — đã ghi spec mục 16) `uv run python -m scripts.laws.fetch 91-2015-qh13 145-2020-nd-cp 54-2010-qh12` (một luật, một nghị định, một văn bản hợp nhất). Bị chặn thì nhờ người dùng tải tay vào `laws/raw/`. Cắt một đoạn ngắn của mỗi loại thành `tests/fixtures/laws_pipeline/raw/vbpl_sample_luat.html`, `vbpl_sample_nghi_dinh.html`, `vbpl_sample_vbhn.html` (đoạn có chú thích sửa đổi), thêm test parse và test `extract_amendment_notes` cho chúng, chỉnh `parse_html.py`, `amendments.py` tới khi qua cùng mọi test Task 2. Ghi định dạng chú thích thật vào spec §16.
- [x] **Step 4: Nạp từng văn bản theo thứ tự spec §7.1.** Với mỗi văn bản, làm hết a–e rồi mới sang văn bản sau: (a–d xong 18/18 ngày 2026-12-08; e đồng bộ Postgres xong 2026-12-09 — `law_index_meta.synced_at` 04:41 UTC, 9.398 đoạn; dry-run kiểm lại thêm 0, giữ 9.398, xóa 0)
  - a. `fetch <slug>`, `parse <slug>`, `validate`. Lỗi đánh số do cấu trúc trang thì sửa parser (kèm test), không sửa YAML.
  - b. Override thủ công theo spec §6.3: 36/2005/QH11 có override `"*"` `effective_to: 2027-06-30` và override Chương VII `292-319` `effective_to: 2027-12-31`; 19/2023/QH15 có override `"*"` `effective_to: 2027-06-30`; 45/2019/QH14 có override `"*"` `effective_to: 2027-02-28`; `source` ghi "số hiệu chưa xác nhận". Văn bản đã bị sửa mà không đọc được chú thích: đề xuất ngày sàn (override `"*"` `effective_from`), ghi nguồn của ngày.
  - c. `validate` không còn lỗi nào ngoài `override_incomplete` (ngày chú thích chưa có) và `amendment_unaccounted`; liệt kê các lỗi đó trên phiếu.
  - d. `review_sheet <slug>`. **Dừng, người dùng đối chiếu**: xác nhận số hiệu (`number_confirmed: true`; phiếu hiện `detected_law` để đối chiếu), số điều (`expected_articles`), điền ngày còn thiếu từ nguồn chính thức, duyệt từng override (`reviewed_by`), rồi điền `reviewed_by` của văn bản. Chạy lại `validate` sạch lỗi.
  - e. Lần đầu: `uv run alembic upgrade head` trên Neon. Rồi `uv run python -m scripts.laws.sync_db --dry-run` (ghi `tokens_estimated`), rồi chạy thật. Ghi `SyncReport` vào báo cáo cho người dùng.
- [x] **Step 5: Đo kho đầy đủ** khi mọi văn bản đã qua cổng: (đo 2026-12-09, xem spec §16: bảng `law_*` 73 MB < 300 MB nên không đổi `halfvec`; 9.398 đoạn; BM25 dựng 0,72 giây, working set tiến trình sau dựng 228 MB < 512 MB; lần lấy đoạn đầu 112 giây do compute Neon có thể đang ngủ) `SELECT pg_size_pretty(sum(pg_total_relation_size(c.oid))) FROM pg_class c WHERE c.relname LIKE 'law_%'`; số đoạn; RSS và thời gian dựng chỉ mục BM25 khi backend khởi động. Ghi vào spec §16. Bảng `law_*` vượt 300 MB thì báo người dùng trước khi đổi `halfvec` (spec §8.2). Rủi ro đã thấy (2026-12-06): chỉ mục BM25 đo khoảng 150 MB trên kho giả 15.000 đoạn phân bố Zipf qua `syllable_bigram` (test Task 5 dùng token đều nên dưới 64 MB); nếu RSS thật vượt ngân sách 512 MB thì báo người dùng, phương án: bỏ bigram hiếm, cắt theo tần suất văn bản, intern từ.
- [ ] **Step 6 (kiểm tay 2026-12-17; còn hoãn nhóm L3/B2–B5 + gắn cờ cross-doc):** `uv run python -m scripts.laws.draft_queries --per-law 6 --per-law-override 91/2015/QH13=20 --per-law-override 36/2005/QH11=20 --per-law-override 45/2019/QH14=20` (dư để bù câu bị loại). **Dừng, người dùng duyệt từng câu** (`reviewed`/`rejected`, sửa `expected` nếu cần). Thêm tay ít nhất 10 câu `must_not` theo spec §11.1: Bộ luật Lao động với `on_date` từ `2027-03-01`; Luật Thương mại, Luật Bảo vệ quyền lợi người tiêu dùng từ `2027-07-01`; một điều đã bị sửa với `on_date` trước ngày sửa; một văn bản mới với `on_date` trước `effective_from` của nó. Thêm ít nhất 10 câu mà điều mong đợi ở văn bản khác văn bản "hiển nhiên" theo loại hợp đồng. Mục tiêu 120–150 câu `reviewed`; `coverage` không còn cảnh báo. Kiểm thêm phủ kiểu `clause`/`legal` và các nhóm L1–L5, B1–B5 (spec §11.1): `coverage` hiện chỉ cảnh báo theo văn bản và số câu `must_not`, nên đếm tay hai chiều này trước khi duyệt. **Kết quả đếm tay 2026-12-17:** 149 câu `reviewed` (100 `legal`, 49 `clause`); `coverage_warnings` 0 cảnh báo (18/18 văn bản ≥4 câu, ba luật lớn ≥15 câu, 10 câu `must_not`); nhóm đã gắn: L1 39, L2 5, L4 2, L5 1, B1 5, còn 97 câu `group: null`; **thiếu nhóm L3, B2, B3, B4, B5**. Ứng viên cross-doc đếm tay 13 câu (điều mong đợi ở văn bản khác văn bản "hiển nhiên" theo loại hợp đồng): q021, q026, q033, q041–q043, q091, q112–q115, q134–q136. Chưa thêm câu/gắn nhãn nhóm/cờ cross-doc vì spec §11.1 yêu cầu người dùng duyệt từng câu; phần này hoãn tới khi người dùng duyệt.
- [x] **Step 7 (xong phần chính 2026-12-16/17; hoãn quét `prefer_bonus`):** `uv sync --group eval` rồi `uv run python -m scripts.eval_retrieval`. Chọn tokenizer theo spec §8.3 (ưu tiên `syllable_bigram` nếu chênh recall@10 dưới 0,02 so với cách tốt nhất); đổi `DEFAULT_TOKENIZER` nếu cần và đồng bộ lại. Chọn `pyvi` hoặc `underthesea` thì phải chuyển gói đó từ nhóm `eval` sang phụ thuộc chính và cập nhật Dockerfile, vì store từ chối chạy BM25 khi thiếu gói. `must_not_violations` khác 0 là lỗi phải sửa trước khi xong. So `prefer_bonus` mặc định `1/65` với ít nhất một giá trị khác trên cùng bộ câu; giữ mặc định nếu recall@10 không tăng (spec §9.2 nói chỉnh bằng recall@k). Độ trễ dense p95 trên 50 ms thì báo người dùng (điều kiện thêm HNSW, spec §8.2). **Kết quả 2026-12-17:** 3 tokenizer (`syllable_bigram`, `pyvi`, `underthesea`) đều chạy; `must_not_violations` = 0 mọi tổ hợp; hybrid recall@10 0.9448/0.9379/0.9448 → giữ `syllable_bigram@1`. **Hoãn quét `prefer_bonus`:** `eval_retrieval` gọi `store.search(...)` không truyền `prefer_laws` nên bonus không tham gia xếp hạng, và `queries.yaml` không có `contract_type` để ánh xạ `rules/law_priority.yaml`; muốn quét đúng phải thêm nhãn `contract_type` cho câu hỏi (chờ người dùng duyệt) — giữ mặc định `1/65`.
- [x] **Step 7b (2026-12-16, người dùng duyệt sau Step 7; đo lại 2026-12-17):** Thêm HNSW vì dense p95 đo được ≈ 1,8 giây >> 50 ms: migration `0003_law_hnsw` tạo `ix_law_chunks_embedding_hnsw (embedding vector_cosine_ops)`; `PgLawRepo.dense_search` đặt `hnsw.iterative_scan = 'strict_order'`, `hnsw.ef_search = 100` theo phiên; chạy `uv run alembic upgrade head` trên database thật; chạy lại `eval_retrieval` so recall@10 ba chế độ trước/sau và đo lại p95; ghi số vào spec §16 và README. **Số đo 2026-12-17** (`evals/results/retrieval-2026-12-17.json`): recall@10 giữ nguyên so với baseline (bm25 0.7862, dense 0.9586, hybrid 0.9448), `must_not` 0; dense mean/p95 2428/2805 ms (baseline 1822/1802 ms), hybrid 2384/2538 ms; probe raw asyncpg lúc ấm ~240 ms/câu. Đã ghi spec §16, README Phụ lục A. Còn lại: quét `prefer_bonus` như Step 7 nêu (hoãn).
- [x] **Step 8 (xong 2026-12-17):** Thêm bảng recall@5, recall@10, MRR theo chế độ (`bm25`, `dense`, `hybrid`), bảng recall@10 theo văn bản và độ trễ dense vào README (Phụ lục A). Sửa `CLAUDE.md` mục 2 dòng Kho luật thành "Đã có code, đã nạp đủ 18 văn bản README §4"; mục 10 đã có các lệnh:

```powershell
uv run python -m scripts.laws.fetch <slug>
uv run python -m scripts.laws.parse <slug>
uv run python -m scripts.laws.validate
uv run python -m scripts.laws.review_sheet <slug>
uv run python -m scripts.laws.sync_db --dry-run
uv run python -m scripts.eval_retrieval
```

- [ ] **Step 9 (kiểm chứng xong 2026-12-17; commit chưa làm theo chỉ đạo người dùng):** Chạy `uv run pytest -v`, `uv run ruff check .`, `uv run mypy`. Kỳ vọng tất cả qua (test Postgres SKIP nếu không có `TEST_DATABASE_URL`, ghi rõ). Commit theo từng nhóm văn bản khi nhóm đó đã đồng bộ (`feat(laws): load <nhóm>`), và commit cuối `feat(evals): retrieval baseline on full law corpus`. **Kết quả 2026-12-17:** `.venv/Scripts/python.exe -m pytest -q` → 1328 passed, 46 skipped (không có `TEST_DATABASE_URL`); `uv run ruff check .` → All checks passed; `.venv/Scripts/python.exe -m mypy` → Success, 130 file. Chưa commit/push/merge.

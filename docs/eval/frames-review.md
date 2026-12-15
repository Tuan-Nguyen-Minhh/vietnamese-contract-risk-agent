# Phiếu kiểm nguồn khung hợp đồng và Langfuse — Task 11 plan eval

Ngày tra cứu: 2026-12-09. Nhánh `feat/law-retrieval`, HEAD trước phiếu này
`cf51e62` (commit sửa SDK kèm theo: `1de8287`, xem mục 4).

Trạng thái: **đã duyệt ngày 2026-12-09** (plan eval Task 11, Step 4–5: người
dùng chốt các quyết định ở mục 5 bên dưới; phiếu này commit kèm theo quyết
định đã duyệt).

## Phương pháp và giới hạn tra cứu

- Chỉ tra nguồn chính thức cho luật/mẫu: CSDL quốc gia về pháp luật
  (vbpl.vn), Cổng thông tin điện tử Chính phủ (chinhphu.vn và miền dữ liệu
  của cổng), Công báo Chính phủ (congbao.chinhphu.vn). Langfuse chỉ tra
  langfuse.com và gói SDK đã cài (kiểm bằng `inspect`, mục 3).
- Trang chi tiết văn bản của vbpl.vn tải nội dung bằng JavaScript: fetch
  trực tiếp chỉ thấy khung "Đang tải dữ liệu...". Bằng chứng trích từ vbpl.vn
  trong phiếu này lấy từ kết quả tìm kiếm trả về đúng nội dung trang đó
  (trạng thái hiệu lực, số điều, phụ lục). URL ghi trong phiếu là URL trang
  văn bản mà kết quả tìm kiếm trả về; không có URL nào tự bịa. Trước khi chép
  nguyên văn mẫu ở Task 12, cần mở lại trang văn bản gốc để đối chiếu từng
  chữ (đặc biệt với Nghị định 96/2024/NĐ-CP đã được sửa một phần).
- Kết luận hiệu lực dưới đây là tình trạng trên vbpl.vn tại ngày tra, gồm
  cả các văn bản 2026 vừa được sửa/bãi bỏ một phần.

## 1. Step 1 — Mẫu hợp đồng chính thức theo từng loại

Kết luận ngắn: **không loại nào trong sáu loại có mẫu hợp đồng chung do văn
bản quy phạm pháp luật ban hành kèm theo còn hiệu lực để dùng làm khung**.
Các mẫu chính thức tìm thấy đều thuộc ngành hẹp (bất động sản/nhà ở, giúp
việc gia đình, xây dựng) hoặc đã hết hiệu lực. Đề xuất khung cho từng loại ở
mục 4; quyết định cuối chờ người dùng duyệt.

| Loại (`contract_type`) | Mẫu chung chính thức còn hiệu lực? | Đề xuất khung |
|---|---|---|
| `mua_ban_hang_hoa` | Không | Khung LLM (ghi nhận mẫu ngành ở dưới) |
| `dich_vu` | Không | Khung LLM |
| `thuong_mai` | Không | Khung LLM |
| `lao_dong` | Không (chỉ có nội dung tối thiểu) | Khung LLM dựng theo nội dung tối thiểu của luật |
| `thue_tai_san` | Không | Khung LLM (phương án mẫu thuê nhà ở chờ duyệt) |
| `vay` | Không | Khung LLM (loại vay chờ duyệt) |

### 1.1. `mua_ban_hang_hoa`

- Luật Thương mại số 36/2005/QH11, Điều 24 (hợp đồng mua bán hàng hóa thể
  hiện bằng lời nói, bằng văn bản hoặc bằng hành vi cụ thể; loại phải lập
  thành văn bản thì tuân theo quy định đó) — không có phụ lục mẫu hợp đồng
  mua bán hàng hóa kèm theo luật. Nguồn: bản hợp nhất Luật Thương mại trên
  cổng Chính phủ,
  https://datafiles.chinhphu.vn/cpp/files/vbpq/2025/9/113-vbhn-vpqh.pdf
- Mẫu ngành đã tra thấy nhưng không dùng làm khung hàng hóa chung:
  - Nghị định số 96/2024/NĐ-CP (Điều 12 khoản 2; Phụ lục I Mẫu số Ia mua bán
    căn hộ chung cư, Mẫu số Ib thuê mua căn hộ chung cư, Mẫu số Ic mua bán,
    cho thuê mua nhà ở riêng lẻ) — mẫu kinh doanh bất động sản, không phải
    mua bán hàng hóa thông thường. Nguồn: Công báo Chính phủ
    https://congbao.chinhphu.vn/van-ban/nghi-dinh-so-96-2024-nd-cp-42491.htm
    (ban hành 24/07/2024, hiệu lực 01/08/2024). Văn bản này đã được sửa một
    phần bởi Nghị định số 54/2026/NĐ-CP (bãi bỏ một số mục phụ lục; phần tra
    được không thấy bãi bỏ Phụ lục I/II) — cần đối chiếu toàn văn trước khi
    chép bất kỳ mẫu nào.
  - Thông tư số 16/2023/TT-BCT ban hành mẫu hợp đồng mua bán điện phục vụ
    mục đích sinh hoạt tại Phụ lục — vbpl.vn ghi "Hết hiệu lực toàn bộ"
    (ngày cập nhật 13/04/2026) nên không còn dùng được:
    https://vbpl.vn/van-ban/chi-tiet/thong-tu-so-16-2023-tt-bct-huong-dan-ve-hop-dong-mua-ban-dien-phuc-vu-muc-dich-sinh-hoat--162181
  - Quyết định số 07/2024/QĐ-TTg là danh mục sản phẩm, hàng hóa, dịch vụ
    phải *đăng ký* hợp đồng theo mẫu (gồm mua bán căn hộ chung cư) — nghĩa
    vụ đăng ký của doanh nghiệp, không phải mẫu do Nhà nước ban hành:
    https://congbao.chinhphu.vn/van-ban/quyet-dinh-so-07-2024-qd-ttg-42107.htm

### 1.2. `dich_vu`

- Không tìm thấy mẫu hợp đồng dịch vụ chung ban hành kèm văn bản quy phạm
  pháp luật trên vbpl.vn. Mẫu ngành liên quan: Thông tư số 02/2023/TT-BXD
  công bố mẫu hợp đồng tư vấn xây dựng (Phụ lục II), mẫu hợp đồng thi công
  xây dựng (Phụ lục III), mẫu EPC (Phụ lục IV) tại Điều 7 — vbpl.vn ghi
  "Còn hiệu lực" (hiệu lực 20/04/2023): 
  https://vbpl.vn/van-ban/chi-tiet/thong-tu-so-02-2023-tt-bxd-huong-dan-mot-so-noi-dung-ve-hop-dong-xay-dung--159838
  Đây là hợp đồng xây dựng giữa chủ đầu tư và nhà thầu, không dùng làm khung
  dịch vụ chung.

### 1.3. `thuong_mai`

- Luật Thương mại số 36/2005/QH11 không có phụ lục mẫu hợp đồng thương mại
  chung (Điều 24 như mục 1.1; nguồn PDF hợp nhất ở trên).
- Các "mẫu hợp đồng" trong lĩnh vực thương mại điện tử mà kết quả tra trả về
  là hồ sơ do thương nhân tự lập nộp kèm đăng ký (ví dụ khoản 5 Điều 13
  Thông tư số 47/2014/TT-BCT: hồ sơ đăng ký website thương mại điện tử gồm
  "Mẫu hợp đồng dịch vụ hoặc thỏa thuận hợp tác..." do thương nhân chuẩn
  bị), không phải mẫu Nhà nước ban hành: 
  https://vbpl.vn/van-ban/chi-tiet/thong-tu-so-47-2014-tt-bct-ve-quan-ly-website-thuong-mai-dien-tu--44378
- Kết quả tra với `site:vbpl.vn` cho cụm mẫu hợp đồng thương mại ban hành
  kèm phụ lục không cho văn bản nào có mẫu hợp đồng thương mại chung.

### 1.4. `lao_dong`

- Bộ luật Lao động số 45/2019/QH14 Điều 21 quy định *nội dung chủ yếu* của
  hợp đồng lao động, Thông tư số 10/2020/TT-BLĐTBXH Điều 3 quy định chi tiết
  các nội dung chủ yếu đó (thông tin hai bên, công việc và địa điểm, thời
  hạn, lương và phụ cấp, nâng bậc/nâng lương, thời giờ làm việc/nghỉ ngơi,
  bảo hộ lao động, bảo hiểm xã hội/y tế/thất nghiệp, đào tạo...). Thông tư
  10/2020 **không ban hành mẫu hợp đồng lao động**; phụ lục duy nhất của nó
  là danh mục nghề ảnh hưởng xấu tới chức năng sinh sản. vbpl.vn ghi Thông
  tư này "Còn hiệu lực" (hiệu lực 01/01/2021):
  https://vbpl.vn/van-ban/chi-tiet/146696
- Mẫu số 01 tại Phụ lục ban hành kèm Thông tư số 47/2015/TT-BLĐTBXH (điều
  khoản được vbpl.vn trích: ủy quyền giao kết "theo mẫu số 01 tại Phụ lục")
  đã hết hiệu lực: Điều 12 khoản 2 Thông tư số 10/2020/TT-BLĐTBXH bãi bỏ
  Thông tư số 47/2015/TT-BLĐTBXH kể từ ngày Thông tư 10/2020 có hiệu lực.
- Nghị định số 145/2020/NĐ-CP (vbpl.vn: "Hết hiệu lực một phần", cập nhật
  08/05/2026) Phụ lục V có Mẫu số 01/PLV là hợp đồng lao động *giúp việc gia
  đình* — ngành hẹp, không dùng làm khung hợp đồng lao động chung:
  https://vbpl.vn/van-ban/chi-tiet/152668
- Một trang của Bộ Tư pháp (htpldn.moj.gov.vn, mục phổ biến pháp luật doanh
  nghiệp) đăng "Mẫu Hợp đồng lao động" nhưng tự ghi là mẫu tham khảo kèm
  file, không phải phụ lục ban hành kèm văn bản; không dùng theo nguyên tắc
  spec eval mục 4.2.

### 1.5. `thue_tai_san`

- Không tìm thấy mẫu hợp đồng thuê tài sản chung ban hành kèm văn bản quy
  phạm pháp luật.
- Mẫu ngành liên quan đến thuê *nhà ở*:
  - Thông tư số 05/2024/TT-BXD Điều 12: Mẫu hợp đồng cho thuê nhà ở phục vụ
    tái định cư, nhà ở cũ thuộc tài sản công (Phụ lục V), mẫu hợp đồng cho
    thuê nhà ở xã hội (Mẫu số 03 Phụ lục VI), cùng các mẫu mua bán/thuê mua
    nhà ở phục vụ tái định cư và nhà ở xã hội. vbpl.vn ghi "Hết hiệu lực
    một phần" (cập nhật 08/05/2026), đã được sửa bởi Thông tư số
    09/2025/TT-BXD, Thông tư số 32/2025/TT-BXD và Thông tư số
    08/2026/TT-BXD (phần tra được chỉ sửa hồ sơ nhà ở xã hội, không thấy sửa
    Điều 12):
    https://vbpl.vn/van-ban/chi-tiet/thong-tu-so-05-2024-tt-bxd-quy-dinh-chi-tiet-mot-so-dieu-cua-luat-nha-o--169122
  - Nghị định số 96/2024/NĐ-CP Phụ lục II là mẫu hợp đồng thuê nhà ở trong
    kinh doanh bất động sản (nguồn Công báo ở mục 1.1).
  - Thông tư về cho thuê tài chính của Ngân hàng Nhà nước quy định nội dung
    tối thiểu của hợp đồng cho thuê tài chính; phần tra được không thấy
    phụ lục mẫu.

### 1.6. `vay`

- Thông tư số 39/2016/TT-NHNN Điều 23 quy định thỏa thuận cho vay phải lập
  thành văn bản với nội dung tối thiểu, và khoản 4 cùng điều này quy định
  trường hợp tổ chức tín dụng *sử dụng hợp đồng theo mẫu* thì phải niêm yết
  công khai hợp đồng theo mẫu đó — tức mẫu do tổ chức tín dụng tự ban hành,
  Thông tư 39/2016 không ban hành mẫu kèm phụ lục. vbpl.vn ghi "Hết hiệu
  lực một phần" (cập nhật 08/05/2026):
  https://vbpl.vn/van-ban/chi-tiet/thong-tu-so-39-2016-tt-nhnn-quy-dinh-ve-hoat-dong-cho-vay-cua-to-chuc-tin-dung-chi-nhanh-ngan-hang-nuoc-ngoai-doi-voi-khach-hang--118230
- Không tìm thấy mẫu hợp đồng vay dân sự ban hành kèm văn bản. Khung vay
  theo hướng nào (vay dân sự theo Bộ luật Dân sự hay tín dụng ngân hàng
  theo Điều 23 Thông tư 39/2016) là quyết định chờ duyệt ở mục 5.

## 2. Step 2 — Đối tượng không được bảo hộ quyền tác giả

Lấy nguyên văn từ kho luật cục bộ đã duyệt bằng `load_corpus` trên thư mục
`laws/` (không dùng trí nhớ):

- Văn bản: Luật Sở hữu trí tuệ số **50/2005/QH11** ("Luật Sở hữu trí tuệ
  2005" trong `laws/sources.yaml`), **Điều 15** "Các đối tượng không thuộc
  phạm vi bảo hộ quyền tác giả", **khoản 2**. Bản hiện hành trong kho có
  `effective_from` 2026-04-01 (kèm sửa đổi đã biết `131/2025/QH15` ghi trong
  `laws/sources.yaml`, người duyệt `tuan`).
- Nguyên văn khoản 2 (đúng từng chữ trong `laws/parsed/50-2005-qh11.yaml`):

  > 2. Văn bản quy phạm pháp luật, văn bản hành chính, văn bản khác thuộc lĩnh vực tư pháp và bản dịch chính thức của văn bản đó.

- URL nguồn của văn bản trong `laws/sources.yaml`:
  https://vbpl.vn/van-ban/chi-tiet/luat-so-huu-tri-tue-so-50-2005-qh11--16748

Kết luận: có đủ căn cứ pháp lý để chép nguyên văn mẫu hợp đồng ban hành kèm
văn bản quy phạm pháp luật ở Task 12 (khi lấy mẫu từ văn bản gốc trên
vbpl.vn/Công báo). Khung do LLM tự soạn không thuộc đối tượng này nhưng vẫn
ghi `frame.kind: llm_frame` như spec eval mục 4.2.

## 3. Step 3 — Langfuse: SDK thật, hạn mức, vùng, chia sẻ công khai

### 3.1. SDK đã cài và đối chiếu `LangfuseLike`

Gói đã cài trong `.venv`: `langfuse==5.3.0` (`importlib.metadata.version`).
Tài liệu chính thức xác nhận "Python SDK v5 is the current major version"
và API cũ kiểu v2 (`trace()`, `span()`, `generation()`) đã deprecated —
nguồn: https://python.reference.langfuse.com/langfuse (tra 2026-12-09).

Kiểm bằng `inspect.signature` trên gói đã cài (2026-12-09):

- `Langfuse.__init__(*, public_key=None, secret_key=None, base_url=None,
  host=None, ...)`: `host` chỉ còn là bí danh đã cũ của `base_url` (tài liệu
  tham chiếu của SDK ghi rõ "host: Deprecated. Use base_url instead").
- Client **không có** các phương thức `trace`, `observation`, `score`,
  `upsert_dataset_item`, `link_dataset_run` mà `SdkLangfuse` của Task 6 giả
  định và ủy quyền cùng tên. Từng phương thức đều sẽ `AttributeError` với
  SDK thật.
- `flush()` của SDK không nhận tham số (Task 6 gọi `flush(timeout_s)` nên
  cũng sai chữ ký); `shutdown()` có nhưng đóng hẳn client.

Bảng ánh xạ đúng của SDK v5.3.0 cho từng phương thức `LangfuseLike`:

| `LangfuseLike` (Task 6) | API thật của SDK 5.3.0 (chữ ký đã inspect) | Ghi chú |
|---|---|---|
| `trace(id, name, tags, metadata)` | Không có hàm tạo trace; trace hình thành từ observation gốc, đặt qua `trace_context={"trace_id": ...}` khi tạo observation đầu tiên. Trace id phải là 32 ký tự hex thường: `create_trace_id(*, seed=None)` | Adapter đổi run_id bất kỳ thành trace id SDK bằng `create_trace_id(seed=run_id)` (xác định, khớp cả khi gọi `score` từ nơi khác) |
| `observation(kind="span"/"generation", ...)` | `start_observation(*, trace_context=None, name, as_type="span"/"generation", input=None, output=None, metadata=None, model=None, usage_details=None, completion_start_time=None, ...)` trả về wrapper có `.id`, `.update(...)`, `.end(*, end_time=None)` (nanosecond từ epoch); cha con nối bằng `trace_context["parent_span_id"]` | SDK tự sinh span id (không nhận id của ta) và không nhận `start_time` → adapter giữ wrapper theo id của ta, `update()` khi sink phát lại cùng id, `end()` ở `flush()`; generation truyền thêm `completion_start_time=start` |
| `observation(kind="event", ...)` | `create_event(*, trace_context=None, name, input=None, output=None, metadata=None, ...)` | Trả về event, kết thúc ngay |
| `score(trace_id, name, value, comment)` | `create_score(*, name, value, trace_id=None, comment=None, ...)` | Đổi trace_id sang id SDK như trên |
| `upsert_dataset_item(dataset, item_id, input, expected_output)` | `create_dataset_item(*, dataset_name, input=None, expected_output=None, id=None, source_trace_id=None, ...)` — docstring của SDK: "Upserts if an item with id already exists" | Đặt `dataset_name=dataset`, `id=item_id` |
| `link_dataset_run(dataset, run_name, item_id, trace_id)` | Không có API công khai tương ứng trong SDK v5; liên kết dataset run do `run_experiment(...)` của SDK quản lý nội bộ | Adapter chỉ ghi lại liên kết và cảnh báo (xem mục 4) |
| `flush(timeout_s)` | `flush()` không tham số; `shutdown()` đóng client | Adapter kết thúc các span đang mở rồi gọi `flush()` |

Chữ ký trên trích đúng bản gốc đã inspect; mô tả rút gọn các tham số ít liên
quan đã lược bằng dấu `...`.

### 3.2. Hạn mức gói Cloud miễn phí, vùng dữ liệu, chia sẻ công khai

Nguồn fetch trực tiếp ngày 2026-12-09:

- Giá và hạn mức — https://langfuse.com/pricing: gói **Hobby (Free)**: 50k
  billable units/tháng; 30 ngày truy cập dữ liệu (data access); 2 người
  dùng; không cần thẻ tín dụng. FAQ cùng trang: một billable unit là một
  trace, observation, score hoặc facet result. Gói Core 29 USD/tháng (100k
  units, 90 ngày), Pro 199 USD/tháng (100k units, 3 năm) để đối chiếu.
- Vùng dữ liệu — https://langfuse.com/security/data-regions: US
  (`https://us.cloud.langfuse.com`, Oregon `us-west-2`), EU
  (`https://cloud.langfuse.com`, Ireland `eu-west-1`), Japan
  (`https://jp.cloud.langfuse.com`, Tokyo `ap-northeast-1`); HIPAA chỉ
  Enterprise. Các vùng tách biệt hoàn toàn dữ liệu và tài khoản; đổi vùng
  phải tạo tài khoản mới. Kết nối bằng biến môi trường `LANGFUSE_BASE_URL`
  hoặc tham số `base_url`.
- Chia sẻ công khai một trace —
  https://langfuse.com/docs/observability/features/url: làm qua UI ("⋯" →
  "Make Public") hoặc SDK (`set_current_trace_as_public()`,
  `span.set_trace_as_public()`), nhưng **gói Hobby và Core: Not Available**;
  Pro cần Teams Add-on, Enterprise có sẵn. Hệ quả: link trace công khai cho
  README (spec eval mục 10.3) không làm được trên gói Hobby.

Ngày tra: 2026-12-09 cho cả ba URL trên.

## 4. Step 4 — Đề xuất và phần code đã sửa

### 4.1. Phần code (ngoại lệ duy nhất của Task 11)

API SDK thật **khác** giả định ở Task 6 (kho bằng chứng mục 3.1) nên đã sửa
`src/llm/langfuse_client.py` (chỉ `SdkLangfuse` và tham số `base_url`) kèm
stub SDK cập nhật trong `tests/agent/test_langfuse_sink.py`:

- Commit riêng: `1de8287` — `fix(tracing): align SdkLangfuse with installed
  SDK API` (2 file: `src/llm/langfuse_client.py`,
  `tests/agent/test_langfuse_sink.py`).
- Kiểm chứng: test mục tiêu `tests/agent/test_langfuse_sink.py` 9 passed;
  toàn bộ suite 1320 passed/47 skipped; `ruff check .` sạch; `mypy` sạch
  (130 source files). Ngoài ra đã chạy adapter với client SDK thật 5.3.0
  (khóa giả, `tracing_enabled=False`, không gọi mạng) cho trace/span/
  generation/event/flush đều không lỗi. Chưa kiểm chứng đầu-cuối với khóa
  Langfuse thật (chưa có khóa) và chưa gửi được span thật lên Cloud.
- Giới hạn còn lại của adapter (cần người dùng chấp nhận hoặc xử lý ở task
  sau, không tự mở rộng phạm vi Task 11):
  1. `link_dataset_run` không gọi được SDK: chỉ ghi vào
     `SdkLangfuse.dataset_links` và log cảnh báo. Dataset item vẫn được
     upsert thật; trace chưa liên kết được vào experiment run.
  2. Tên trace và tags không đặt trực tiếp qua `start_observation` (SDK dùng
     `propagate_attributes` theo context): adapter gộp metadata của trace và
     danh sách tags vào metadata của observation đầu tiên của trace.
  3. `flush()` kết thúc mọi span đang mở của client dùng chung. Khi nhiều
     lượt chạy song song dùng chung một client (eval mặc định concurrency
     2), việc đóng một sink có thể kết thúc sớm span của lượt chạy còn lại;
     cập nhật sau đó vào span đã kết thúc sẽ bị SDK bỏ qua.
  4. SDK không nhận `start_time` khi tạo observation: thời gian bắt đầu của
     span/generation là lúc SDK tạo span trong luồng xử lý của sink, trừ
     `completion_start_time` của generation được truyền từ `start` đã tính
     ở sink.

Ghi chú vào plan: Task 11 của `docs/superpowers/plans/2026-12-04-eval.md`
giữ nguyên các ô chưa tích (Step 1–4) vì phiếu này mới là bản chờ duyệt;
Step 5 (commit phiếu) chỉ làm sau khi người dùng duyệt.

### 4.2. Đề xuất khung cho từng loại hợp đồng

| Loại | Khung đề xuất | Căn cứ dựng khung |
|---|---|---|
| `mua_ban_hang_hoa` | Khung LLM (`frame.kind: llm_frame`) | Cấu trúc thông dụng spec eval mục 4.2; hình thức theo Điều 24 Luật Thương mại 36/2005/QH11 |
| `dich_vu` | Khung LLM | Cấu trúc thông dụng spec eval mục 4.2 (không dùng mẫu tư vấn xây dựng Thông tư 02/2023/TT-BXD vì là hợp đồng xây dựng) |
| `thuong_mai` | Khung LLM | Như `mua_ban_hang_hoa`; phân biệt với mẫu hồ sơ thương mại điện tử do thương nhân tự lập |
| `lao_dong` | Khung LLM | Dựng theo nội dung chủ yếu của Điều 21 Bộ luật Lao động 45/2019/QH14 và Điều 3 Thông tư 10/2020/TT-BLĐTBXH (đây cũng là khung sát luật nhất trong sáu loại) |
| `thue_tai_san` | Khung LLM | Phương án thay thế chờ duyệt: mẫu hợp đồng thuê nhà ở Phụ lục II Nghị định 96/2024/NĐ-CP nếu thu hẹp loại này thành thuê nhà ở |
| `vay` | Khung LLM | Theo loại vay được duyệt ở mục 5: tối thiểu nội dung Điều 23 Thông tư 39/2016/TT-NHNN (vay tín dụng) hoặc khung vay dân sự |

### 4.3. Đề xuất provider/model cho `eval.judge`

Giá lấy nguyên từ cấu hình, không tự bổ sung giá thị trường:

- `config/llm.example.yaml`: `routes["eval.judge"] = ["paid_example",
  "gemini"]`; `paid_example` là provider **mẫu** (`base_url:
  https://api.example.com/v1`, model `paid-model-example`,
  `price_in_per_mtok: 1.0`, `price_out_per_mtok: 2.0`, `paid: true`) — giá
  1,0/2,0 USD mỗi triệu token này là số trong file mẫu, không phải giá thật
  của nhà cung cấp nào.
- `config/llm.yaml` cục bộ (đã kiểm ngày 2026-12-09):
  `routes["eval.judge"] = ["gemini", "groq"]`, cả hai `price_in_per_mtok:
  0.0` và `price_out_per_mtok: 0.0` — tức **giá trong config hiện tại là
  0/mẫu** cho giám khảo. Họ model: `gemini` (family gemini), `groq`
  (family groq); bộ chạy bỏ qua provider cùng họ với model agent đã dùng
  theo spec eval mục 8.3.

Đề xuất: giữ route cục bộ `["gemini", "groq"]` cho lần chạy đầu (giá 0);
trước Task 14, người dùng chọn provider trả phí thật thay `paid_example`
trong file mẫu và bổ sung vào `config/llm.yaml` cục bộ nếu muốn giám khảo
trả phí đúng spec mục 8.3 (trần `judge_max_cost_usd` mặc định 2 USD đã có
trong code giám khảo). Không đề xuất tên provider trả phí cụ thể vì chưa có
giá thật trong cấu hình và Task 11 cấm bịa giá ngoài cấu hình.

### 4.4. Đề xuất vùng Langfuse

Đề xuất **EU** (`https://cloud.langfuse.com`, Ireland): là vùng mặc định mà
`host`/`base_url` của SDK hướng tới khi không chọn vùng, biến
`LANGFUSE_HOST` trong `.env.example` đặt theo vùng này. US và Japan là lựa
chọn thay thế (địa lý gần Việt Nam hơn: Japan/Tokyo) — đổi vùng là tạo tài
khoản mới nên cần chốt trước khi gửi trace thật.

Gói đề xuất: **Hobby (Free)** cho eval và demo (50k units/tháng, 30 ngày
truy cập dữ liệu) với hệ quả đã nêu: không có chia sẻ công khai trace ở gói
này. Ước lượng thô từ định nghĩa billable unit của Langfuse: một lượt chạy
eval gồm 1 trace + vài chục observation + 7 score, nhỏ hơn nhiều so với
50.000 units/tháng cho cỡ dataset 24 hợp đồng × 3 lần (số observation chính
xác mỗi lượt phụ thuộc số lời gọi LLM/tool, không khẳng định con số cụ thể
nào trong phiếu này).

## 5. Chờ người dùng duyệt

Quyết định đã duyệt ngày 2026-12-09:

1. **Khung:** cả sáu loại dùng khung LLM (`llm_frame`); không dùng mẫu ngành
   cho `thue_tai_san`/`lao_dong` (mục 6 vì vậy không áp dụng).
2. **`vay`:** làm **cả hai** — vay dân sự (Bộ luật Dân sự) và vay tín dụng
   ngân hàng (nội dung tối thiểu Điều 23 Thông tư 39/2016/TT-NHNN) trong ba
   hợp đồng `vay-01..03` ở Task 13.
3. **`eval.judge`:** chạy free trước bằng route cục bộ `["gemini", "groq"]`
   (giá 0 trong config); trần chi phí giữ mặc định 2 USD/lần chạy eval.
4. **Langfuse:** vùng EU, gói Hobby (chấp nhận không chia sẻ công khai trace
   được ở gói này).
5. **Giới hạn adapter SDK (mục 4.1):** chấp nhận, đi tiếp Task 12; xử lý sau
   nếu eval thật cho thấy ảnh hưởng.

1. **Khung từng loại**: duyệt đề xuất cả sáu loại dùng khung LLM
   (`frame.kind: llm_frame`), hay dùng mẫu ngành cho `thue_tai_san` (mẫu
   thuê nhà ở Phụ lục II Nghị định 96/2024/NĐ-CP) và/hoặc `lao_dong` (mẫu
   giúp việc gia đình Mẫu số 01/PLV Nghị định 145/2020/NĐ-CP) dù lệch phạm
   vi loại hợp đồng.
2. **Loại `vay` là vay nào**: vay dân sự (Bộ luật Dân sự) hay vay tín dụng
   ngân hàng (xây khung theo nội dung tối thiểu Điều 23 Thông tư
   39/2016/TT-NHNN). Quyết định này đổi khung và các lỗi cài cho `vay-01..03`
   ở Task 13.
3. **Provider trả phí cho `eval.judge`**: chọn provider/model thật thay
   `paid_example`, hay chạy giám khảo free (`gemini`/`groq`, giá 0 trong
   config hiện tại) ở lần đầu; xác nhận trần chi phí giám khảo giữ mặc định
   2 USD/lần chạy eval.
4. **Vùng Langfuse Cloud**: EU (đề xuất), US hay Japan; và xác nhận dùng gói
   Hobby dù **không chia sẻ công khai trace được** (ảnh hưởng mục link trace
   trong README theo spec eval mục 10.3) hay nâng gói.
5. **Giới hạn adapter SDK** ở mục 4.1 (liên kết dataset run chưa gọi được
   SDK; tags/tên trace qua metadata; `flush()` kết thúc span của các lượt
   chạy song song dùng chung client; thiếu `start_time` tùy chỉnh): chấp
   nhận để Task 12+ chạy tiếp, hay yêu cầu xử lý ngay trong Task 11 bằng
   cách sửa thêm code ngoài `SdkLangfuse`.
6. **Nghị định 96/2024/NĐ-CP**: nếu duyệt dùng mẫu thuê nhà ở, cần mở toàn
   văn Nghị định 54/2026/NĐ-CP để đối chiếu các mẫu còn hiệu lực trước khi
   chép ở Task 12 (phiếu này chỉ khẳng định phần đã tra được).

Sau khi người dùng duyệt các mục trên: tích Step 1–4 của Task 11 trong plan,
commit phiếu này với message theo plan (`docs(evals): frame sources and
langfuse review sheet`), rồi mới mở Task 12.

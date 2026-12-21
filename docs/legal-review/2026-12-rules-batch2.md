# Phiếu duyệt pháp lý — Quy tắc đợt 2 và Checklist (Task 10)

- **Ngày lập phiếu:** 2026-12-20
- **Trạng thái:** **Đã duyệt** (2026-12-21 — mở khóa Task 11)
- **Người duyệt (`reviewed_by`):** `tuan`
- **Ngày duyệt (`reviewed_at`):** `2026-12-21`
- **Nguồn đối chiếu:** nguyên văn đã qua cổng duyệt trong `laws/parsed/` và metadata hiệu lực trong `laws/sources.yaml`, `laws/effective/`. Các URL trỏ tới `vbpl.vn` là URL nguồn đã lưu trong `laws/sources.yaml` (cần người dùng xác nhận lại nếu có văn bản hợp nhất / luật sửa đổi mới hơn).

> **Lưu ý tuân thủ `CLAUDE.md` §7 & §12:** Chỉ sang Task 11 (tạo YAML quy tắc đợt 2 + checklist) sau khi người dùng điền `reviewed_by`, `reviewed_at` và chốt các câu hỏi mở đánh dấu `[CHỜ QUYẾT]` bên dưới. Các con số không nêu rõ trong nguyên văn luật được giữ trống / đánh dấu `chưa xác nhận`.

---

## 1. Ngày hiệu lực và mốc cắt của 3 bộ luật nền

| Văn bản | Tên gọi | `effective_from` (`laws/sources.yaml`) | Mốc cắt `effective_to` trong `laws/effective/` | URL nguồn (`laws/sources.yaml`) | Ngày tra / đối chiếu |
|---|---|---|---|---|---|
| `45/2019/QH14` | Bộ luật Lao động 2019 | `2021-01-01` | `2027-02-28` (override `"*"`: *"Luật sửa đổi Bộ luật Lao động có hiệu lực từ 01/3/2027, chưa nạp (README §4)"*, số hiệu **chưa xác nhận**) | https://vbpl.vn/van-ban/chi-tiet/bo-luat-lao-dong-so-45-2019-qh14--139264 | 2026-12-20 |
| `91/2015/QH13` | Bộ luật Dân sự 2015 | `2017-01-01` | `null` (chưa có file override trong `laws/effective/`) | https://vbpl.vn/van-ban/chi-tiet/bo-luat-dan-su-so-91-2015-qh13--95942 | 2026-12-20 |
| `36/2005/QH11` | Luật Thương mại 2005 | `2006-01-01` | `2027-06-30` (override `"*"`: *"Luật sửa đổi Luật Thương mại có hiệu lực chung từ 01/7/2027, chưa nạp (README §4)"*, số hiệu **chưa xác nhận**); `2027-12-31` riêng cho `articles: "292-319"` (bãi bỏ Chương VII từ 01/01/2028) | https://vbpl.vn/van-ban/chi-tiet/luat-thuong-mai-so-36-2005-qh11--26117 | 2026-12-20 |

### Điểm `[CHỜ QUYẾT]` về hiệu lực quy tắc
- Các quy tắc `BLLD-*` (`BLLD-26-PROBATION-WAGE-PCT`, `BLLD-26-PROBATION-WAGE-AMOUNT`, `BLLD-25-PROBATION-DURATION`, `BLLD-17-DOCS-DEPOSIT`): `validate.py --strict` yêu cầu `effective_to` nằm trong khoảng hiệu lực của điều luật trong kho → đề xuất đặt `effective_from: 2021-01-01`, `effective_to: 2027-02-28` (khớp `laws/effective/45-2019-qh14.yaml`).
- `TM-318-SHORT-CLAIM-PERIOD` (Điều 318 Luật Thương mại): tương tự `TM-301-PENALTY-CAP` đã rút về mốc cắt cả văn bản `2027-06-30`, đề xuất đặt `effective_from: 2006-01-01`, `effective_to: 2027-06-30` (thay vì `2027-12-31` trong spec) cho đến khi xác nhận và nạp luật sửa đổi.
- `BLDS-468-INTEREST-CAP`: `effective_from: 2017-01-01`, `effective_to: null`.
- Số hiệu luật sửa đổi BLLĐ và luật sửa đổi Luật Thương mại: **chưa xác nhận** (giữ nguyên ghi chú README §4).

---

## 2. Bộ luật Lao động 2019 (`45/2019/QH14`)

- **URL:** https://vbpl.vn/van-ban/chi-tiet/bo-luat-lao-dong-so-45-2019-qh14--139264
- **Ngày đối chiếu từ `laws/parsed/45-2019-qh14.yaml`:** 2026-12-20

### 2.1. Điều 17 — Hành vi người sử dụng lao động không được làm khi giao kết, thực hiện hợp đồng lao động

**Nguyên văn (`laws/parsed/45-2019-qh14.yaml`):**
> 1. Giữ bản chính giấy tờ tùy thân, văn bằng, chứng chỉ của người lao động.
> 2. Yêu cầu người lao động phải thực hiện biện pháp bảo đảm bằng tiền hoặc tài sản khác cho việc thực hiện hợp đồng lao động.
> 3. Buộc người lao động thực hiện hợp đồng lao động để trả nợ cho người sử dụng lao động.

**Đề xuất cho `BLLD-17-DOCS-DEPOSIT` (`confidence: medium`, `contract_types: [lao_dong]`, `topics: [any]`):**
Danh sách `phrases` đề xuất (khớp không phân biệt hoa thường, bỏ qua khi có từ phủ định `không`, `không được`, `cấm`, `nghiêm cấm` đứng trước):
- `"giữ bản chính giấy tờ tùy thân"`
- `"giữ bản chính văn bằng"`
- `"giữ bản chính chứng chỉ"`
- `"giữ bản gốc giấy tờ tùy thân"` *(biến thể ngôn ngữ thường gặp trong HĐLĐ — `[CHỜ QUYẾT]`)*
- `"giữ bằng tốt nghiệp"` *(biến thể — `[CHỜ QUYẾT]`)*
- `"đặt cọc để bảo đảm"` *(biến thể của khoản 2 — `[CHỜ QUYẾT]`)*
- `"bảo đảm bằng tiền"`
- `"ký quỹ bảo đảm thực hiện hợp đồng"` *(biến thể của khoản 2 — `[CHỜ QUYẾT]`)*
- `"nộp tiền bảo đảm"` *(biến thể của khoản 2 — `[CHỜ QUYẾT]`)*
- `"thực hiện hợp đồng lao động để trả nợ"` *(khoản 3 — `[CHỜ QUYẾT]`)*

### 2.2. Điều 25 — Thời gian thử việc

**Nguyên văn (`laws/parsed/45-2019-qh14.yaml`):**
> Thời gian thử việc do hai bên thỏa thuận căn cứ vào tính chất và mức độ phức tạp của công việc nhưng chỉ được thử việc một lần đối với một công việc và bảo đảm điều kiện sau đây:
> 1. Không quá 180 ngày đối với công việc của người quản lý doanh nghiệp theo quy định của Luật Doanh nghiệp, Luật Quản lý, sử dụng vốn nhà nước đầu tư vào sản xuất, kinh doanh tại doanh nghiệp;
> 2. Không quá 60 ngày đối với công việc có chức danh nghề nghiệp cần trình độ chuyên môn, kỹ thuật từ cao đẳng trở lên;
> 3. Không quá 30 ngày đối với công việc có chức danh nghề nghiệp cần trình độ chuyên môn, kỹ thuật trung cấp, công nhân kỹ thuật, nhân viên nghiệp vụ;
> 4. Không quá 06 ngày làm việc đối với công việc khác.

**Số liệu trích từ nguyên văn:**
- Quản lý doanh nghiệp: tối đa **180 ngày**
- Trình độ từ cao đẳng trở lên: tối đa **60 ngày**
- Trung cấp, công nhân kỹ thuật, nhân viên nghiệp vụ: tối đa **30 ngày**
- Công việc khác: tối đa **6 ngày làm việc**

**Điểm `[CHỜ QUYẾT]` cho `BLLD-25-PROBATION-DURATION`:**
- Theo spec §10, quy tắc dùng **mức tối đa cao nhất của mọi loại công việc** để chắc chắn không báo nhầm khi hợp đồng không nêu rõ loại chức danh → **`max_days: 180`**.
- Có quy đổi tháng/tuần sang ngày không (ví dụ `days_per_month: 30`, `days_per_week: 7`)? Điều 25 chỉ ghi bằng "ngày" (và "ngày làm việc" ở khoản 4), **không ghi quy đổi tháng→ngày** → `[CHỜ QUYẾT]` (đề xuất ghi `chưa xác nhận` nếu không muốn quy ước `30 ngày/tháng`, hoặc duyệt rõ `days_per_month: 30`, `months_per_year: 12`, `days_per_week: 7` kèm `confidence: medium` cho nhánh quy đổi).

### 2.3. Điều 26 — Tiền lương thử việc

**Nguyên văn (`laws/parsed/45-2019-qh14.yaml`):**
> Tiền lương của người lao động trong thời gian thử việc do hai bên thỏa thuận nhưng ít nhất phải bằng 85% mức lương của công việc đó.

**Số liệu trích từ nguyên văn:**
- Tỷ lệ tối thiểu: **85%** (`params: {min_pct: 85}` cho `BLLD-26-PROBATION-WAGE-PCT`; `params: {min_pct: 85, pct_base: 100}`, `scope: contract`, `anchor: probation_wage`, `confidence: medium` cho `BLLD-26-PROBATION-WAGE-AMOUNT`).

---

## 3. Bộ luật Dân sự 2015 (`91/2015/QH13`)

- **URL:** https://vbpl.vn/van-ban/chi-tiet/bo-luat-dan-su-so-91-2015-qh13--95942
- **Ngày đối chiếu từ `laws/parsed/91-2015-qh13.yaml`:** 2026-12-20

### 3.1. Điều 468 — Lãi suất

**Nguyên văn (`laws/parsed/91-2015-qh13.yaml`):**
> 1. Lãi suất vay do các bên thỏa thuận.
> Trường hợp các bên có thỏa thuận về lãi suất thì lãi suất theo thỏa thuận không được vượt quá 20%/năm của khoản tiền vay, trừ trường hợp luật khác có liên quan quy định khác. Căn cứ tình hình thực tế và theo đề xuất của Chính phủ, Ủy ban thường vụ Quốc hội quyết định điều chỉnh mức lãi suất nói trên và báo cáo Quốc hội tại kỳ họp gần nhất.
> Trường hợp lãi suất theo thỏa thuận vượt quá lãi suất giới hạn được quy định tại khoản này thì mức lãi suất vượt quá không có hiệu lực.
> 2. Trường hợp các bên có thoả thuận về việc trả lãi, nhưng không xác định rõ lãi suất và có tranh chấp về lãi suất thì lãi suất được xác định bằng 50% mức lãi suất giới hạn quy định tại khoản 1 Điều này tại thời điểm trả nợ.

**Số liệu & ghi chú:**
- Trần lãi suất thỏa thuận: **20%/năm** (`params: {cap: 20}`).
- Ngoại lệ: *"trừ trường hợp luật khác có liên quan quy định khác"* (ví dụ các tổ chức tín dụng theo Luật Các tổ chức tín dụng — cần lưu ý phạm vi `contract_types: [vay]`, người dùng duyệt phần miễn trừ/lưu ý trong `explanation`).
- **Quy đổi lãi suất tháng → năm:** Điều 468 **không nêu công thức quy đổi** lãi suất tháng sang năm (đơn hay kép) → **chưa xác nhận**. `[CHỜ QUYẾT]`:
  - Option A (an toàn nhất): chỉ kiểm khi `rate.per == 'year'`; không thêm nhánh quy đổi tháng.
  - Option B (phổ biến trên thực tế): duyệt `params: {cap: 20, months_per_year: 12}` để bắt cả `%/tháng` (ví dụ `2%/tháng` → `24%/năm > 20%`).
- **Khoản 2 (lãi suất mặc định khi tranh chấp):** `50%` mức trần khoản 1 (tức 10%/năm tại thời điểm hiện tại nếu áp dụng trần 20%/năm). Không nằm trong phạm vi `BLDS-468-INTEREST-CAP`, ghi nhận để tham khảo.

---

## 4. Luật Thương mại 2005 (`36/2005/QH11`)

- **URL:** https://vbpl.vn/van-ban/chi-tiet/luat-thuong-mai-so-36-2005-qh11--26117
- **Ngày đối chiếu từ `laws/parsed/36-2005-qh11.yaml`:** 2026-12-20

### 4.1. Điều 318 — Thời hạn khiếu nại

**Nguyên văn (`laws/parsed/36-2005-qh11.yaml`):**
> Trừ trường hợp quy định tại điểm đ khoản 1 Điều 237 của Luật này, thời hạn khiếu nại do các bên thỏa thuận, nếu các bên không có thoả thuận thì thời hạn khiếu nại được quy định như sau:
> 1. Ba tháng, kể từ ngày giao hàng đối với khiếu nại về số lượng hàng hoá;
> 2. Sáu tháng, kể từ ngày giao hàng đối với khiếu nại về chất lượng hàng hóa; trong trường hợp hàng hoá có bảo hành thì thời hạn khiếu nại là ba tháng, kể từ ngày hết thời hạn bảo hành;
> 3. Chín tháng, kể từ ngày bên vi phạm phải hoàn thành nghĩa vụ theo hợp đồng hoặc trong trường hợp có bảo hành thì kể từ ngày hết thời hạn bảo hành đối với khiếu nại về các vi phạm khác.

**Kiểm tra tính chất quy định mặc định (`basis_kind: default`):**
- **ĐÚNG là quy định mặc định**: nguyên văn ghi rõ *"thời hạn khiếu nại do các bên thỏa thuận, nếu các bên không có thoả thuận thì thời hạn khiếu nại được quy định như sau"*.
- Do đó, thỏa thuận thời hạn khiếu nại ngắn hơn các mốc mặc định **vẫn hợp pháp** nhưng gây bất lợi cho bên có quyền khiếu nại (thường là `ben_mua`) → đúng nguyên tắc `CLAUDE.md` & spec §4.2 (`category: unfavorable`, `group: B5`, `basis_kind: default`).
- Ngoại lệ cần ghi chú trong `explanation`: điểm đ khoản 1 Điều 237 Luật Thương mại 2005 (khiếu nại dịch vụ logistics — chưa tách quy tắc riêng).

**Điểm `[CHỜ QUYẾT]` cho `TM-318-SHORT-CLAIM-PERIOD`:**
- Có 3 mốc mặc định khác nhau: **3 tháng** (số lượng), **6 tháng** (chất lượng, hoặc 3 tháng sau hết bảo hành), **9 tháng** (vi phạm khác).
- Nên đặt ngưỡng an toàn ở **3 tháng** (chỉ bắt khi ngắn hơn mốc mặc định thấp nhất, tránh báo nhầm) hay tách quy tắc theo loại khiếu nại? `[CHỜ QUYẾT]`
- Quy đổi ngày sang tháng (`days_per_month: 30` — **chưa xác nhận** trong Điều 318) có dùng không? `[CHỜ QUYẾT]`
- Ngày hết hiệu lực `effective_to`: đề xuất **`2027-06-30`** (khớp `TM-301-PENALTY-CAP` và `laws/effective/36-2005-qh11.yaml`) thay vì `2027-12-31`.

---

## 5. Danh sách cụm từ mơ hồ đề xuất cho `GEN-VAGUE-TERMS`

Hiện có trong `rules/unfavorable/GEN-VAGUE-TERMS.yaml` (bản nháp):
1. `"trong thời gian hợp lý"` — không có mốc ngày/giờ cụ thể, dễ tranh chấp về vi phạm tiến độ.
2. `"theo quyết định của Bên A"` — trao quyền quyết định đơn phương không có tiêu chí khách quan.
3. `"các chi phí phát sinh khác"` — phạm vi chi phí mở, không có trần hoặc điều kiện chấp thuận trước.

Đề xuất bổ sung để người dùng duyệt (mỗi cụm kèm lý do):
4. `"theo quyết định của Bên B"` — đối xứng với mục 2, tránh thiên lệch khi Bên B có quyền đơn phương.
5. `"sớm nhất có thể"` — không xác định được hạn chót để tính chậm thực hiện / phạt vi phạm.
6. `"kịp thời"` — không đo lường được mức độ tuân thủ nghĩa vụ thông báo hoặc khắc phục.
7. `"tùy từng thời điểm"` — cho phép thay đổi điều kiện/đơn giá/chính sách không có cơ chế báo trước.
8. `"các khoản phí hợp lý khác"` — không có chứng từ chuẩn hoặc mức trần chi phí.
9. `"theo quy định của Bên A"` / `"theo quy định của Bên B"` — viện dẫn quy chế nội bộ có thể thay đổi một phía sau khi ký.
10. `"số lượng tương đương"` / `"chất lượng tương đương"` — thiếu tiêu chuẩn kỹ thuật hoặc căn cứ nghiệm thu.

`[CHỜ QUYẾT]`: duyệt giữ/bỏ từng cụm từ (tránh cụm từ quá chung gây báo nhầm trên điều khoản chuẩn, ví dụ `"kịp thời"` khi đi kèm cụm `"thông báo kịp thời bằng văn bản trong vòng 03 ngày"`).

---

## 6. Nội dung nháp 3 Checklist (`mua_ban_hang_hoa`, `dich_vu`, `lao_dong`)

Mỗi mục theo schema spec §11.1 (`topic`, `roles`, `title`, `severity`, `why`, `suggestion`, `legal_basis`, `effective_from`, `effective_to`). Toàn bộ mã `topic` đã đối chiếu khớp `rules/codes.yaml`; mã `role` khớp `RoleCode`.

### 6.1. `checklists/mua_ban_hang_hoa.yaml`

| `topic` | `roles` | `title` | `severity` | `why` | `legal_basis` | `effective_from` |
|---|---|---|---|---|---|---|
| `thanh_toan` | `[ben_ban, ben_mua]` | Thời hạn và phương thức thanh toán | `medium` | Thiếu mốc thanh toán và chứng từ yêu cầu dễ dẫn tới chậm trả hoặc tranh chấp thời điểm phát sinh nghĩa vụ trả tiền. | `[]` | `2006-01-01` |
| `giao_hang` | `[ben_ban, ben_mua]` | Địa điểm, thời hạn giao hàng và chuyển rủi ro | `medium` | Không quy định rõ thời điểm/địa điểm giao nhận và chuyển rủi ro sẽ gây tranh chấp khi hàng mất mát, hư hỏng trên đường vận chuyển. | `[]` | `2006-01-01` |
| `nghiem_thu` | `[ben_ban, ben_mua]` | Thủ tục kiểm tra, nghiệm thu hàng hóa | `medium` | Thiếu tiêu chí và thời hạn kiểm tra khiến một bên khó xác nhận hoàn thành giao hàng hoặc khiếu nại hàng lỗi. | `[]` | `2006-01-01` |
| `bao_hanh` | `[ben_mua]` | Bảo hành và khắc phục khuyết tật hàng hóa | `low` | Thiếu nghĩa vụ và thời hạn bảo hành khiến bên mua chịu rủi ro khi phát sinh lỗi chất lượng sau khi nhận hàng. | `[]` | `2006-01-01` |
| `khieu_nai` | `[ben_mua, ben_ban]` | Thời hạn và thủ tục khiếu nại | `low` | Không quy định rõ cách gửi thông báo khiếu nại dễ gây tranh chấp về quyền khiếu nại khi hàng thiếu/lỗi (khi không thỏa thuận, áp dụng mặc định Đ.318 LTM). | `[{law: "36/2005/QH11", article: "318"}]` | `2006-01-01` (`effective_to: 2027-06-30` `[CHỜ QUYẾT]`) |
| `bat_kha_khang` | `[ben_ban, ben_mua]` | Sự kiện bất khả kháng và miễn trách nhiệm | `medium` | Thiếu định nghĩa, nghĩa vụ thông báo và phương án xử lý khi có bất khả kháng dễ dẫn đến phạt vi phạm ngoài ý muốn. | `[]` | `2006-01-01` |
| `giai_quyet_tranh_chap` | `[ben_ban, ben_mua]` | Cơ chế giải quyết tranh chấp | `medium` | Thiếu cơ chế thương lượng, trọng tài hoặc tòa án có thẩm quyền làm kéo dài thời gian và tăng chi phí xử lý tranh chấp. | `[]` | `2006-01-01` |
| `luat_ap_dung` | `[ben_ban, ben_mua]` | Luật áp dụng | `low` | Nên nêu rõ pháp luật điều chỉnh để tránh tranh cãi khi có yếu tố liên tỉnh, quốc tế hoặc chuyển tiếp luật mới. | `[]` | `2006-01-01` |

### 6.2. `checklists/dich_vu.yaml`

| `topic` | `roles` | `title` | `severity` | `why` | `legal_basis` | `effective_from` |
|---|---|---|---|---|---|---|
| `thanh_toan` | `[ben_cung_cap_dich_vu, ben_su_dung_dich_vu]` | Phí dịch vụ, lịch thanh toán và hóa đơn | `medium` | Thiếu mốc thanh toán, điều kiện tạm ứng/quyết toán và chứng từ thuế dễ phát sinh tranh chấp công nợ. | `[]` | `2006-01-01` |
| `nghiem_thu` | `[ben_cung_cap_dich_vu, ben_su_dung_dich_vu]` | Tiêu chí và thủ tục nghiệm thu dịch vụ | `medium` | Dịch vụ là sản phẩm vô hình; không có tiêu chí nghiệm thu và thời hạn phản hồi khiến khó xác nhận hoàn thành hoặc yêu cầu chỉnh sửa. | `[]` | `2006-01-01` |
| `bao_mat` | `[ben_cung_cap_dich_vu, ben_su_dung_dich_vu]` | Bảo mật thông tin và dữ liệu | `medium` | Quá trình cung cấp dịch vụ thường trao đổi dữ liệu nội bộ, khách hàng; thiếu điều khoản bảo mật dễ dẫn đến rò rỉ không có căn cứ bồi thường. | `[]` | `2006-01-01` |
| `don_phuong_cham_dut` | `[ben_cung_cap_dich_vu, ben_su_dung_dich_vu]` | Điều kiện chấm dứt hợp đồng trước hạn | `medium` | Thiếu thời hạn báo trước và cách quyết toán phần dịch vụ đã thực hiện dễ gây thiệt hại đột ngột khi một bên ngừng hợp tác. | `[]` | `2006-01-01` |
| `bat_kha_khang` | `[ben_cung_cap_dich_vu, ben_su_dung_dich_vu]` | Sự kiện bất khả kháng | `medium` | Thiếu quy định tạm hoãn và phân bổ rủi ro khi xảy ra sự kiện bất khả kháng ảnh hưởng đến tiến độ dịch vụ. | `[]` | `2006-01-01` |
| `giai_quyet_tranh_chap` | `[ben_cung_cap_dich_vu, ben_su_dung_dich_vu]` | Cơ chế giải quyết tranh chấp | `medium` | Thiếu quy định cơ quan giải quyết tranh chấp làm tăng thời gian và chi phí khi phát sinh bất đồng. | `[]` | `2006-01-01` |
| `luat_ap_dung` | `[ben_cung_cap_dich_vu, ben_su_dung_dich_vu]` | Luật áp dụng | `low` | Nên nêu rõ pháp luật điều chỉnh để thống nhất cách giải thích điều khoản và thời hiệu khởi kiện. | `[]` | `2006-01-01` |

### 6.3. `checklists/lao_dong.yaml`

| `topic` | `roles` | `title` | `severity` | `why` | `legal_basis` | `effective_from` |
|---|---|---|---|---|---|---|
| `tien_luong` | `[nguoi_lao_dong, nguoi_su_dung_lao_dong]` | Mức lương, phụ cấp và kỳ hạn trả lương | `medium` | Thiếu mức lương cụ thể, hình thức và ngày trả lương dễ phát sinh tranh chấp về thu nhập và chậm lương. | `[]` | `2021-01-01` |
| `thoi_han` | `[nguoi_lao_dong, nguoi_su_dung_lao_dong]` | Loại hợp đồng và thời hạn làm việc | `medium` | Không ghi rõ loại hợp đồng và ngày bắt đầu/kết thúc gây nhầm lẫn về quyền lợi và thủ tục gia hạn/chấm dứt. | `[]` | `2021-01-01` |
| `don_phuong_cham_dut` | `[nguoi_lao_dong, nguoi_su_dung_lao_dong]` | Quy trình và thời hạn báo trước khi chấm dứt | `medium` | Thiếu điều khoản nhắc rõ điều kiện và thời hạn báo trước khiến các bên dễ vi phạm thủ tục khi nghỉ việc hoặc sa thải/chấm dứt. | `[]` | `2021-01-01` |
| `bao_mat` | `[nguoi_su_dung_lao_dong]` | Bảo mật thông tin kinh doanh, công nghệ | `low` | Người lao động tiếp cận thông tin nội bộ; thiếu điều khoản bảo mật làm giảm khả năng bảo vệ bí mật kinh doanh của doanh nghiệp. | `[]` | `2021-01-01` |
| `giai_quyet_tranh_chap` | `[nguoi_lao_dong, nguoi_su_dung_lao_dong]` | Cơ chế giải quyết tranh chấp lao động | `low` | Nêu rõ kênh trao đổi, hòa giải nội bộ giúp giảm nguy cơ tranh chấp kéo dài. | `[]` | `2021-01-01` |

*(Ghi chú: với `lao_dong`, các nội dung bắt buộc như bảo hiểm xã hội, thời giờ làm việc/nghỉ ngơi hiện chưa có mã `topic` riêng trong `rules/codes.yaml` — `[CHỜ QUYẾT]` xem có muốn bổ sung `topic` mới ở bước sau không.)*

---

## 7. Quyết định đã chốt (2026-12-21, `reviewed_by: tuan`)

1. **Hiệu lực & mốc cắt 3 bộ luật:** `BLLD-*`: `2021-01-01..2027-02-28`; `BLDS-468`: `2017-01-01..null`; `TM-318` (cùng `TM-301` và checklist `khieu_nai`): `2006-01-01..2027-06-30` (khớp `corpus.build_versions()`).
2. **`BLLD-17-DOCS-DEPOSIT`:** giữ toàn bộ 10 cụm ở mục 2.1; nới `_NEGATION_WINDOW` từ 20 lên 45 ký tự (kèm chặn ranh giới câu) trong `src/rules_engine/extractors.py`.
3. **`BLLD-25-PROBATION-DURATION`:** dùng `max_days: 180`, duyệt quy đổi `days_per_month: 30`, `days_per_week: 7`, `days_per_year: 365` trong `params`.
4. **`BLDS-468-INTEREST-CAP`:** chọn Option B (`cap: 20, months_per_year: 12`), giữ `default_per: null`, ghi chú ngoại lệ tổ chức tín dụng trong `explanation`.
5. **`TM-318-SHORT-CLAIM-PERIOD`:** dùng 1 quy tắc với ngưỡng an toàn `min_months: 3`, duyệt `days_per_month: 30`, `disadvantaged_role: ben_mua`, `effective_to: 2027-06-30`, ghi chú ngoại lệ Đ.237 (logistics).
6. **`GEN-VAGUE-TERMS`:** chốt 9 cụm (3 cụm cũ + `"theo quyết định của Bên B"`, `"sớm nhất có thể"`, `"tùy từng thời điểm"`, `"các khoản phí hợp lý khác"`, `"số lượng tương đương"`, `"chất lượng tương đương"`); bỏ `"kịp thời"` và `"theo quy định của Bên A/B"`.
7. **3 checklist (`mua_ban_hang_hoa`, `dich_vu`, `lao_dong`):** duyệt bộ 8 / 7 / 5 mục (bổ sung `suggestion` bắt buộc theo schema), giữ `legal_basis` Đ.318 cho `khieu_nai` với `effective_to: 2027-06-30`.

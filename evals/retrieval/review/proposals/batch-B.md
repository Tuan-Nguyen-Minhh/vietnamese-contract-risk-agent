# Batch B — Đề xuất duyệt câu hỏi recall (lượt đầu, chưa chốt)

Phạm vi: 27 câu trong 3 phiếu `36-2005-qh11.md` (Luật Thương mại, 17 câu
q051–q067), `29-2023-qh15.md` (Luật Kinh doanh bất động sản 2023, 5 câu
q036–q040), `356-2025-nd-cp.md` (5 câu q046–q050).

Chỉ là ĐỀ XUẤT của reviewer lượt đầu; người dùng soát lại trước khi chốt.

## Thống kê

- **OK: 23** · **LOẠI: 0** · **SỬA: 4** (tổng 27)
- Theo văn bản: 36/2005/QH11 — OK 14, SỬA 3; 29/2023/QH15 — OK 4, SỬA 1;
  356/2025/NĐ-CP — OK 5.

Ghi chú chung áp cho cả batch:

- Mọi câu trong batch này có `must_not: []` trong `queries.yaml`, nên không có
  `must_not` nào cần kiểm tra hợp lý hay sửa; reviewer không đề xuất thêm
  `must_not` mới (lý do riêng cho q066 ghi ở mục câu đó).
- Không phiếu nào cảnh báo điều kỳ vọng hết hiệu lực tại `on_date`
  (2026-09-15). Đã kiểm thêm kho: 29/2023/QH15 hiệu lực từ 01/01/2025 và
  356/2025/NĐ-CP từ 01/01/2026, đều trước `on_date`; Luật Thương mại có
  override `effective_to` 2027-06-30 cho toàn văn bản và 2027-12-31 cho
  Chương VII (Điều 292–319) tại `laws/effective/36-2005-qh11.yaml`, nên mọi
  điều kỳ vọng trong batch, kể cả Điều 314 ở q066, còn hiệu lực tại
  2026-09-15.
- Các câu `group=null` còn lại (thanh toán đại lý, quyền cầm giữ, đấu giá,
  giám định, cập nhật hồ sơ dữ liệu cá nhân...) không thuộc nhóm rủi ro hợp
  đồng L1–L5/B1–B5 theo nguyên văn phiếu, giữ nguyên `null`. Hai trường hợp
  đang gắn sai `group=L1` (q039, q061) đề xuất SỬA bên dưới.

**36/2005/QH11 — Luật Thương mại**

## q051 — ĐỀ XUẤT: SỬA

Sửa câu hỏi: bỏ cách gắn "prohibited export list" với "obtain a licence".
Điều 28 khoản 3 phân biệt hai danh mục riêng — "danh mục hàng hóa cấm xuất
khẩu, cấm nhập khẩu" và "danh mục hàng hóa xuất khẩu, nhập khẩu theo giấy
phép ... và thủ tục cấp giấy phép" — đều do Chính phủ quy định "căn cứ vào
điều kiện kinh tế - xã hội ... và điều ước quốc tế". Câu hiện tại hỏi hàng
cấm có cần giấy phép không, một mệnh đề không có trong điều. Đề xuất viết lại
hỏi về hàng thuộc danh mục theo giấy phép (hoặc hỏi căn cứ Chính phủ quy định
cả hai danh mục); `expected` giữ Điều 28, `group` giữ null.

## q052 — ĐỀ XUẤT: OK

Khớp Điều 176 gần nguyên văn: thanh toán "theo từng đợt sau khi bên đại lý
hoàn thành việc mua, bán một khối lượng hàng hoá ... nhất định". Style clause
đúng kiểu.

## q053 — ĐỀ XUẤT: OK

Khớp Điều 80: cung ứng dịch vụ "với nỗ lực và khả năng cao nhất" để đạt "kết
quả mong muốn", mở đầu bằng "Trừ trường hợp có thoả thuận khác" — câu lặp cả
hai vế. Câu bỏ điều kiện đầu điều ("nếu tính chất của loại dịch vụ ... yêu
cầu") nhưng mệnh đề còn lại trùng nguyên văn và chỉ dẫn tới Điều 80.

## q054 — ĐỀ XUẤT: OK

Khớp Điều 36 khoản 1: hàng giao cho người vận chuyển mà "không được xác định
rõ bằng ký mã hiệu" thì bên bán phải thông báo cho bên mua việc đã giao hàng
và "xác định rõ tên và cách thức nhận biết hàng hoá". Công ty XYZ đóng vai
bên mua trong câu giả lập.

## q055 — ĐỀ XUẤT: OK

Khớp Điều 227 khoản 1 (tiêu chuẩn đánh giá "do bên mời thầu quy định") và
khoản 2 (đánh giá "bằng phương pháp cho điểm theo thang điểm ... đã được ấn
định trước khi mở thầu"). Bản tiếng Anh song hành gần nguyên văn.

## q056 — ĐỀ XUẤT: OK

Khớp Điều 99: cơ quan có thẩm quyền "phải giữ bí mật chương trình, nội dung
khuyến mại do thương nhân cung cấp cho đến khi chương trình được ... chấp
thuận". Vế thương nhân nộp chương trình là suy ra hợp lý từ cụm "do thương
nhân cung cấp" trong nguyên văn.

## q057 — ĐỀ XUẤT: OK

Khớp Điều 149 gần nguyên văn: "bên đại diện có quyền cầm giữ tài sản, tài
liệu được giao để bảo đảm việc thanh toán các khoản thù lao và chi phí đã đến
hạn", trừ trường hợp có thỏa thuận khác — câu lặp đúng cấu trúc quyền.

## q058 — ĐỀ XUẤT: OK

Khớp Điều 189 khoản 1–5 đủ cả năm quyền của người tổ chức đấu giá, gồm xác
định giá khởi điểm khi được người bán ủy quyền (khoản 2), yêu cầu người mua
thanh toán (khoản 4) và nhận thù lao do người bán trả (khoản 5).

## q059 — ĐỀ XUẤT: OK

Khớp Điều 220 gần nguyên văn: bên mời thầu "có trách nhiệm chỉ dẫn cho bên
dự thầu về các điều kiện dự thầu, các thủ tục được áp dụng trong quá trình
đấu thầu và giải đáp các câu hỏi của bên dự thầu".

## q060 — ĐỀ XUẤT: OK

Khớp Điều 277 khoản 2: khi bên cho thuê thực hiện khắc phục/thay thế mà "gây
bất lợi hoặc làm phát sinh chi phí bất hợp lý cho bên thuê thì bên thuê có
quyền yêu cầu bên cho thuê khắc phục bất lợi hoặc trả chi phí phát sinh đó".
Câu gộp tình huống khoản 1 (hàng cho thuê không phù hợp hợp đồng) vào tiền đề
nhưng vẫn trong cùng một điều và là đáp án duy nhất.

## q061 — ĐỀ XUẤT: SỬA

Sửa `group`: bỏ `L1`, đặt lại null. Nội dung câu khớp Điều 117 (định nghĩa
trưng bày, giới thiệu hàng hoá/dịch vụ "dùng hàng hoá, dịch vụ và tài liệu về
hàng hoá, dịch vụ để giới thiệu với khách hàng"), nhưng Điều 117 không có
ngưỡng luật định nào để thuộc nhóm L1 "vượt ngưỡng luật định". `expected`
giữ Điều 117.

## q062 — ĐỀ XUẤT: OK

Khớp Điều 264 khoản 1 (yêu cầu thương nhân giám định "thực hiện việc giám
định theo nội dung đã thỏa thuận") và khoản 2 (yêu cầu giám định lại nếu
thương nhân "thực hiện giám định thiếu khách quan, trung thực hoặc sai về kỹ
thuật"). Hai bên trong câu đóng vai thương nhân giám định / khách hàng.

## q063 — ĐỀ XUẤT: OK

Khớp Điều 68 nguyên văn một câu: "Danh mục hàng hóa giao dịch tại Sở giao
dịch hàng hóa do Bộ trưởng Bộ Thương mại quy định". Style legal đúng.

## q064 — ĐỀ XUẤT: SỬA

Sửa câu hỏi: bỏ vế "cần thực hiện thủ tục gì và cơ quan nào có thẩm quyền
quyết định". Nửa đầu khớp Điều 26 khoản 1 điểm a (hàng hoá là "nguồn gốc hoặc
phương tiện lây truyền các loại dịch bệnh" bị áp dụng biện pháp "tạm ngừng
lưu thông"), nhưng khoản 2 của điều chỉ nói điều kiện, trình tự, thủ tục và
thẩm quyền "được thực hiện theo quy định của pháp luật" — điều không nêu thủ
tục hay cơ quan cụ thể nào. Đề xuất viết lại hỏi trường hợp áp dụng biện pháp
khẩn cấp; `expected` giữ Điều 26.

## q065 — ĐỀ XUẤT: OK

Khớp Điều 40 khoản 1: "Bên bán không chịu trách nhiệm về bất kỳ khiếm khuyết
nào của hàng hoá nếu vào thời điểm giao kết hợp đồng bên mua đã biết hoặc
phải biết về những khiếm khuyết đó". XYZ là bên mua, ABC là bên bán; chữ "bồi
thường" trong câu hẹp hơn "chịu trách nhiệm" của nguyên văn nhưng mệnh đề
quyết định trùng khớp.

## q066 — ĐỀ XUẤT: OK

Khớp Điều 314 khoản 1 (sau huỷ bỏ, các bên "không phải tiếp tục thực hiện các
nghĩa vụ đã thoả thuận"), khoản 2 (đòi lại lợi ích đã thực hiện nghĩa vụ) và
khoản 3 ("Bên bị vi phạm có quyền yêu cầu bồi thường thiệt hại"). Về hiệu lực:
Điều 314 thuộc Chương VII (Điều 292–319), override trong kho đặt
`effective_to` 2027-12-31 (Chương VII bị bãi bỏ từ 01/01/2028), nên
`on_date` 2026-09-15 nằm trong khoảng hiệu lực — không cần sửa `on_date`.
`must_not` trống hợp lý: cụm hoàn trả lợi ích + bồi thường sau huỷ bỏ chỉ có
ở khoản 2–3 Điều 314; Điều 313 được nhắc để loại trừ là trường hợp hủy bỏ
hợp đồng giao hàng từng phần, tình huống câu không nêu.

## q067 — ĐỀ XUẤT: OK

Khớp Điều 158 gần nguyên văn: "Tất cả hàng hoá lưu thông hợp pháp đều có thể
được uỷ thác mua bán". Câu tuy ngắn nhưng mệnh đề phân biệt được điều này.

**29/2023/QH15 — Luật Kinh doanh bất động sản 2023**

## q036 — ĐỀ XUẤT: OK

Khớp Điều 76 khoản 1: kinh phí xây dựng, duy trì hoạt động của "hệ thống thông
tin về nhà ở và thị trường bất động sản được sử dụng từ nguồn ngân sách nhà
nước theo quy định của pháp luật về ngân sách nhà nước ... và nguồn khác";
khoản 2 khuyến khích tổ chức, cá nhân đủ điều kiện tham gia đầu tư xây dựng
hệ thống. Cách nói "xin ngân sách" cho Công ty ABC là giản lược chấp nhận
được từ hai khoản này.

## q037 — ĐỀ XUẤT: OK

Khớp Điều 75 khoản 2 điểm a: cơ quan, tổ chức, cá nhân "được tiếp cận, khai
thác thông tin được công bố, công khai của hệ thống thông tin về nhà ở và thị
trường bất động sản" — đúng phạm vi "dữ liệu công khai" câu hỏi đặt ra.

## q038 — ĐỀ XUẤT: OK

Khớp Điều 78 khoản 1–4, bốn biện pháp liệt kê trong câu tương ứng 1–1:
điều chỉnh quy hoạch/kế hoạch sử dụng đất (khoản 1), điều chỉnh nguồn cung
(khoản 2), gia hạn nộp thuế (khoản 3), hỗ trợ cho vay lãi suất ưu đãi (khoản
4). Câu liệt kê sẵn các biện pháp khiến từ khóa gần nguyên văn, nhưng vẫn đo
được việc tìm đúng điều; khoản 5–6 không nêu cũng không làm lệch đáp án.

## q039 — ĐỀ XUẤT: SỬA

Sửa câu hỏi và bỏ `group=L1` (đặt lại null); `expected` giữ Điều 22. Điều 22
khoản 1 chỉ liệt kê đối tượng đưa vào kinh doanh — "Các loại nhà ở hình thành
trong tương lai, trừ các loại nhà ở thuộc tài sản công theo quy định của Luật
Nhà ở" — nguyên văn không có hành vi "chuyển quyền sử dụng một dự án nhà ở".
Đề xuất viết lại hỏi loại nhà ở hình thành trong tương lai nào được đưa vào
kinh doanh và ngoại lệ tài sản công nào bị loại trừ. Nhóm L1 cũng không đúng:
điều không đặt ngưỡng luật định nào.

## q040 — ĐỀ XUẤT: OK

Khớp Điều 34 khoản 2 (xây dựng "bảo đảm tiến độ, theo đúng thiết kế, quy hoạch
chi tiết được phê duyệt, giấy phép xây dựng ... và theo thỏa thuận trong hợp
đồng"), khoản 3 (chịu giám sát của bên chuyển nhượng) và khoản 4 (gây hư hỏng
hệ thống hạ tầng kỹ thuật thì "phải bồi thường thiệt hại do lỗi của mình gây
ra"). Ba mệnh đề của câu clause tương ứng ba khoản.

**356/2025/NĐ-CP**

## q046 — ĐỀ XUẤT: OK

Khớp Điều 20 (tiêu đề về cập nhật hồ sơ đánh giá tác động xử lý dữ liệu cá
nhân và chuyển dữ liệu xuyên biên giới), khoản 1 điểm a–b (mục đích mới; phát
sinh/thay đổi bên kiểm soát, bên xử lý, bên thứ ba) và khoản 2 (tổ chức lại,
giải thể; thay đổi ngành nghề liên quan). Style legal đúng.

## q047 — ĐỀ XUẤT: OK

Khớp Điều 5 khoản 2: nhận yêu cầu "rút lại sự đồng ý cho phép xử lý dữ liệu cá
nhân ... phải phản hồi trong thời hạn 02 ngày làm việc". Các khoản 3–5 cùng
điều cũng có hạn 02 ngày cho yêu cầu khác, nhưng chỉ khoản 2 gắn với hành vi
hủy đồng ý mà câu hỏi nêu.

## q048 — ĐỀ XUẤT: OK

Khớp Điều 14 theo đúng tiêu đề điều (nhiệm vụ của bộ phận và nhân sự bảo vệ
dữ liệu cá nhân): khoản 1 liệt kê nhiệm vụ của bộ phận (xây dựng chính sách,
lập hồ sơ đánh giá tác động, đào tạo, biện pháp kỹ thuật bảo mật...), khoản 2
nhiệm vụ tương ứng của nhân sự. Câu rộng nhưng ánh xạ đúng tiêu đề điều.

## q049 — ĐỀ XUẤT: OK

Khớp Điều 26 khoản 1: cấp lại khi bị mất — nộp "đơn đề nghị theo Mẫu số 05"
và cơ quan chuyên trách "trong thời hạn 05 ngày làm việc ... cấp lại Giấy
chứng nhận". Cả hồ sơ và thời hạn trả kết quả câu hỏi đặt ra đều nằm ở khoản
này.

## q050 — ĐỀ XUẤT: OK

Khớp Điều 40 khoản 1 (danh mục nguồn kinh phí bảo vệ dữ liệu cá nhân gồm ngân
sách nhà nước, ủng hộ, nguồn thu từ dịch vụ, viện trợ quốc tế...) và khoản 3
("Kinh phí bảo vệ dữ liệu cá nhân của tổ chức, doanh nghiệp do các tổ chức,
doanh nghiệp tự bố trí") trong cùng một điều. Cụm "private company" trong câu
suy ra từ khoản 3; đây vẫn là đáp án duy nhất.

## Cảnh báo phủ

Ngưỡng yêu cầu: mỗi văn bản ≥ 4 câu reviewed còn giữ lại; riêng Luật Thương
mại ≥ 15.

- Batch này không có câu LOẠI. Nếu áp dụng đúng đề xuất này (giữ cả 4 câu
  SỬA sau khi sửa): 36/2005/QH11 còn 17, 29/2023/QH15 còn 5, 356/2025/NĐ-CP
  còn 5 — **không văn bản nào rơi xuống dưới ngưỡng**.
- Lưu ý dư địa mỏng: 29/2023/QH15 và 356/2025/NĐ-CP mỗi văn bản chỉ có 5 câu,
  chỉ chịu thêm tối đa 1 câu LOẠI trước khi xuống dưới ngưỡng 4. Nếu người
  duyệt đổi câu SỬA q039 thành LOẠI thay vì sửa câu hỏi, 29/2023/QH15 còn
  đúng 4 — vẫn đạt ngưỡng nhưng hết dư địa.
- Riêng Luật Thương mại: hiện có 14 OK + 3 đề xuất SỬA (q051, q061, q064).
  Nếu cả ba câu SỬA bị loại thay vì sửa, văn bản còn 14 câu < ngưỡng 15 — giữ
  hướng SỬA sẽ giữ phủ 17 câu.

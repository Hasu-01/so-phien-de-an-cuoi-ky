# Sổ Phiên · Đo thanh khoản trong phiên cho nhà đầu tư cá nhân

## Mở web để chấm đồ án

1. Giải nén toàn bộ dự án. Mở PowerShell tại thư mục chứa README này, nơi có hai thư mục con `so-phien-web` và `realtime`.
2. Trên máy có Python 3.10 trở lên, chạy:

   ```powershell
   py -3 .\so-phien-web\mo_web.py
   ```

3. Mở http://127.0.0.1:8766 và giữ cửa sổ PowerShell mở trong khi xem. Web phân tích đọc dữ liệu đã lưu, kể cả ngoài giờ giao dịch. Bước này chỉ cần Python, không yêu cầu npm hay tài khoản SSI. Nhấn Ctrl+C khi muốn tắt web.

**Tình huống đối chiếu với báo cáo.** Chọn **Phân tích → SSI → 26/11/2026 → 10:30 → Chi phí giao dịch**. Chọn **Mua** và nhập **100000** cổ phiếu. Giá khớp bình quân mô phỏng là **19.058,7 đồng/cổ phiếu**. Chuyển sang ngày **27/11** để xem một phiên chỉ có nến giá.

## Phạm vi sản phẩm

**Vấn đề.** Nhà đầu tư cá nhân thường chỉ nhìn giá khớp và tổng khối lượng. Họ không biết lúc định đặt lệnh, mua bán ngay sẽ tốn bao nhiêu (spread, trượt giá), sổ lệnh hấp thụ được bao nhiêu cổ phiếu, cung cầu ba mức đang nghiêng về đâu, và phút nào thanh khoản bất thường.

**Sản phẩm.** Sổ Phiên thu sổ lệnh 3 mức theo thời gian thực qua WebSocket, lưu lại từng phiên, rồi tính:
- các chỉ số vi cấu trúc: spread (bps, đồng, bước giá), độ sâu, mất cân bằng;
- **mô phỏng lệnh khớp ngay** để ước tính trượt giá;
- **cảnh báo bất thường** có cơ sở, kèm phần đánh giá quy tắc;
- xu hướng qua nhiều phiên;
- kết luận phiên bằng tiếng Việt, có ghi mốc so sánh.

**Người dùng:** nhà đầu tư cá nhân theo dõi SSI, HPG, FPT (HOSE).

Đây là công cụ phân tích học thuật, không phải khuyến nghị đầu tư. Sản phẩm không gửi lệnh thật.

## Kiến trúc

```
SSI FastConnect WebSocket (quote 3 mức) ──► realtime/so_phien_log.py ──► realtime/data/so_phien.sqlite3
SSI FastConnect REST (nến 1 phút)       ──► realtime/lay_lich_su_1m.py ─► realtime/data/lich_su_1m/*.csv
Dữ liệu HOSE bổ sung (bạn cùng lớp ghi)  ──► realtime/nhap_du_lieu_ban.py ─► realtime/data/so_phien_ban.sqlite3
                                                     │
              so-phien-web/du_lieu.py  (đọc chỉ đọc, khử trùng, độ phủ, kết luận)
              so-phien-web/phan_tich.py (mô phỏng khớp, cảnh báo, đánh giá)
                                                     │
              so-phien-web/mo_web.py (API JSON, 127.0.0.1:8766)  ·  xuat_tinh.py (bản tĩnh để deploy)
                                                     │
              Giao diện: Tổng quan · Phân tích · Cảnh báo · Xu hướng · Kết luận · Dữ liệu · Cách đọc
```

Bộ thu và web là hai tiến trình độc lập. Web chỉ đọc dữ liệu đã lưu và không giữ khóa API, nên vẫn mở được khi bộ thu đang tắt.

## Cài đặt

Yêu cầu Python 3.10 trở lên. Mở PowerShell tại thư mục gốc dự án:

```powershell
py -3 -m pip install -r requirements.txt   # chỉ bộ thu cần ssi-sdk; web dùng thư viện chuẩn
```

## Cấu hình

Để thu mới, chuẩn bị Client ID, API Key và API Secret do SSI cấp. Chạy bộ thu rồi nhập khi terminal hỏi. Với bộ thu trực tuyến, cũng có thể đặt ba biến môi trường nêu trong `.env.example` trong phiên PowerShell. Tệp này là mẫu tên biến. Chỉ sao chép thành `.env` chưa đưa các giá trị vào môi trường của tiến trình Python.

Để giữ nguyên bộ số liệu dùng trong báo cáo, hãy giải nén thêm một bản dự án riêng rồi thực hiện các lệnh thu mới trong bản đó. Sau khi thu xong, chạy web từ cùng thư mục để xem kết quả. Lệnh tải nến lấy lại giá và khối lượng theo phút; sổ lệnh cần được ghi trong giờ giao dịch.

## Chạy

| Việc | Lệnh |
|---|---|
| Thu sổ lệnh trong phiên (cổng 8765) | `py -3 .\realtime\so_phien_log.py` |
| Tải nến 1 phút sau phiên | `py -3 .\realtime\lay_lich_su_1m.py` |
| Nhập dữ liệu bổ sung (chạy lại khi có file mới) | `py -3 .\realtime\nhap_du_lieu_ban.py D:\duong-dan\data.zip` |
| Mở web phân tích | `py -3 .\so-phien-web\mo_web.py` rồi vào http://127.0.0.1:8766 |
| Xuất bản tĩnh để deploy | `py -3 .\so-phien-web\xuat_tinh.py` → thư mục `so-phien-web\dist` |
| Kiểm thử web và phân tích | `py -3 -m unittest discover -s so-phien-web -p "test_*.py" -v` |
| Kiểm thử bộ thu | `py -3 -m unittest discover -s realtime -p "test_*.py"` |

**Deploy bản tĩnh.** Kéo thả thư mục `dist` vào Netlify Drop, hoặc đưa lên GitHub Pages hay Cloudflare Pages. Bản tĩnh khoảng 4 MB, gồm JSON đã tính sẵn và 2.343 bản tin gốc để đối chiếu. Nó không chứa SQLite gốc và không chứa khóa. Sau mỗi phiên mới, chạy lại `xuat_tinh.py` rồi tải lên lại.

## Cấu trúc dữ liệu (từ điển dữ liệu rút gọn)

**SQLite `realtime/data/so_phien.sqlite3`.** Thời gian lưu theo ISO 8601 có múi giờ +07:00.

| Bảng | Trường chính | Ý nghĩa |
|---|---|---|
| `frames` | `symbol`, `source_time` (giờ SSI), `received_at` (giờ máy nhận), `raw` (4 mảng SDK trả), `bids`/`asks` (sổ đã chuẩn hóa), `spread` (bps), `depth` (cp), `imbalance` (−1…1), `quality`, `usable` | Mọi bản tin quote nhận được, kể cả bản bị loại (lặp, đến muộn, ngoài phiên) để truy vết |
| `minutes` | `day`, `symbol`, `minute`, `id` → `frames.id` | Bản tin hợp lệ cuối cùng của mỗi phút: đây là "ảnh chụp cuối phút" |
| `runs` | `part` (Sáng/Chiều), `opened`, `seen`, `closed`, `reason` | Các lần chạy bộ thu; dùng để phân biệt phút thiếu do bộ thu tắt và phút bộ thu chạy nhưng không có bản tin |
| `events` | `at`, `note` | Nhật ký: kết nối, mất kết nối, nối lại, chốt phiên |

**Dữ liệu bổ sung `realtime/data/so_phien_ban.sqlite3`.** Có cùng các bảng `frames`, `minutes`, `runs`, `events` (id bắt đầu từ 1.000.000.000 để không trùng). Ngoài ra có `tham_chieu` (giá tham chiếu, trần, sàn theo ngày), `khop_phut` (khớp lệnh gộp theo phút: tổng KL, mua chủ động, bán chủ động, không rõ bên) và `gia_ngay` (giá và khối lượng theo ngày của SSI, HPG, VN-Index từ 07/2026, dùng cho chỉ số khối lượng so với trung bình 20 phiên và bối cảnh VN-Index; dữ liệu này không có FPT). Bảng được tạo từ sổ lệnh 10 mức, khớp lệnh và masterdata do bạn cùng lớp ghi qua SSI WebSocket, xử lý bằng chính các hàm kiểm tra của bộ thu. Web gộp hai nguồn: **phút nào bộ thu của mình có thì giữ của mình**, chỉ phút thiếu mới dùng dữ liệu bổ sung, và mỗi ảnh sổ lệnh ghi rõ nguồn.

**CSV nến `realtime/data/lich_su_1m/MÃ_TỪNGÀY_ĐẾNNGÀY_HHMM.csv`.** Cột: `symbol, tradingDate (YYYY/MM/DD HH:MM:SS, UTC+7), open, high, low, close, volume`. Đơn vị giá là đồng, khối lượng là cổ phiếu. Các lần tải có ngày trùng nhau; web gộp theo (mã, phút) và lấy bản của lần tải sau.

## Kiểm soát chất lượng dữ liệu

- **Khử trùng nến.** Mỗi (mã, phút) giữ một nến. Riêng SSI có 7.756 dòng đọc được nhưng chỉ 2.033 phút duy nhất. Cả ba mã có 26 phút giá khác nhau giữa hai lần tải.
- **Lọc bản tin ở bộ thu.** Loại bản tin lặp, đến muộn, ngoài phiên; gắn cờ khi sổ thiếu 3 mức hoặc giá chéo.
- **Phân loại phút thiếu sổ lệnh** (bộ thu tắt / có chạy nhưng không có bản tin) và hiển thị là thiếu, không nội suy.
- **Kiểm chứng.** Một nến được so với dòng CSV gốc. Một ảnh sổ lệnh được tính lại từ bản tin gốc và so với giá trị trong SQLite. Chỉ báo kỹ thuật và mô phỏng được đối chiếu giữa bản JavaScript và bản Python.

## Giới hạn đã biết

- Chỉ có 3 mức giá mỗi phía. Mô phỏng không ngoại suy phần khối lượng vượt độ sâu 3 mức.
- Sổ lệnh chỉ có ở những phút có bộ ghi đang chạy. Bộ thu của mình có 23/11, 26/11 và một phần 20/11 (từ 13:28), 25/11 (từ 10:01). Dữ liệu bổ sung lấp đủ **6 phiên 18, 19, 20, 23, 25, 26/11**. Hai nguồn trùng giá mua/bán tốt nhất ở 98,5% số phút cùng có (2.073 phút). Nến 1 phút có 9 phiên (16–27/11; mẫu không có dữ liệu ngày 24/11); 27/11 không có sổ lệnh.
- Dữ liệu bổ sung có 10 mức giá nhưng mọi chỉ số tính trên 3 mức để nhất quán.
- Mốc lịch sử P75/P25 cùng phút cần ít nhất 5 ngày sổ lệnh trước đó: hiện chỉ phiên 26/11 đủ điều kiện.
- **Nguồn dữ liệu bổ sung.** Bạn cùng lớp ghi dữ liệu này, kèm điều kiện "chỉ dùng cho học tập, không phân phối lại". Cần ghi rõ nguồn trong báo cáo. Hỏi ý bạn trước khi đưa bản tĩnh (có chứa số liệu suy ra từ dữ liệu này) lên mạng công khai.
- Phần đánh giá cảnh báo là thống kê mô tả trên mẫu nhỏ, không phải kiểm định nhân quả.
- Phạm vi 3 mã HOSE.
- **Nguồn dữ liệu chính.** Sổ Phiên dùng SSI FastConnect cho cả luồng báo giá trực tuyến và lịch sử nến một phút.

## An toàn

- Không lưu khóa trong mã, SQLite hay bản xuất.
- Không gửi, sửa hay hủy lệnh giao dịch.
- Không thu dữ liệu tài khoản.

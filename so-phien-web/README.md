# Sổ Phiên · web phân tích thanh khoản trong phiên

Web chạy trên máy, chỉ đọc dữ liệu đã lưu trong thư mục `realtime` bên cạnh (thêm `realtime/data/so_phien_ban.sqlite3` nếu đã nhập dữ liệu bổ sung; phút nào bộ thu của mình có thì giữ của mình):

- `realtime/data/lich_su_1m/*.csv`: nến 1 phút do `realtime/lay_lich_su_1m.py` tải từ SSI.
- `realtime/data/so_phien.sqlite3`: sổ lệnh do `realtime/so_phien_log.py` thu qua WebSocket. Web mở file này ở chế độ chỉ đọc.

Web không gọi SSI và không cần Client ID hay API Key. Bộ thu có thể chạy song song: khi đang mở, web đọc lại dữ liệu mỗi 15 giây và tự nhận ngày mới.

## Mở web (PowerShell trong VS Code, tại thư mục gốc dự án)

```powershell
py -3 .\so-phien-web\mo_web.py
```

Sau đó mở <http://127.0.0.1:8766>. Mặc định là nền tối với hình nền lưới. Nút **Giao diện** ở góc dưới sidebar (trên điện thoại là biểu tượng ở cuối thanh tab) cho chọn nền tối hoặc sáng (dùng khi chiếu máy chiếu) và 7 hình nền: Lưới kỹ thuật, Cực quang, Dòng chảy, Độ sâu sổ lệnh, Dải nến, Sài Gòn về đêm, Trơn. Lựa chọn được nhớ cho lần mở sau. Yêu cầu Python 3.10 trở lên, chỉ dùng thư viện chuẩn.

- Muốn tự mở trình duyệt: `py -3 .\so-phien-web\mo_web.py --mo-trinh-duyet`
- Nếu cổng bận: `py -3 .\so-phien-web\mo_web.py --port 8767`
- Muốn đọc dữ liệu ở thư mục khác: `--realtime D:\duong-dan\realtime`
- Dừng web: nhấn Ctrl+C.

Bộ thu (cổng 8765) và web phân tích (cổng 8766) là hai tiến trình độc lập. Cần thu phiên mới thì mở terminal thứ hai và chạy bộ thu như trước.

## Bản tĩnh để deploy

```powershell
py -3 .\so-phien-web\xuat_tinh.py
py -3 -m http.server 8080 --directory .\so-phien-web\dist   # xem thử tại http://127.0.0.1:8080
```

Đưa thư mục `dist` lên Netlify Drop, GitHub Pages hoặc Cloudflare Pages. Sau mỗi phiên mới, xuất lại.

## Kiểm thử

```powershell
py -3 -m unittest discover -s so-phien-web -p "test_*.py" -v
```

Bộ test có hai nhóm:

- **Nhóm dữ liệu tự tạo**, không cần dữ liệu thật: khử trùng CSV, thứ tự các lần tải, dòng hỏng, bước giá, mẫu tính tay trong README bộ thu, phân loại phút thiếu sổ lệnh, chạy khi chưa có SQLite, tự nhận ngày mới.
- **Nhóm đối chiếu dữ liệu thật**: một nến so với dòng CSV gốc, một ảnh sổ lệnh so với bản tin gốc trong bảng `frames`, ngày 25/11 trước 10:01, ngày 27/11 chỉ có nến, ngày nghỉ 24/11, và `indicators.js` so với một cách tính độc lập. Phép so chỉ báo cần có Node.js, nếu không có sẽ tự bỏ qua.

## Cấu trúc

| File | Vai trò |
|---|---|
| `mo_web.py` | Máy chủ HTTP chỉ đọc. Các API: `/api/tong-quan`, `/api/phien` (kèm cảnh báo), `/api/xu-huong`, `/api/khung?id=`, `/api/chan-doan` |
| `phan_tich.py` | Logic tài chính: mô phỏng lệnh khớp ngay qua 3 mức, 5 quy tắc cảnh báo có cơ sở (không nhìn trước), đánh giá quy tắc theo mức nền của từng mã-ngày |
| `mo_phong.js` | Bản JavaScript của mô phỏng (giao diện tương tác), được test đối chiếu với bản Python |
| `xuat_tinh.py` | Xuất bản tĩnh `dist/` để deploy (JSON tính sẵn, không chứa SQLite hay khóa) |
| `du_lieu.py` | Đọc và khử trùng CSV, đọc SQLite, tính độ phủ, viết kết luận phiên bằng tiếng Việt |
| `tokens.css` | Design system dùng chung: màu (nền tối/sáng), chữ, khoảng cách và các component (panel, nút, nhóm nút, nhãn, bảng, ô trạng thái trống). Muốn thêm trang mới thì dùng lại các biến và class trong file này |
| `backgrounds.css`, `nen/*.svg`, `saigon.webp` | Các kiểu hình nền. Ba file SVG là hoa văn tự tạo, dùng làm mask nên đổi màu theo theme. `saigon.webp` là ảnh có sẵn trong dự án |
| `index.html`, `style.css`, `app.js` | Khung dashboard (sidebar, thanh trên, băng giá) và 7 trang: Tổng quan, Phân tích (kèm Mô phỏng khớp ngay), Cảnh báo, Xu hướng, Kết luận, Dữ liệu, Cách đọc. URL dạng `#/phan-tich/2026-11-26/SSI/10:30` |
| `chart.js` | Biểu đồ nhiều tầng trên canvas, có trục phút nén giờ nghỉ trưa |
| `indicators.js` | SMA 20, EMA 9, Bollinger (20, 2), RSI 14, MACD (12, 26, 9). Logic giữ nguyên bản cũ, đã được kiểm chứng |
| `fonts/` | Inter (OFL) cho chữ, DejaVu Sans Mono cho số. Đã lọc giữ ký tự cần dùng, chạy không cần mạng |
| `test_du_lieu.py`, `test_phan_tich.py` | 30 kiểm thử tự động |

## Quy ước số liệu (chi tiết ở nút “Cách đọc” trên web)

- Giờ Việt Nam UTC+7. Giá tính bằng đồng/cổ phiếu, đúng như SSI trả. Khối lượng tính bằng cổ phiếu. Spread tính bằng bps, đồng và số bước giá.
- Mỗi (mã, phút) chỉ giữ một nến. Khi nhiều lần tải trùng nhau, giữ bản của lần tải sau theo ngày-giờ ghi trong tên file. Các phút có giá trị khác nhau giữa hai lần tải được liệt kê trong **Nhật ký dữ liệu**.
- % thay đổi luôn ghi rõ mốc so sánh. Mốc chính là giá đóng cửa phiên trước, lấy từ nến 14:45 của ngày giao dịch liền trước có trong dữ liệu. Mốc phụ là giá mở của nến đầu ngày.
- Ảnh sổ lệnh của một phút là bản tin hợp lệ cuối cùng máy nhận trong phút đó. Phút thiếu sổ lệnh được hiển thị là thiếu kèm lý do, không nội suy.

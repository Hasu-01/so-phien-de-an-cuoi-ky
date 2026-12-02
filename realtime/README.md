# Sổ Phiên · Thu sổ lệnh SSI V3

Dành cho nhà đầu tư cá nhân theo dõi thanh khoản cổ phiếu HOSE. Bản này dùng một kết nối WebSocket Market Data, mặc định ghi SSI, HPG và FPT vào SQLite trên máy đang chạy Python. Đóng tab trình duyệt vẫn thu. Máy cần thức, còn mạng và còn chạy tiến trình. Khi tắt máy hoặc đóng terminal, cần khởi động lại bộ thu. Dữ liệu đã ghi vẫn còn. Không thể thu bù sổ lệnh từ tệp nến ngày.

## Chạy từ thư mục dự án bằng PowerShell trong VS Code

Dùng Python 3.10 trở lên. Các lệnh dưới đây dành cho thư mục có thư mục con `realtime`.

```powershell
py -3 --version
py -3 -m pip install "ssi-sdk==3.3.2"
py -3 .\realtime\so_phien.py
```

Nhập ẩn Client ID được SSI cấp, API Key và API Secret ngay trong terminal. Có thể dùng các biến môi trường SSI_CLIENT_ID, SSI_API_KEY và SSI_API_SECRET trước khi chạy. Bộ thu không ghi các thông tin này vào mã, SQLite hay bản xuất. SDK tự quản lý heartbeat, làm mới kết nối và đăng ký lại chủ đề khi phục hồi. Thông báo “Đã nhận và ghi bản tin SSI đầu tiên của kết nối” xác nhận đã ghi quote. Đăng nhập REST thành công mới xác nhận quyền dùng endpoint REST đã thử.

Mở <http://127.0.0.1:8765/> để xem web. Giao diện đọc SQLite mỗi 2,5 giây, trong khi Python ghi ngay từng bản tin. Để chỉ thu SSI, thêm `--symbols SSI`. Dừng bằng Ctrl+C. Mở dữ liệu sau khi dừng bộ thu bằng `py -3 .\realtime\so_phien.py --replay`. Lệnh này hoạt động cả khi chưa cài SDK. Mỗi máy chỉ nên chạy một tiến trình thu vào cùng cơ sở dữ liệu. Cổng mặc định cũng giúp phát hiện lần chạy trùng.

Bộ thu chờ giờ Việt Nam UTC+7. Với sổ lệnh cổ phiếu HOSE, lịch khớp lệnh sáng 09:00–11:30, chiều 13:00–14:45 gồm ATO/ATC. Chương trình nhận đến hết giây đóng buổi và loại dữ liệu nguồn thuộc buổi khác khỏi chỉ báo. Phần giao dịch thỏa thuận sau ATC nằm ngoài phạm vi. Ngày lễ được đọc từ ngay_nghi.txt, hiện có lịch 2026. Thêm ngày nghỉ sàn công bố cho năm tiếp theo rồi khởi động lại. Nếu bật giữa buổi chỉ ghi từ lúc kết nối. Trạng thái chờ ngoài giờ hoặc số bản tin bằng 0 là trạng thái hợp lệ.

## Lưu trữ, kiểm tra và trình diễn

- Tệp mặc định là realtime/data/so_phien.sqlite3. Bảng frames giữ từng bản tin quote do SDK chuyển tới gồm mã, buổi, giờ SSI nguyên gốc, giờ nguồn chuẩn hóa và giờ nhận UTC+7, bốn mảng giá/lượng SDK trả, sổ chuẩn hóa, cờ chất lượng, ba kết quả. Giá theo đơn vị nguồn. Mỗi giao dịch SQLite đã commit chứa cả bản tin và cập nhật ảnh cuối phút. Khi sao chép SQLite, hãy dừng bộ thu bình thường trước để hoàn tất các tệp WAL.
- Bảng runs giữ thời điểm mở thực tế, mốc hoạt động gần nhất và giờ chốt quan sát. Bảng events ghi kết nối/ngắt, lần nhận bản tin đầu và chốt buổi kèm số khung nhận. Sau sự cố đột ngột, khi khởi động lại, chương trình ghi rõ mốc hoạt động cuối cùng thay cho việc suy đoán đã thu đủ phiên. Ngày có ít nhất một ảnh hợp lệ được đếm là ngày có mẫu, cần đối chiếu cả nhật ký để đánh giá độ phủ.
- Bảng minutes trỏ đến ảnh hợp lệ cuối mỗi phút theo giờ máy nhận. Dữ liệu đến muộn, ngoài buổi và bản lặp liên tiếp cùng thời gian nguồn và bốn mảng vẫn được lưu để truy vết. Giá chéo hoặc sổ một phía thiếu spread. Thiếu ba mức mỗi phía thiếu độ sâu và mất cân bằng. Khoảng trắng trong đường biểu diễn thể hiện phút thiếu mẫu. Một khoảng im lặng có thể do sổ chưa đổi.
- Lọc mã, ngày và phút trên bảng. “Xuất bản tin CSV” xuất toàn bộ khung nhận theo mã/ngày. “Lưu bản phiên JSON” xuất các ảnh cuối phút, số liệu và nhật ký để xem lại trên web tại mục Sổ lệnh. Khi import, trình duyệt đọc tệp ngay trên máy.
- Mẫu tính tay cho kiểm thử: bid 24.950, ask 25.050, B = 12.000, A = 8.000. Spread 40 bps, độ sâu 20.000 cổ phiếu và mất cân bằng +0,20. Quy tắc cảnh báo của bản khung dùng spread > P75 đồng thời độ sâu < P25 ở cùng mã và phút của tối đa 10 ngày có quan sát trước đó, tối thiểu 5 mẫu ngày đầy đủ. Phân vị nội suy tuyến tính. Ngưỡng này cần đánh giá tỷ lệ cảnh báo và độ nhạy trên các phiên thu sau.
- Chạy `py -3 -m unittest discover -s realtime -p "test_*.py"` để tái lập kiểm thử ngoại tuyến. Khi có phiên thật, lưu CSV và bản phiên, so sánh một ảnh sổ cùng thời điểm với bảng giá SSI và kiểm tra thủ công ba chỉ báo. So sánh cùng đơn vị giá, cùng trạng thái cập nhật và ghi sai lệch thời điểm. Trình diễn cả một buổi mất mạng/thử nối lại hoặc chưa nhận dữ liệu. Lưu bằng chứng đã che định danh cá nhân.
- Theo đề, gom ít nhất 5 phiên theo khuyến nghị, ưu tiên 10 phiên trở lên. Sau đó đánh giá mức bao phủ, số mẫu và khoảng trống, đối chiếu chỉ báo, ghi cả trường hợp cảnh báo đúng/sai rồi hoàn thiện báo cáo 8–12 trang và video. Thiết kế SSI-only cần đối chiếu điều khoản NEO cốt lõi trong đề.

## Nguồn

- [SSI Market Data WebSocket](https://developers.ssi.com.vn/en/docs/tutorials/websocket-data)
- [Mô hình bản tin và ví dụ bid/ask](https://developers.ssi.com.vn/en/docs/api-reference/subscribeUnsubscribeMarketData)
- [SDK Python 3.3.2](https://pypi.org/project/ssi-sdk/3.3.2/)
- [Giờ giao dịch HOSE theo SSI](https://www.ssi.com.vn/khach-hang-ca-nhan/quy-dinh-giao-dich-tai-hsx)
- [Lịch HOSE 2026](https://www.hsx.vn/vi/tin-tuc/hose-thong-bao-lich-nghi-giao-dich-nam-2026/2437411) và thông báo 2215/TB-SGDHCM bổ sung nghỉ ngày 24/11/2026.
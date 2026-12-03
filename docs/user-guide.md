# Hướng dẫn người dùng

## 1. Đăng ký và đăng nhập

1. Mở ứng dụng và chọn biểu tượng đăng nhập hoặc trang [Giám sát](/monitoring).
2. Đăng ký bằng email và mật khẩu đủ ít nhất 12 ký tự, hoặc đăng nhập bằng
   thông tin do quản trị viên cấp.
3. Tài khoản đăng ký mới nhận vai trò `viewer`; quản trị viên cấp role và
   phạm vi organization/factory/department/Plant khi cần.
4. Dùng nút chuyển sáng/tối ở thanh điều hướng nếu cần. Đăng xuất qua menu
   người dùng.

Nếu hệ thống chưa có tài khoản admin, việc khởi tạo đầu tiên phải do người
vận hành được ủy quyền thực hiện bằng bootstrap token cấu hình ở backend.
Không yêu cầu hoặc gửi bootstrap token cho người dùng cuối.

## 2. Chọn khu vực phân tích

| Trang | Dùng cho |
| --- | --- |
| `/` | Phân tích file phần cứng, so sánh model/khoảng thời gian, xu hướng và các công cụ phần cứng liên quan |
| `/production` | Phân tích KPI sản xuất |
| `/quality` | Pareto, xu hướng và chỉ số chất lượng/SPC từ dữ liệu phù hợp |
| `/machine-intelligence` | Chỉ số máy và phân tích thiết bị sản xuất |
| `/material-intelligence` | Phân tích dữ liệu vật liệu/lô |
| `/predictive-intelligence` | Dự báo dữ liệu sản xuất theo chuỗi quan sát |
| `/root-cause` | Điều tra nguyên nhân và kế hoạch hành động |
| `/system-integration` | Chạy các miền sản xuất, chất lượng, root cause, machine, material và predictive cùng một file CSV/XLSX |
| `/integrations` | Preview và đồng bộ tệp CSV/XLSX qua connector đã cấu hình |

Tên module không có nghĩa là đã có kết nối trực tiếp với thiết bị. Connector
ERP/MES/SCADA/PLC/CMMS đang ở mức catalog/preview trừ khi có adapter riêng
được triển khai.

## 3. Tải tệp và phân tích phần cứng

1. Mở trang chính và đăng nhập bằng tài khoản có quyền `admin` hoặc `operator`.
2. Chọn tệp. Các phần mở rộng được nhận diện gồm CSV, XLSX, PDF, DOCX, JSON,
   XML, TXT, LOG, HTML/HTM, PNG/JPG, Parquet, Prometheus text và OpenMetrics.
   Khả năng trích xuất thực tế phụ thuộc nội dung và parser.
3. Với dữ liệu nhiều tệp, dùng thao tác multi-file: cần 2–10 tệp, tối đa
   25 MiB tổng dung lượng. Inventory phần cứng và workbook bộ ca kiểm thử
   được phân tích riêng theo từng file; kết quả chung giữ lại nguồn và không
   nối các bảng khác schema. Dữ liệu sản xuất tương thích mới được chuẩn hóa
   và gộp thành dataset cho phân tích xu hướng.
4. Kiểm tra cảnh báo parse, số dòng hợp lệ, đơn vị, nguồn và thiết bị trước
   khi dùng kết quả.
5. Với tác vụ dài, theo dõi trạng thái job. Lịch sử và mã phân tích giúp mở
   lại kết quả.

Giới hạn parser chính gồm 100.000 dòng và 500 cột. Không tải dữ liệu cá nhân,
bí mật doanh nghiệp hoặc tệp firmware nhạy cảm nếu chưa được tổ chức cho phép.

## 4. Đọc kết quả, bằng chứng và độ tin cậy

- Đọc tóm tắt cùng trạng thái chất lượng dữ liệu, warning và phần giới hạn.
- Kết quả xác định (ví dụ thống kê/kiểm tra quy tắc) khác với diễn giải AI.
- Mở evidence ID để kiểm tra nguồn gốc/quan sát khi giao diện cung cấp tham
  chiếu; xem thông tin tệp, hash, sheet/dòng/cột và lịch sử nếu có.
- Phân biệt quan sát đã xác nhận với suy luận và giả thuyết. Độ tin cậy không
  phải xác suất thống kê đã hiệu chuẩn.
- Không kết luận nguyên nhân, hỏng hóc, khả năng tương thích hoặc compliance
  chỉ dựa trên một giá trị/ảnh chụp.
- Nếu Gemini không khả dụng, kết quả có thể vẫn gồm phần tính toán xác định;
  kiểm tra trạng thái AI trước khi dựa vào phần giải thích.

## 5. So sánh và xu hướng

- So sánh model cần có tên model nhận diện được trong dữ liệu và chọn ít nhất
  hai model.
- So sánh theo thời gian cần dữ liệu có ngày/giờ và chọn hai khoảng ngày.
- Phân tích xu hướng cần đủ điểm thời gian; các bản ghi không có timestamp
  không được tự gán thời gian.
- Cần so sánh cùng loại chỉ số, đơn vị và điều kiện thu thập. Kết quả tương
  quan không chứng minh nguyên nhân.

## 6. Giám sát và cảnh báo

1. Quản trị viên/operator cấu hình organization, factory, department, Plant,
   dây chuyền và phạm vi quyền phù hợp.
2. Tải snapshot/CSV phù hợp làm dataset, kiểm tra cột và granularity.
3. Định nghĩa rule, ngưỡng, severity và lịch kiểm tra; đánh giá dữ liệu sau
   khi xác thực preview.
4. Theo dõi alert status, phân công, snooze, ghi chú và history. Xử lý alert
   như tín hiệu cần kiểm tra, không tự động coi là chẩn đoán.
5. Kiểm tra kênh email/webhook và cấu hình gửi trước khi dựa vào notification.

## 7. Báo cáo

1. Mở **Báo cáo**, chọn organization/phạm vi và bản ghi phân tích nguồn.
2. Soạn nội dung, lưu phiên bản draft và gửi duyệt.
3. Reviewer phê duyệt hoặc từ chối kèm lý do. Chỉ phát hành phiên bản đã được
   duyệt theo workflow.
4. Xuất PDF/XLSX sau khi được cho phép. Xuất trực tiếp phần cứng có thể bị tắt
   theo application setting; khi đó dùng quy trình báo cáo có duyệt.

## 8. Quản trị người dùng

Trang **Giám sát** cung cấp quản lý user và organization hierarchy cho vai trò
được phép. Cấp quyền theo nguyên tắc tối thiểu: role cần thiết và chỉ gán
factory/department/Plant mà người dùng cần xử lý. Kiểm tra lại quyền sau đổi
nhóm hoặc thay đổi trách nhiệm.

## 9. Hỗ trợ sự cố

Ghi lại thời điểm, tên trang, thao tác đã thực hiện, mã lịch sử/job (nếu có)
và `X-Request-ID` cho lỗi server. Không gửi token, mật khẩu, API key hay nội
dung tệp nhạy cảm. Xem thêm [Troubleshooting](security-operations.md#troubleshooting).

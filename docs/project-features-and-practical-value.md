# Tổng quan tính năng HardwareAI và giá trị thực tiễn

## 1. Mục đích tài liệu

Tài liệu này tổng hợp các khả năng được triển khai trong mã nguồn HardwareAI,
giải thích người dùng có thể làm gì, dữ liệu nào cần có và tính hữu ích trong
quy trình thực tế. Đây là mô tả phạm vi phần mềm, không phải cam kết rằng mọi
khả năng đã được nghiệm thu trên dữ liệu hoặc hạ tầng của một nhà máy cụ thể.

HardwareAI hỗ trợ hai nhóm công việc chính:

1. Phân tích dữ liệu phần cứng và telemetry.
2. Phân tích, giám sát và cải tiến hoạt động sản xuất.

Frontend được xây dựng bằng Next.js; API dùng FastAPI; PostgreSQL lưu tài
khoản, lịch sử phân tích, dữ liệu giám sát và quy trình báo cáo. Một số phần
diễn giải ngôn ngữ tự nhiên có thể dùng Gemini nếu môi trường đã cấu hình khóa
API. Phần tính KPI, chuẩn hóa và kiểm tra quy tắc chủ yếu do Python thực hiện.

## 2. Bản đồ chức năng

| Nhóm | Người dùng làm gì | Giá trị thực tiễn |
| --- | --- | --- |
| Phân tích phần cứng | Tải file kiểm kê hoặc telemetry để nhận diện, chuẩn hóa và chạy analyzer phù hợp | Giảm thời gian đọc file thủ công; làm rõ dữ liệu nào thực sự có |
| Phân tích sản xuất | Tính KPI, xu hướng và sàng lọc bất thường từ dữ liệu CSV/XLSX | Tạo một góc nhìn nhất quán hơn từ file vận hành |
| Chất lượng và nguyên nhân | Phân tích lỗi, Pareto, SPC có điều kiện, liên hệ và giả thuyết điều tra | Hỗ trợ ưu tiên kiểm tra và đặt câu hỏi điều tra |
| Máy móc và vật liệu | Đánh giá chỉ số thiết bị, hao hụt, lô và nhà cung cấp | Hỗ trợ xác định nơi cần kiểm tra sâu hơn |
| Dự báo và điều hành | Dự báo có điều kiện, what-if, tổng quan nhiều miền và hàng đợi khuyến nghị | Hỗ trợ lập kế hoạch; không tự đưa ra quyết định thay quản lý |
| Giám sát | Lưu snapshot, đặt ngưỡng, đánh giá theo lịch, xử lý alert và notification | Phát hiện tín hiệu vận hành cần người phụ trách xem xét |
| Tích hợp file | Xem trước, ánh xạ và đồng bộ CSV/XLSX theo Plant | Giảm thao tác nhập file lặp lại và lưu dấu vết đồng bộ |
| Lịch sử, báo cáo, cải tiến | Lưu kết quả, duyệt/phát hành báo cáo và theo dõi hành động | Giữ khả năng truy xuất và khép kín vòng cải tiến |
| Quản trị và vận hành | Phân quyền, giới hạn phạm vi dữ liệu, health checks và metrics | Giảm truy cập quá quyền và hỗ trợ xử lý sự cố |
| Ảnh đại diện tài khoản | Click avatar để chọn ảnh, lưu base64 vào PostgreSQL, hiển thị placeholder nếu null | Cá nhân hóa giao diện, nhận biết người dùng nhanh hơn |

## 3. Phân tích phần cứng và telemetry

Giao diện chính (`/`) cho phép tải file phần cứng và xem kết quả phân tích.
Quy trình phía backend gồm nhận diện loại file, trích xuất bảng, lập hồ sơ
dữ liệu, chọn analyzer theo điều kiện đầu vào, tính kết quả xác định và có thể
yêu cầu Gemini diễn giải thêm.

### 3.1. Đọc nhiều định dạng và lập hồ sơ dữ liệu

Các loại đầu vào được hỗ trợ ở luồng phân tích phần cứng gồm CSV, XLSX, PDF,
DOCX, JSON, XML, TXT, LOG, HTML/HTM, PNG/JPG, Parquet, Prometheus text và
OpenMetrics. CSV/XLSX và bảng văn bản được xử lý bằng parser phù hợp; ảnh,
PDF scan hoặc bảng nhúng có thể cần Gemini để trích xuất khi đã bật cấu hình
AI. Việc nhận ra phần mở rộng không đảm bảo mọi cấu trúc bên trong đều trích
xuất được.

Kết quả profiling có thể cho biết định dạng, sheet/bảng, tiêu đề cột, kiểu
giá trị suy đoán, trường thời gian, đơn vị, phân loại dữ liệu, số dòng chất
lượng và trường chưa nhận diện. Tên cột gốc và giá trị nguồn được giữ làm
cơ sở đối chiếu; trường lạ không bị tự ý xóa chỉ vì chưa có ánh xạ.

**Giá trị thực tế:** người vận hành có thể xem file có đúng dạng dữ liệu mong
đợi hay không trước khi tin vào KPI hoặc kết luận. Điều này đặc biệt hữu ích
khi nhiều nhà cung cấp xuất dữ liệu với cách đặt tên cột khác nhau.

**Điều kiện và giới hạn:** giới hạn parser, kích thước file và số dòng phụ
thuộc endpoint; kiểm tra Swagger/API guide của phiên bản đang chạy trước khi
tải file lớn. File scan, nội dung mơ hồ và cột không có đơn vị rõ ràng có thể
cần xác minh thủ công.

### 3.2. Chuẩn hóa phần cứng và thư viện tri thức

Knowledge pack có từ điển thuộc tính, alias cột, quy tắc ngữ nghĩa, đơn vị,
cảm biến, taxonomy, JSON Schema và nguồn tham khảo. Nhóm dữ liệu bao gồm CPU,
GPU, memory, storage, firmware, bus/connectivity, power/thermal và monitoring.
Các chuẩn hoặc giao diện như SMBIOS/DMI, UEFI, ACPI, CIM, Redfish, IPMI,
PCI/PCIe, USB, SATA/SAS, NVMe và một số loại thẻ nhớ có thể được nhận diện
qua dấu hiệu cấu trúc.

Khi có quy tắc chuyển đổi phù hợp, kết quả có thể lưu giá trị và đơn vị gốc,
giá trị/đơn vị chuẩn hóa, phương pháp cùng phiên bản quy tắc. Nhãn đơn vị
được nhận diện không đồng nghĩa mọi số liệu đều đã được đổi đúng về cùng một
đại lượng.

**Giá trị thực tế:** thống nhất tên trường và giúp so sánh file từ nhiều
nguồn, đồng thời giữ lại dữ liệu gốc để người dùng kiểm tra lại.

**Giới hạn:** nhận diện cấu trúc hoặc chuẩn chỉ là tín hiệu phân loại, không
phải chứng nhận tuân thủ, tương thích hay an toàn. Không suy ra topology
thiết bị chỉ từ việc hai trường xuất hiện cùng file.

### 3.3. Analyzer chuyên biệt và giải thích quyết định

Registry và router có các analyzer CPU, GPU, memory, storage, firmware,
connectivity, power, thermal, diagnostic và performance. Router dựa trên
profile và hợp đồng đầu vào của analyzer để ghi quyết định như được chọn,
không áp dụng, thiếu dữ liệu hoặc bị chặn; kết quả có thể nêu trường khớp,
trường còn thiếu và lý do.

**Giá trị thực tế:** người dùng thấy được vì sao một phân tích được chạy hoặc
bị bỏ qua, thay vì chỉ nhận một kết quả tổng quát khó kiểm tra.

**Giới hạn:** analyzer chỉ có thể phân tích những trường có mặt và đủ ngữ
cảnh. Ví dụ, một giá trị nhiệt độ đơn lẻ không đủ kết luận throttling; memory
clock được báo cáo không tự chứng minh hiệu năng hay độ ổn định.

### 3.4. Kiểm tra chất lượng, bằng chứng và giới hạn

Kết quả có thể bao gồm dữ liệu thiếu/sai, bản ghi trùng, bất nhất đơn vị,
thời gian và thiết bị; ánh xạ cột; sensor được nhận diện; cảnh báo; evidence
tham chiếu về nguồn; trạng thái thực thi và giới hạn phân tích.

**Giá trị thực tế:** kỹ sư có thể lần từ một nhận định về file, dòng/cột hoặc
record mà nhận định đó dựa trên; từ đó xác nhận trước khi thay linh kiện hay
điều chỉnh thiết bị.

**Giới hạn:** evidence chỉ truy xuất được đến mức thông tin nguồn đã được
cung cấp và parser giữ lại. Confidence hiện là cơ sở heuristic, không phải
xác suất đã hiệu chuẩn. Một kết quả có HTTP 200 không tự chứng minh phép
phân tích đúng.

### 3.5. Tác vụ bất đồng bộ, phân tích nhiều file và so sánh

Tệp phân tích phần cứng có thể đưa vào PostgreSQL-backed job queue và theo dõi
trạng thái, kết quả; lịch sử job liên kết với Analysis History. Luồng nhiều
file giữ kết quả riêng theo từng file nếu schema khác nhau; chỉ các file sản
xuất tương thích mới được chuẩn hóa để phân tích như một dataset gộp.

Giao diện phần cứng còn có so sánh model, so sánh các khoảng thời gian khi
đầu vào có KPI và thời gian phù hợp, phân tích xu hướng và đánh giá trước/sau
can thiệp.

**Giá trị thực tế:** job giúp giao diện không phải chờ một request dài; so
sánh giúp nhìn thay đổi theo model hoặc thời điểm thay vì chỉ đọc từng file
riêng.

**Giới hạn:** so sánh có ý nghĩa khi model, chỉ số, đơn vị và điều kiện thu
thập tương thích. Dữ liệu inventory tĩnh không tự biến thành chuỗi thời gian;
file nhiều schema không được nối tùy tiện.

### 3.6. Dataset telemetry phần cứng

API telemetry có thể tạo dataset, thêm bản ghi, liệt kê dataset và records,
rồi chạy phân tích theo thời gian. Hệ thống giữ thời điểm quan sát và thời
điểm tiếp nhận, múi giờ, đơn vị gốc/chuẩn hóa và trạng thái quan sát. Kiểm
tra theo thời gian có thể phát hiện bản ghi trùng/xung đột, thứ tự thời gian,
độ trễ, đơn vị không nhất quán và khoảng lấy mẫu bị thiếu nếu người dùng khai
báo chu kỳ lấy mẫu.

**Giá trị thực tế:** tách dữ liệu cảm biến theo thời gian khỏi bảng sản xuất,
giúp kiểm tra chất lượng chuỗi telemetry và truy lại thời điểm nhận dữ liệu.

**Giới hạn:** thiếu dữ liệu không được tự đổi thành 0. Phát hiện xu hướng là
mô tả; không phải forecast hoặc cảnh báo ngưỡng được quản trị nếu chưa có
baseline và rule tương ứng.

## 4. Phân tích sản xuất và chất lượng

Các trang nghiệp vụ dùng chung nền tảng chuẩn hóa Manufacturing Dataset.
Nguồn thông thường là CSV/XLSX; người dùng có thể cung cấp ánh xạ cột, múi
giờ nguồn và đơn vị. Kết quả được lưu trong Analysis History.

### 4.1. Manufacturing Analytics và Production Intelligence

Phân tích có thể xử lý sản lượng thực tế/kế hoạch, thời gian bắt đầu/kết thúc,
cycle time, thời gian hoạt động/chờ/downtime và chiều dữ liệu như product,
process, line, machine, shift, date. Trang `/production` trình bày KPI,
chênh lệch so với kế hoạch, xu hướng theo thời gian, breakdown, anomaly và
ứng viên bottleneck.

Các phép tính phụ thuộc mẫu số được yêu cầu. Ví dụ, utilization cần cặp thời
gian vận hành và thời gian khả dụng; line efficiency cần standard cycle time
và thời gian khả dụng. Nếu đầu vào thiếu, kết quả được để trống/không đủ dữ
liệu thay vì đoán mẫu số.

**Giá trị thực tế:** hỗ trợ ca trưởng hoặc quản lý sản xuất nhìn sản lượng
theo kế hoạch, phát hiện kỳ có biến động và xác định công đoạn cần kiểm tra.

**Giới hạn:** dữ liệu phải mô tả đúng sự kiện được cộng gộp; không nên lặp
tổng sản lượng cuối cùng ở mỗi công đoạn nếu các dòng không phải sản lượng
độc lập. Bottleneck/anomaly là tín hiệu sàng lọc, không phải bằng chứng về
nguyên nhân hay năng lực máy.

### 4.2. Quality Intelligence

Trang `/quality` hỗ trợ tổng hợp lỗi và inspected quantity, Pareto loại lỗi,
trend, SPC và một số chỉ số năng lực quá trình khi điều kiện dữ liệu thỏa mãn.
Có thể dùng defect type, product/process/line/shift, process sequence,
first-pass, rework, scrap, measurement, subgroup và giới hạn kỹ thuật.

Mỗi loại KPI có quy tắc đầu vào riêng. Defect rate cần numerator/denominator
tương thích; P/C/U charts cần dữ liệu đếm và inspected tương ứng; X-bar/R và
Cp/Cpk chỉ được tính khi kích thước subgroup, số lượng đo, độ ổn định và giả
định phân phối đáp ứng điều kiện đã định.

**Giá trị thực tế:** giúp ưu tiên loại lỗi hoặc khu vực cần xác minh, theo
dõi thay đổi chất lượng và phát hiện tín hiệu vượt khỏi biến động thông
thường.

**Giới hạn:** giới hạn kiểm soát hoặc capability không thay thế đánh giá
chuyên môn về quy trình đo, hiệu chuẩn gauge, thiết kế lấy mẫu hay yêu cầu
khách hàng. Các điều kiện không đạt sẽ dẫn đến trạng thái chưa đủ dữ liệu,
không được coi là chất lượng tốt.

### 4.3. Root Cause Intelligence

Trang `/root-cause` có thể nhận file kết hợp hoặc file sản xuất và chất lượng
riêng, nếu hai nguồn có khóa thời gian và chiều nhóm tương thích. Kết quả
gồm tương quan Pearson/Spearman, nhóm bằng chứng 6M (Man, Machine, Method,
Material, Measurement, Environment), giả thuyết xếp hạng, worksheet 5 Whys
và kế hoạch hành động xác minh.

**Giá trị thực tế:** giúp đội vận hành lập danh sách giả thuyết có bằng chứng
để đi xác minh tại hiện trường thay vì tìm nguyên nhân bằng cảm tính.

**Giới hạn:** tương quan và cùng xuất hiện không chứng minh quan hệ nhân quả.
Điểm hỗ trợ giả thuyết là heuristic, không phải xác suất hoặc kiểm định nhân
quả. Nếu thiếu khóa liên kết, outcome hoặc mẫu số, hệ thống không nên khẳng
định nguyên nhân.

## 5. Máy móc, vật liệu và dự báo

### 5.1. Machine Intelligence

Trang `/machine-intelligence` phân tích dữ liệu máy như trạng thái, thời gian
khả dụng/vận hành, downtime có kế hoạch, lý do downtime, standard cycle time,
sản lượng, lỗi và lịch sử hành động/kết quả bảo trì. Khi đủ dữ liệu có thể
tính availability, performance, quality, OEE, MTBF và MTTR; giao diện cũng
hiển thị Pareto downtime, anomaly screening và ưu tiên bảo trì.

**Giá trị thực tế:** giúp phân loại thời gian dừng máy và hỗ trợ đội bảo trì
quyết định thiết bị nào nên được kiểm tra trước.

**Giới hạn:** các công thức cần dữ liệu nhất quán về lịch chạy, thời gian dừng
và sản lượng. Hệ thống không tự suy ra khoảng sự kiện từ tín hiệu rời rạc,
không tạo work order và không tự xác nhận kết quả bảo trì. Anomaly screening
không phải predictive maintenance đã được chứng nhận.

### 5.2. Material Intelligence

Trang `/material-intelligence` phân tích planned/actual consumption, đơn vị,
giá, tổng chi phí, material loss/scrap, supplier, lot, product, process,
batch, sản lượng và chất lượng. Có thể làm rõ chênh lệch tiêu hao, yield/waste,
chi phí và liên hệ lot với dữ liệu lỗi hiện có.

**Giá trị thực tế:** hỗ trợ tìm công đoạn tiêu hao vượt kế hoạch, theo dõi
lot và xác định nhà cung cấp cần xem xét chất lượng hoặc dữ liệu thêm.

**Giới hạn:** không cộng chi phí giữa các currency khác nhau; không chuyển đổi
đơn vị không tương thích; lot có liên hệ với lỗi là quan sát, không chứng
minh lot gây lỗi. Xếp hạng rủi ro nhà cung cấp là tín hiệu sàng lọc, không
phải chứng nhận nhà cung cấp.

### 5.3. Predictive Intelligence và what-if

Trang `/predictive-intelligence` sử dụng dữ liệu theo ngày, các đặc trưng
trễ/trung bình trượt và baseline đơn giản để dự báo một số đại lượng nếu đủ
lịch sử. Kết quả có thể báo sai số holdout; phần what-if mô phỏng thay đổi
năng lực, vật liệu, downtime hoặc chất lượng theo các giả định được nêu.

**Giá trị thực tế:** cung cấp góc nhìn định lượng sơ bộ để lập kế hoạch và
kiểm tra “nếu giả định thay đổi thì con số sẽ thay đổi thế nào”.

**Giới hạn:** đây không phải mô hình machine-learning được huấn luyện. Dự
báo cần đủ số quan sát và độ phủ lịch; thiếu ngày không được điền thành 0.
Khoảng dự báo và confidence screen không bảo đảm xác suất bao phủ. What-if
là phép tính độ nhạy theo giả định, không phải ước lượng tác động nhân quả.
Hệ thống không suy ra xác suất hỏng máy chỉ từ trạng thái hiện tại.

## 6. Phân tích tích hợp và tổng quan doanh nghiệp

### 6.1. System Integration & Final Acceptance

Trang `/system-integration` chạy một file CSV/XLSX qua nền tảng chung và các
miền Production, Quality, Root Cause, Machine, Material và Predictive. Kết
quả có trạng thái từng miền, tóm tắt, evidence và liên hệ xuyên miền khi dữ
liệu ghép đủ điều kiện.

**Giá trị thực tế:** tiết kiệm thao tác gửi cùng file qua nhiều trang; thuận
tiện cho rà soát ban đầu và kiểm tra các miền có dữ liệu hỗ trợ.

**Giới hạn:** cùng xuất hiện trong một file không đủ để ghép hai miền. Tương
quan, lot association và kết hợp tín hiệu máy-sản xuất không chứng minh quan
hệ nhân quả. Gemini tắt mặc định; việc chạy nhiều miền không đồng nghĩa mọi
miền đều có kết quả nếu đầu vào thiếu.

### 6.2. Enterprise Intelligence

Trang `/enterprise-intelligence` tổng hợp các phân tích gần nhất, độ phủ miền,
alert đang hoạt động, case cải tiến, user activity, metadata audit AI, dấu
vết nguồn và mức sẵn sàng của mẫu báo cáo. Có thể xếp hàng khuyến nghị từ các
kết quả đã lưu theo độ ưu tiên và evidence/source history liên quan.

**Giá trị thực tế:** giúp quản lý xem một nơi những việc cần chú ý, nguồn của
khuyến nghị và các phân tích còn thiếu hoặc đã cũ.

**Giới hạn:** đây là màn hình tổng hợp và hàng đợi rà soát. Nó không tự tạo
lệnh bảo trì, tự điều phối escalation hoặc tự phát hành báo cáo. Quyền xem
phụ thuộc vai trò và Plant được cấp.

## 7. Giám sát, cảnh báo và quản trị người dùng

Trang `/monitoring` hỗ trợ:

- Đăng ký/đăng nhập, đổi mật khẩu, đặt lại mật khẩu, đăng xuất và quản lý
  phiên.
- Quản lý Organization → Factory → Department/Plant → Production Line.
- Quản lý người dùng, vai trò và phạm vi Factory/Department/Plant.
- Cập nhật tên hiển thị và ảnh đại diện tài khoản.
- Tạo snapshot/dataset giám sát, cấu hình lịch đánh giá và đánh giá ngay.
- Tạo rule ngưỡng cho production, defects, defect rate hoặc downtime.
- Xem cảnh báo, cập nhật trạng thái, lịch sử xử lý và hộp thư in-app.
- Cấu hình tùy chọn nhận thông báo; backend có thể gửi email hoặc webhook
  nếu các kênh tương ứng được cấu hình.
- Xem dashboard tổng quan trong phạm vi được cấp.

**Giá trị thực tế:** biến file snapshot định kỳ thành vòng lặp theo dõi có
người phụ trách, lịch sử alert và thông báo, thay vì phải so sánh thủ công
mỗi lần.

**Giới hạn:** rule và anomaly chỉ đánh giá dữ liệu đã nhập. Email/webhook cần
thiết lập hạ tầng phù hợp và xác nhận gửi thực tế. Anomaly là tín hiệu để
điều tra, không tự động xác nhận sự cố. Quyền Plant phải được cấp rõ ràng;
đăng ký mới mặc định không có quyền quản trị.

### 7.2. Ảnh đại diện tài khoản (Avatar Upload)

**Mô tả chi tiết:** Người dùng có thể click vào ảnh đại diện (hoặc ô trắng chứa chữ cái đầu nếu chưa có ảnh) trên trang `/monitoring` hoặc navigation bar để chọn file ảnh từ máy. File ảnh được đọc thành base64 data URL (`data:image/...;base64,...`) và lưu vào cột `avatar_url` (kiểu `Text`) trong bảng `alert_users` qua endpoint `PATCH /api/monitoring/auth/me` nhận `multipart/form-data`. Giới hạn 2 MB/file. Nếu không có ảnh, hiển thị ô tròn trắng (chế độ sáng) hoặc xám đậm (chế độ tối) chứa chữ cái đầu của tên hiển thị, tương tự Facebook.

**Đầu vào:** File ảnh (jpg, png, v.v.) tối đa 2 MB, gửi kèm `display_name` qua `multipart/form-data`.

**Đầu ra:** Cập nhật `avatar_url` trong bảng `alert_users`; phản hồi trả về `_user_json` kèm `avatar_url`. Frontend hiển thị ảnh ngay trước khi lưu qua `FileReader.readAsDataURL`, sau đó đồng bộ lại từ API khi lưu thành công.

**Giá trị thực tiễn:** Cá nhân hóa giao diện, giúp nhận biết người dùng nhanh hơn trong navigation bar và header trang monitoring. Hỗ trợ cả chế độ sáng và tối qua CSS variables (`[data-theme="dark"]`), placeholder tự đổi màu nền và màu chữ cho phù hợp.

**Giới hạn:** Ảnh được lưu trực tiếp trong PostgreSQL dưới dạng base64, do đó kích thước database sẽ tăng theo số lượng và kích thước ảnh upload. Không nên upload ảnh quá lớn (giới hạn 2 MB đã áp dụng). Không có chức năng xóa avatar riêng; để bỏ ảnh, người dùng cần cập nhật lại bằng cách không chọn ảnh hoặc admin can thiệp trực tiếp database nếu cần.

## 8. Tích hợp dữ liệu dạng file

Trang `/integrations` hiện hỗ trợ registry và connector dạng file CSV/XLSX:
preview header/sample, gợi ý ánh xạ cột, cấu hình timezone/đơn vị, tạo
connector theo Plant/Line, đồng bộ file và xem lịch sử lần chạy. Sync lưu
checksum nguồn, mapping/normalization, số dòng nhập/từ chối và thông tin
lineage; upload thành công có thể tạo Monitoring Dataset và chạy pipeline
đánh giá hiện có. Tải lại cùng file với cấu hình giống nhau được xử lý theo
cơ chế idempotency đã triển khai.

**Giá trị thực tế:** phù hợp khi nhà máy có thể xuất báo cáo từ hệ thống
hiện tại rồi đưa vào HardwareAI theo một quy trình có kiểm tra và lưu dấu
vết.

**Giới hạn quan trọng:** ERP, MES, SCADA, PLC, CMMS và các tên hệ thống khác
trong registry/catalog không đồng nghĩa đã có kết nối trực tiếp theo giao
thức vendor. Tích hợp đang được mô tả là user-triggered file ingestion; chưa
nên giả định có đồng bộ tự động định kỳ hoặc lấy dữ liệu live.

## 9. Lịch sử phân tích, cải tiến và báo cáo

### 9.1. Analysis History

Trang `/history` cho phép tìm và mở lại kết quả đã lưu; một số quyền có thể
xem rộng hơn cho administrator. Tùy loại phân tích, lịch sử có thể giữ
analysis type, thời điểm, nguồn file/checksum, người tạo, scope, kết quả,
evidence và phiên bản thuật toán.

**Giá trị thực tế:** phục vụ đối chiếu các lần phân tích, truy lại nguồn và
dùng kết quả làm đầu vào báo cáo hoặc công việc cải tiến.

**Giới hạn:** lịch sử không nhất thiết lưu nguyên file tải lên lâu dài. Cần
kiểm tra chính sách lưu trữ database và backup của môi trường sử dụng.

### 9.2. Theo dõi cải tiến liên tục

Trang `/improvements` ghi nhận case theo Plant, vấn đề, giả thuyết, hành động,
người phụ trách, độ ưu tiên, hạn hoàn thành, baseline, số đo sau thực hiện,
yếu tố gây nhiễu và đánh giá. Chênh lệch KPI được tính từ các số liệu đã nhập.

**Giá trị thực tế:** giúp tổ chức ghi lại ai làm gì, kỳ vọng thay đổi nào và
kết quả trước/sau có quan sát được hay không.

**Giới hạn:** thay đổi trước/sau không tự chứng minh hành động là nguyên
nhân; nhãn evidence-confidence phản ánh mức đầy đủ hồ sơ, không phải khoảng
tin cậy thống kê.

### 9.3. Governed Reports

Trang `/reports` hỗ trợ tạo bản nháp từ nguồn phân tích, quản lý version,
submit để review, approve/reject, publish và export báo cáo được phát hành.
Có thiết lập quản trị cho phép hoặc giới hạn một số kiểu xuất trực tiếp. Giao
diện phân tích phần cứng cũng có thể xuất PDF/XLSX với các phần được chọn khi
policy cho phép.

**Giá trị thực tế:** giúp chuẩn hóa báo cáo, kiểm soát phiên bản và giữ bước
duyệt trước khi gửi số liệu ra ngoài.

**Giới hạn:** report renderer trình bày dữ liệu được cung cấp; bản thân việc
xuất file không kiểm định tính đúng đắn của dữ liệu hoặc kết luận.

## 10. Bảo mật, khả năng vận hành và triển khai

- **Authentication và phân quyền:** có role admin/operator/viewer, phạm vi
  truy cập theo Organization/Factory/Department/Plant, session management,
  rate limiting và audit hành động.
- **Bảo vệ dữ liệu:** password được lưu dạng hash; session/reset tokens lưu
  dạng digest. CORS không thay thế xác thực và kiểm tra quyền.
- **AI audit:** lời gọi AI có thể được audit; AI là tùy chọn và lỗi AI không
  nên làm mất phần kết quả xác định đã tính được.
- **Health và metrics:** `/health/live` và `/health/ready` phục vụ probe;
  endpoint `/api/ops/health` và `/api/ops/metrics` dành cho admin, cung cấp
  thông tin database, worker/scheduler, job và hoạt động AI/HTTP phù hợp.
- **Database migration:** schema được quản lý bằng Alembic; cần chạy migration
  thành công trước khi backend sử dụng schema mới.
- **Docker Compose:** hỗ trợ chạy PostgreSQL, migration một lần, backend và
  frontend trong các service riêng.
- **Vercel/Railway:** kiến trúc triển khai dự kiến dùng Vercel cho Next.js và
  Railway cho API/PostgreSQL. Môi trường production/staging, secrets, backup,
  URL backend và trạng thái deploy cần được kiểm tra riêng.

**Giá trị thực tế:** cung cấp nền tảng triển khai có kiểm soát, có log request
ID và health endpoint để đội vận hành điều tra sự cố.

**Giới hạn:** HTTP 200 từ trang chủ hoặc readiness chỉ xác nhận endpoint phản
hồi tại thời điểm kiểm tra; không chứng minh đăng nhập, upload, Gemini,
email/webhook, backup restore hoặc toàn bộ workflow đã hoạt động end-to-end.
Metrics HTTP process-local không thay thế hệ thống metrics tập trung khi có
nhiều worker. Cần có backup và diễn tập restore riêng cho database production.

## 11. Luồng sử dụng gợi ý

1. Đăng nhập bằng tài khoản và quyền phù hợp; nhờ admin cấp Plant nếu cần.
2. Chọn trang đúng với câu hỏi: phần cứng, production, quality, machine,
   material, predictive, root cause hoặc system integration.
3. Tải file, kiểm tra header, đơn vị, timezone, phạm vi và cảnh báo chất lượng.
4. Đọc KPI xác định cùng evidence, trạng thái analyzer, cảnh báo và giới hạn.
5. Chỉ xem phần AI như diễn giải bổ sung; kiểm tra từng nhận định với nguồn.
6. Lưu history ID; nếu cần hành động, tạo improvement case hoặc report có
   quy trình duyệt.
7. Với theo dõi định kỳ, dùng connector file hoặc snapshot/rule monitoring;
   xác nhận người nhận và kênh thông báo trước khi phụ thuộc vào alert.

## 12. Điều HardwareAI không tự khẳng định

- Không chứng nhận một linh kiện, thiết bị hoặc quy trình tuân thủ tiêu chuẩn.
- Không biến tương quan thành quan hệ nhân quả hoặc giả thuyết thành chẩn đoán.
- Không lấp dữ liệu thiếu bằng số 0 hoặc tự suy ra mẫu số KPI chưa có.
- Không coi component/defect label là sensor telemetry nếu không có ngữ cảnh
  đo phù hợp.
- Không coi forecast/what-if là cam kết sản lượng hoặc xác suất sự cố đã hiệu
  chuẩn.
- Không tự thực hiện bảo trì, phát hành lệnh công việc hoặc phê duyệt báo cáo.
- Không tuyên bố có adapter live tới ERP/MES/SCADA/PLC chỉ vì các hệ thống đó
  được nêu trong catalog hoặc kế hoạch tích hợp.
- Không đảm bảo dữ liệu local tự xuất hiện trong Railway. Mỗi môi trường có
  database riêng; việc phát hành code/schema không tự đồng bộ bản ghi.

## 13. Tài liệu tham khảo trong repository

- [Hướng dẫn người dùng](./user-guide.md)
- [Kiến trúc hệ thống và database](./architecture-database.md)
- [API reference](./api.md)
- [AI và chuẩn dữ liệu](./ai-and-data.md)
- [Swagger testing guide](./swagger-testing-guide.md)
- [Security và vận hành](./security-operations.md)
- [Testing và acceptance report](./testing-report.md)
- [Backend technical guide](../backend/README.md)
- [Trang Swagger production](https://aistudymate-production.up.railway.app/docs)

Các tài liệu/API trên có thể mô tả phiên bản khác nhau nếu code hiện tại chưa
được deploy. Với một môi trường cụ thể, OpenAPI và mã nguồn đúng commit đang
chạy là căn cứ xác nhận endpoint và trạng thái triển khai.

# Hướng dẫn kiểm thử API bằng Swagger

Hướng dẫn này dùng contract OpenAPI của backend trong repository. Các ví dụ
là dữ liệu giả lập, chỉ chạy trên local hoặc staging có database riêng.
Không dùng Swagger production để thử POST/PATCH/DELETE.

## 1. Mở Swagger và chuẩn bị xác thực

Khởi chạy backend local sau khi xác nhận `DATABASE_URL` trỏ tới database test:

```powershell
cd D:\AIpicture\backend
.\venv\Scripts\python.exe -m alembic upgrade head
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Mở `http://127.0.0.1:8000/docs`. Chọn một endpoint, bấm **Try it out**,
nhập dữ liệu ở **Parameters** hoặc **Request body**, rồi bấm **Execute**.

Endpoint GET thường không cần body. Với ID trong đường dẫn, thay `{id}` bằng
ID thật từ response trước đó. Với `multipart/form-data`, chọn file ở ô `file`
hoặc `files`; không chuyển request upload thành JSON.

### Tạo tài khoản viewer và đăng nhập

Gọi `POST /api/monitoring/auth/signup`, chọn **application/json**:

```json
{
  "email": "swagger.viewer01@example.test",
  "display_name": "Swagger Viewer",
  "password": "Test-Only-Password-123"
}
```

Sau đó gọi `POST /api/monitoring/auth/login`:

```json
{
  "email": "swagger.viewer01@example.test",
  "password": "Test-Only-Password-123"
}
```

Copy `access_token` từ response. Bấm **Authorize** ở đầu trang Swagger, dán
token vào trường HTTP Bearer rồi authorize. Nếu endpoint trả `401`, kiểm tra
đã authorize đúng backend/base URL chưa; nếu trả `403`, tài khoản có thể
thiếu role hoặc quyền Plant.

Đăng ký công khai chỉ tạo viewer. `POST /api/monitoring/auth/bootstrap-admin`
chỉ dùng trên database test mới, khi cấu hình bootstrap token và chưa có admin.
Không bootstrap hoặc đổi role trên production.

## 2. Health, history và quyền vận hành

| Thao tác | Nhập gì |
| --- | --- |
| `GET /health/live` | Không cần nhập gì; kiểm tra tiến trình API còn chạy. |
| `GET /health/ready` | Không cần nhập gì; kiểm tra backend và database readiness. |
| `GET /api/history` | Query tùy chọn `page=1`, `page_size=10`, `analysis_type`; cần bearer token. |
| `GET /api/history/{history_id}` | Điền ID lịch sử có trong danh sách; cần quyền sở hữu hoặc admin. |
| `DELETE /api/history/{history_id}` | Điền ID lịch sử test; thao tác xóa không thể hoàn tác. |
| `GET /api/ops/health`, `GET /api/ops/metrics` | Không có body; cần admin. Chỉ đọc dữ liệu vận hành. |

## 3. Hardware analysis

Các endpoint `/api/hardware/*` cần đăng nhập bằng admin/operator.

| Endpoint | Loại request và các trường cần nhập |
| --- | --- |
| `POST /api/hardware/analyze` | Form: `file` (bắt buộc), `custom_prompt` (tùy chọn). |
| `POST /api/hardware/jobs` | Form: `file` (bắt buộc), `custom_prompt`, `plant_id` (tùy chọn). Lấy `job_id` từ response. |
| `GET /api/hardware/jobs` | Query `page=1`, `page_size=20`. |
| `GET /api/hardware/jobs/{job_id}` | Path `job_id` lấy từ response tạo job; lặp lại GET để theo dõi trạng thái. |
| `POST /api/hardware/analyze-multiple` | Form `files`: thêm 2–10 file; tổng dung lượng tối đa 25 MiB. Kết quả `hardware_multi_file` phân tích từng file và từng sheet tương thích, báo quan hệ khóa/cardinality và time overlap nhưng không tự join hoặc nối dòng (`dataset_id` để trống vì chưa tạo bảng hợp nhất). Bộ dữ liệu thuần sản xuất tương thích trả về `manufacturing_multi_file` và `dataset_id`. |
| `POST /api/hardware/compare` | Form `file`; nhập `model_a` và `model_b` hoặc lặp `model_names` (không dùng đồng thời; trường cặp để trống được bỏ qua). Nếu có cột `Production`, endpoint so sánh KPI sản xuất (Defects/Downtime tùy chọn). Nếu không có `Production`, endpoint so sánh thuộc tính inventory của cùng cột model, ví dụ chọn CPU trong `CPU Model`; kết quả giữ nguyên giá trị và số dòng nguồn, không suy luận benchmark hay tương thích. |
| `POST /api/hardware/compare-periods` | Form: `file`, `period_a_start`, `period_a_end`, `period_b_start`, `period_b_end` theo `YYYY-MM-DD`; `dimension` tùy chọn. Chỉ dùng với dữ liệu KPI có `Production` và ngày ghi nhận/snapshot theo từng dòng. `BIOS Date` không phải thời gian snapshot; inventory tĩnh dùng `/api/hardware/compare` để đối chiếu thông số. |
| `POST /api/hardware/trends` | JSON: `dataset_id`, `granularity` (`day`, `week`, `month`); tùy chọn `start_date`, `end_date`. |
| `POST /api/hardware/evaluate-intervention` | JSON: `dataset_id`, `before_start_date`, `before_end_date`, `after_start_date`, `after_end_date`; `model` tùy chọn. |
| `GET /api/hardware/standards` | Không có body; trả metadata standards pack. |
| `POST /api/hardware/standards/detect` | JSON: `{"text":"SMBIOS Type 0 BIOS Version"}` hoặc `{"columns":["NVMe Critical Warning","Temperature"]}`. |
| `POST /api/hardware/telemetry/validate-schema` | JSON phải có `schema` và `instance`; xem ví dụ bên dưới. |
| `POST /api/hardware/export` | JSON: `format` (`pdf`/`xlsx`), `sections` (ít nhất 1 mục), `organization_id`, `plant_id`, `payload`; cần admin setting cho phép direct export. |

`POST /api/hardware/analyze` và `POST /api/hardware/jobs` trả thêm
`file_profile` và `analysis_routing`. Profiling diễn ra trước analyzer:
kiểm tra cấu trúc, header, kiểu giá trị, lĩnh vực, entity, timestamp, đơn vị
và chất lượng. Trong `analysis_routing.decisions`, trạng thái `selected`
nghĩa là capability đủ điều kiện; `insufficient_data` nghĩa là yêu cầu phù
hợp nhưng thiếu trường/dữ liệu; `not_applicable` nghĩa là không phù hợp; và
`blocked` nghĩa là dependency hoặc trạng thái bật/tắt không cho phép chạy.

Ví dụ gửi prompt yêu cầu một phân tích cụ thể:

```text
custom_prompt = "Chỉ phân tích nhiệt độ GPU và nêu rõ các trường dữ liệu còn thiếu"
```

Router ánh xạ yêu cầu CPU/GPU/RAM/storage/firmware/connectivity/power/thermal/
diagnostic/benchmark sang registry có version. Prompt không thể bỏ qua
prerequisite; ví dụ yêu cầu GPU nhưng file chỉ có CPU sẽ ghi GPU là
`insufficient_data`, không tự dựng kết quả. Kết quả AI (nếu được cấu hình)
chỉ diễn giải các đầu ra xác định và quyết định routing đã ghi nhận.

Với `/api/hardware/analyze`, frontend hiển thị thêm trạng thái đầy đủ, tính
hợp lệ của giá trị và timestamp lỗi từ `hardware_profile.data_quality` và
`file_profile.temporal`. Mỗi mục `measurement_normalizations` giữ thêm
`source_record_id`, `sensor_raw` và `device_label` để đối chiếu phép đo với
dòng nguồn. `ai_error_code` là mã lỗi Gemini (nếu backend nhận diện được),
không phải HTTP status của endpoint HardwareAI; kết quả phân tích xác định
vẫn được giữ khi phần diễn giải AI lỗi.

### Đọc phạm vi KPI, routing và evidence

Với kết quả phân tích có `unified_analysis`, dùng các trường sau để đánh giá
chất lượng thay vì chỉ dựa vào HTTP 200:

- `analysis_scope` tách tổng dòng đầu vào, dòng hợp lệ, trùng, không hợp lệ,
  rỗng, đủ điều kiện và bị loại. `eligible_records` có thể lớn hơn
  `valid_records`: lỗi ở cột tùy chọn chỉ loại dòng khỏi metric bị ảnh hưởng,
  không nhất thiết loại dòng khỏi mọi metric.
- `metric_scope` ghi giá trị, đơn vị, số dòng được tính, số dòng không đủ dữ
  liệu, căn cứ tính (`basis`) và `evidence_id` riêng cho từng metric.
  `defect_rate` dùng các dòng có cả `Production` và `Defects` hợp lệ; số
  `defects` có thể dùng số lỗi tường minh, số defective units hoặc một sự kiện
  cho dòng có phân loại lỗi, theo `basis`.
- `data_quality.quality_score` là điểm chất lượng dữ liệu; còn
  `confidence_assessment` là heuristic riêng, không phải xác suất đúng.
- `analysis_routing.decisions[].explanation` giải thích vì sao analyzer được
  chọn hoặc chưa phù hợp. Trong hardware profile, `measurement_normalizations`
  giữ giá trị/đơn vị gốc cùng giá trị/đơn vị chuẩn hóa và số dòng nguồn để đối
  chiếu evidence. Ví dụ `MHz` được chuẩn hóa về `Hz`, còn `MT/s` thuộc chiều
  data-rate riêng; không suy ra hiệu năng hoặc độ ổn định chỉ từ clock.
- Với dự báo `insufficient_data`, xem `reason_vi` và `requirements` của từng
  forecast; chúng nêu số quan sát hiện có và điều kiện còn thiếu. Phân tích
  máy không có `Machine ID` chỉ được hiểu ở cấp tổng hợp.

### Hardware Telemetry Dataset riêng

Các endpoint dưới đây cần bearer token admin/operator. Đây là luồng
`hardware_telemetry`, độc lập với Monitoring Dataset và dataset sản xuất dùng
bởi `/api/hardware/trends`. Trước khi chạy, cập nhật schema:
`cd D:\AIpicture\backend; .\venv\Scripts\python.exe -m alembic upgrade head`.

1. `POST /api/hardware/telemetry/datasets`: tạo dataset; timezone phải là
   IANA, sampling interval và allowed lateness tính bằng giây.
2. `POST /api/hardware/telemetry/datasets/{dataset_id}/records`: nhập tối đa
   5.000 records/lần; `observed_at` bắt buộc có offset timezone. `ingested_at`
   được backend đóng dấu, không nhập từ client.
3. `POST /api/hardware/telemetry/datasets/{dataset_id}/analyze`: tính chuỗi
   theo thiết bị/metric, thống kê duplicate, dữ liệu đến sai thứ tự/quá muộn,
   đơn vị không nhất quán và sampling slot bị thiếu.
4. `GET /api/hardware/telemetry/datasets` và
   `GET /api/hardware/telemetry/datasets/{dataset_id}`: liệt kê/đọc metadata
   dataset thuộc tài khoản hiện tại; admin có thể xem mọi dataset.
5. `GET /api/hardware/telemetry/datasets/{dataset_id}/records`: đọc các record
   đã ingest theo thứ tự `observed_at` tăng dần, phân trang với `page` (mặc
   định `1`) và `page_size` (mặc định `20`, tối đa `100`). Người dùng chỉ xem
   được record thuộc dataset của mình; dataset không tồn tại hoặc không thuộc
   quyền trả về `404`.

Tạo dataset:

```json
{
  "name": "Workstation telemetry test",
  "timezone": "Asia/Ho_Chi_Minh",
  "sampling_interval_seconds": 60,
  "allowed_lateness_seconds": 30,
  "source": "sensor-agent"
}
```

Ingest mẫu; gửi `null` cùng trạng thái `not_measured` khi phép đo chưa có,
không gửi số 0 thay thế:

```json
{
  "records": [
    {
      "device_id": "HW-001",
      "metric": "cpu_temperature",
      "value": 86,
      "unit": "F",
      "observed_at": "2026-12-04T10:00:00+07:00",
      "source": "sensor-agent",
      "quality_status": "valid",
      "metadata": {"sensor_id": "CPU-PKG"}
    },
    {
      "device_id": "HW-001",
      "metric": "cpu_temperature",
      "value": null,
      "unit": "C",
      "observed_at": "2026-12-04T10:01:00+07:00",
      "source": "sensor-agent",
      "quality_status": "not_measured"
    }
  ]
}
```

Kết quả giữ `value`/`unit` gốc cùng giá trị/đơn vị chuẩn hóa và rule chuyển
đổi. Analyzer chỉ gộp đơn vị tương thích; duplicate xung đột bị loại khỏi
thống kê và được báo riêng. Trend chỉ mang tính mô tả, không tự sinh ngưỡng,
chẩn đoán nguyên nhân hoặc forecast. Dùng endpoint `/api/hardware/trends`
cho dataset sản lượng có `Date` và `Production` như trước.

Đọc records trong Swagger: gọi `GET /api/hardware/telemetry/datasets/{dataset_id}/records`,
điền `dataset_id` nhận được từ bước tạo dataset và có thể đặt `page=1`,
`page_size=20`. Response trả về `items` gồm dữ liệu gốc, giá trị/đơn vị chuẩn
hóa, metadata và thời điểm ingest, cùng `pagination` để điều hướng:

```json
{
  "dataset_id": "d4a9e3f0-9c58-4fc6-a9df-3f2a5aefc5e1",
  "dataset_type": "hardware_telemetry",
  "items": [
    {
      "device_id": "HW-001",
      "metric": "cpu_temperature",
      "value": 86,
      "unit": "F",
      "normalized_value": 30,
      "normalized_unit": "Cel",
      "quality_status": "valid",
      "observed_at": "2026-12-04T03:00:00+00:00"
    }
  ],
  "pagination": {
    "page": 1,
    "page_size": 20,
    "total": 2,
    "total_pages": 1
  }
}
```

Mỗi phần tử `items` còn có `id`, `conversion_metadata`, `ingested_at`,
`source` và `metadata`; response thực tế cũng có thể chứa thêm các trường này.

Ví dụ `POST /api/hardware/telemetry/validate-schema`:

```json
{
  "schema": {
    "type": "object",
    "properties": {
      "temperature": {"type": "number"}
    },
    "required": ["temperature"]
  },
  "instance": {"temperature": 42.5}
}
```

Ví dụ trend:

```json
{
  "dataset_id": "PASTE_DATASET_ID",
  "granularity": "day",
  "start_date": "2026-11-01",
  "end_date": "2026-11-30"
}
```

### Kiểm tra độ tin cậy của kết quả

Sau `POST /api/hardware/analyze`, kiểm tra các trường sau trong response:

- `analysis_type` phải giống `analysis_type` trong
  `result_data` của `GET /api/history/{history_id}`.
- `analysis_context.pipeline.analyzer_versions` và `rule_versions` ghi lại
  phiên bản đang chạy. Chi tiết history trả `algorithm_version` và
  `result_data.analysis_contract.rule_versions`.
- `evidence` cấp cao nhất phải tổng hợp evidence từ analyzer; nếu không có,
  `evidence_traceability` phải giải thích trạng thái đó.
- `result_data.analysis_contract.execution_status` phân biệt
  `insufficient_data` với lỗi thực thi. Đừng xem `insufficient_data` là lỗi
  HTTP hoặc bằng chứng analyzer bị hỏng.
- Mỗi phép đổi đơn vị phải giữ `value_raw`, `unit_raw`, `normalized_value`,
  `normalized_unit`, `conversion_method`, `conversion_rule_id` và
  `conversion_rule_version`.
- `hardware_standards.detected_standards` chỉ biểu thị tín hiệu nhận diện;
  `compliance_status: not_assessed` không xác nhận compliance.

Với inventory test có 5 thiết bị, có thể kiểm tra cụ thể:

1. `domain_analyses.cpu.metrics.matched_records.value` là `5`.
2. `hardware_profile.column_mapping` ánh xạ riêng `BIOS Version` sang
   `attributes.bios_version` và `SMBIOS Version` sang
   `attributes.smbios_version`.
3. `recognized_sensors` có `cpu_temperature`, `gpu_temperature`,
   `memory_temperature`, `storage_temperature` và `fan_speed` riêng biệt.
4. `GPU Memory GB`/`GPU VRAM GB` được phân loại là GPU memory; RAM hệ thống
   vẫn giữ các trường `memory.system_*`.
5. Nếu giá trị Storage Interface chỉ là NVMe/SATA, SAS không được phát hiện.
   `NVMe Version` không tự xác nhận NVMe Base Specification.
6. Trạng thái `Warning` phải tạo finding `device_health_status` có evidence
   nguồn và yêu cầu review, không tự kết luận phần cứng đã hỏng.
7. Không có timestamp đo lường hoặc workload/benchmark tương đương thì các
   phân tích xu hướng và benchmark phải báo thiếu dữ liệu, không tạo dữ liệu
   giả lập.

## 4. Production, quality và các analyzer theo miền

Các endpoint phân tích file dưới đây nhận **multipart/form-data**. Chọn file
CSV/XLSX test tại `file`; không dán nội dung file vào JSON. Các trường không
ghi bắt buộc có thể để mặc định trong Swagger.

| Endpoint | Trường cần nhập |
| --- | --- |
| `POST /api/production/analyze` | `file`; tùy chọn `source_timezone=UTC`, `downtime_unit=minutes`, `cycle_time_unit=seconds`, `duration_unit=minutes`, `production_unit=unit`, `include_ai=true`. |
| `POST /api/intelligence/analyze` | `file`; tùy chọn `analysis_question`, `column_mapping`, `source_timezone`, `downtime_unit`, `production_unit`, `include_ai`, `plant_id`. |
| `POST /api/quality/analyze` | `file`; tùy chọn `column_mapping`, `source_timezone`, `downtime_unit`, `production_unit`, `measurement_unit`, `include_ai`. |
| `POST /api/machine-intelligence/analyze` | `file`; tùy chọn `source_timezone`, `downtime_unit`, `duration_unit`, `cycle_time_unit`. |
| `POST /api/material-intelligence/analyze` | `file`; tùy chọn `column_mapping`, `source_timezone`, `production_unit`, `include_ai` (mặc định false). |
| `POST /api/predictive-intelligence/analyze` | `file`; tùy chọn `column_mapping`, units, `horizon` từ 1–30 (mặc định 7), `defect_threshold_percent` 0–100 và các trường giả định capacity/downtime/material/quality. |
| `POST /api/system-integration/analyze` | `file`; tùy chọn `problem_statement`, `column_mapping`, units, `horizon` 1–30, `include_ai`, `plant_id`. |
| `POST /api/root-cause/analyze` | `problem_statement` bắt buộc; gửi `file` gộp hoặc `production_file` và `quality_file`; có thể nhập mapping chung hoặc mapping riêng, `source_timezone`, `time_bucket`, `group_dimensions`, `outcome_metric`, `include_ai`, `plant_id`. |
| `GET /api/enterprise-intelligence/overview` | Query `days` (mặc định 30); cần quyền truy cập dữ liệu tương ứng. |

`column_mapping` trong các form upload là **chuỗi JSON**, ví dụ:

```text
{"Work Date":"Date","Good Qty":"Production","Reject Qty":"Defects"}
```

Nếu file đã có header chuẩn, để mapping trống ở lượt đầu để xem backend tự
nhận diện thế nào. Khi test root cause bằng hai file riêng, điền cả
`production_file` và `quality_file`; mapping riêng cũng phải là chuỗi JSON.

## 5. Monitoring, tổ chức, snapshot và alert

Các route này tạo hoặc thay đổi dữ liệu. Chỉ chạy trong database test.
Tạo hierarchy trước, giữ lại ID trả về rồi dùng ở bước sau:

1. `POST /api/monitoring/organizations`: `{"name":"Swagger Test Org"}`
2. `POST /api/monitoring/factories`: `{"organization_id":1,"name":"Swagger Factory"}`
3. `POST /api/monitoring/departments`: `{"factory_id":1,"name":"Swagger Dept"}`
4. `POST /api/monitoring/plants`: `{"factory_id":1,"department_id":1,"name":"Swagger Plant","timezone":"UTC"}`
5. `POST /api/monitoring/lines`: `{"plant_id":1,"name":"Line A"}`

Thay các ID ví dụ bằng ID thật nhận được từ response:

| Endpoint | Nhập gì |
| --- | --- |
| `GET /api/monitoring/auth/me` | Không có body; kiểm tra user/token hiện tại. |
| `PATCH /api/monitoring/auth/me` | JSON `{"display_name":"Swagger Viewer Updated"}`. |
| `POST /api/monitoring/auth/logout` | Không có body; bearer token hiện tại. |
| `POST /api/monitoring/auth/change-password` | `current_password`, `new_password`; chỉ dùng tài khoản test. |
| `POST /api/monitoring/auth/forgot-password` | `{"email":"swagger.viewer01@example.test"}`; không dùng email thật khi test. |
| `GET /api/monitoring/organizations`, `/factories`, `/departments`, `/plants` | Dùng GET; factory nhận query `organization_id`, department nhận `factory_id`. |
| `POST /api/monitoring/datasets` | JSON `name`, `plant_id`, `data_rows` bắt buộc; tùy chọn `line_id`, `granularity`, `schedule_interval`, `schedule_unit`. |
| `POST /api/monitoring/upload` | Form `files` (chọn snapshot CSV), `plant_id`; tùy chọn `line_id`, `granularity`, lịch. |
| `POST /api/monitoring/rules` | `name`, `plant_id`, `metric`, `operator`, `threshold`; tùy chọn `severity`, `line_id`, `product`, `enabled`. |
| `PATCH /api/monitoring/datasets/{dataset_id}/schedule` | `interval` từ 1–52, `unit` là hours/days/weeks, `enabled`. |
| `POST /api/monitoring/datasets/{dataset_id}/evaluate` | Path `dataset_id`; không cần body. |
| `GET /api/monitoring/alerts` | Query tùy chọn `status`, `alert_type`, `plant_id`, `limit`. |
| `PATCH /api/monitoring/alerts/{alert_id}` | `status`/`note`/`feedback`; nếu `status=snoozed`, bắt buộc `snoozed_until` ISO datetime có timezone trong tương lai. |
| `GET /api/monitoring/alerts/{alert_id}/history` | Path `alert_id`; không có body. |
| `GET /api/monitoring/notifications`, `/notifications/channels` | Không có body; xem thông báo/kênh của user hiện tại. |
| `PATCH /api/monitoring/notifications/preferences` | JSON `{"enabled":false}` để tắt email cho tài khoản test. |
| `POST /api/monitoring/notifications/{notification_id}/read` | Path `notification_id`; không có body. |
| `GET /api/monitoring/dashboard` | Query `days` (mặc định 30). |

Các API quản lý user và ACL (admin):

| Endpoint | Request |
| --- | --- |
| `GET /api/monitoring/users` | Query tùy chọn `plant_id`. |
| `POST /api/monitoring/users` | JSON `email`, `password`, `display_name`; `role` là `operator` hoặc `viewer` (mặc định operator). |
| `PATCH /api/monitoring/users/{user_id}` | JSON `role` (`admin`/`operator`/`viewer`), `is_active` tùy chọn. |
| `PUT /api/monitoring/users/{user_id}/plants` | JSON `{"plant_ids":[1,2]}`. Dùng `[]` để gỡ mọi Plant. |
| `PUT /api/monitoring/users/{user_id}/organization-scope` | JSON `factory_ids`, `department_ids`, `plant_ids` (các mảng ID). |
| `GET /api/monitoring/users/{user_id}/plants`, `/organization-scope` | Path `user_id`; không có body. |
| `PATCH /api/monitoring/plants/{plant_id}` | Trường tùy chọn `name`, `timezone`, `factory_id`, `department_id`. |
| `PATCH /api/monitoring/lines/{line_id}` | JSON `{"name":"Line A Updated"}`. |
| `DELETE /api/monitoring/plants/{plant_id}`, `/lines/{line_id}` | Path ID; xóa dữ liệu test có thể ảnh hưởng resource liên quan. |
| `DELETE /api/monitoring/datasets/{dataset_id}` | Path `dataset_id`; xóa snapshot test. |
| `PATCH /api/monitoring/rules/{rule_id}` | Cùng schema đầy đủ như `POST /rules`: `name`, `plant_id`, `metric`, `operator`, `threshold`; các trường tùy chọn theo bảng trên. |
| `DELETE /api/monitoring/rules/{rule_id}` | Path `rule_id`; xóa rule test. |
| `PATCH /api/monitoring/datasets/{dataset_id}/schedule` | Body `interval`, `unit`, `enabled`; thay đổi lịch test. |
| `GET /api/monitoring/auth/sessions` | Bearer token; xem sessions của tài khoản hiện tại. |
| `DELETE /api/monitoring/auth/sessions/{session_id}` | Path `session_id`; thu hồi session test. |

Ví dụ dataset:

```json
{
  "name": "Swagger snapshot",
  "plant_id": 1,
  "line_id": 1,
  "granularity": "day",
  "data_rows": [
    {"Date": "2026-11-01", "Production": 100, "Defects": 10},
    {"Date": "2026-11-02", "Production": 120, "Defects": 3}
  ]
}
```

Ví dụ rule để sinh alert khi defect rate vượt 5:

```json
{
  "name": "Swagger defect threshold",
  "plant_id": 1,
  "metric": "defect_rate",
  "operator": "gt",
  "threshold": 5,
  "severity": "high",
  "enabled": true
}
```

Thử chuyển alert:

```json
{
  "status": "snoozed",
  "snoozed_until": "2099-10-01T10:00:00+00:00",
  "note": "Swagger test"
}
```

Giá trị `metric` hợp lệ: `production`, `defects`, `defect_rate`, `downtime`.
`operator`: `gt`, `gte`, `lt`, `lte`. Alert status: `open`,
`acknowledged`, `investigating`, `snoozed`, `resolved`, `closed`.

## 6. Enterprise integrations, improvements và reports

### Integrations

- `GET /api/integrations/registry` và `/enterprise/registry`: không nhập body;
  xem connector/source types.
- `POST /api/integrations/preview`: form `file`; xem preview/mapping, chưa
  đồng nghĩa có connector trực tiếp tới ERP/MES/SCADA.
- `POST /api/integrations/enterprise/preview`: form `file`, `plant_id`,
  `source_system` (`erp`, `mes`, `scada`, `plc`, `cmms`, `monitoring`,
  `hardware_management`).
- `POST /api/integrations/connectors`: JSON gồm `name`, `plant_id`,
  `column_mapping` (ít nhất hai ánh xạ); `normalization` tùy chọn.
- `GET /api/integrations/connectors`: query tùy chọn `plant_id`.
- `PATCH /api/integrations/connectors/{connector_id}`: điền các trường cần
  đổi như `name`, `line_id`, `column_mapping`, `normalization`, `enabled`.
- `POST /api/integrations/connectors/{connector_id}/sync`: form `file`,
  `granularity` (`day`/`week`/`month`), `schedule_interval` 1–52,
  `schedule_unit` (`hours`/`days`/`weeks`).
- `GET /api/integrations/sync-runs`: query tùy chọn `connector_id`,
  `page=1`, `page_size=20`; `/sync-runs/{sync_id}` nhận path ID.

Ví dụ connector:

```json
{
  "name": "Swagger CSV connector",
  "plant_id": 1,
  "column_mapping": {
    "Work Date": "Date",
    "Good Qty": "Production",
    "Reject Qty": "Defects",
    "Stop Seconds": "Downtime",
    "Machine Code": "Machine"
  },
  "normalization": {
    "date_timezone": "Asia/Ho_Chi_Minh",
    "downtime_unit": "seconds"
  }
}
```

### Continuous Improvement

- `POST /api/improvements`: bắt buộc `plant_id`, `problem`, `baseline`.
- Mỗi giá trị trong `baseline` cần `value`, `sample_count`; có thể có
  `standard_deviation`.
- `PATCH /api/improvements/{case_id}` cập nhật `root_cause`, `action`,
  `action_priority`, `expected_impact`, `verification_plan` hoặc thông tin
  đo sau can thiệp.

Ví dụ:

```json
{
  "plant_id": 1,
  "problem": "Tỷ lệ lỗi tăng trên Line A",
  "baseline": {
    "defect_rate": {"value": 4.2, "sample_count": 30, "standard_deviation": 0.8}
  },
  "action_priority": "high",
  "verification_plan": "So sánh defect_rate trong 7 ngày sau hành động"
}
```

### Governed Reports

- `POST /api/reports`: `title`, `organization_id`, `content`,
  `source_data` bắt buộc; mỗi `source_data` cần
  `analysis_history_id`. Thêm factory/department/plant nếu phù hợp.
- `POST /api/reports/{report_id}/versions`: `title`, `content`,
  `source_data`.
- `/submit`, `/publish`: không có body; đổi trạng thái workflow.
- `/review`: body `{"decision":"approved","reason":"Đã kiểm tra"}` hoặc
  `{"decision":"rejected","reason":"Cần bổ sung bằng chứng"}`.
- `GET /api/reports/{report_id}/export`: path ID; query `format=pdf|xlsx`,
  `version` tùy chọn. Cần quyền và trạng thái workflow phù hợp.
- `GET /api/reports/export-settings`: không có body.
- `PUT /api/reports/export-settings`: JSON
  `{"direct_export_enabled":false}`; thay đổi cấu hình nên chỉ thử bằng admin
  trên môi trường riêng.

## 7. Các thao tác không có body

Trong mỗi group của Swagger, các GET/list thường nhận query filters hoặc
pagination; nhập chúng ở **Parameters**, không ở **Request body**. Ví dụ:

- Hardware jobs: `page`, `page_size`.
- History: `page`, `page_size`, `analysis_type`.
- Improvement list: `status`, `page`, `page_size`.
- Integration connector list: `plant_id`.
- Enterprise overview và monitoring dashboard: `days`.
- Ops: admin token; không có request body.

Endpoint PATCH/DELETE/POST trạng thái vẫn có thể làm thay đổi dữ liệu dù
không có body. Dùng ID vừa tạo trong database test.

## 8. Dùng fixture trong backend/test_data để thử Swagger

Chỉ chạy các request ghi dữ liệu trên backend local/staging có database test.
Các file dưới đây nằm trong `backend/test_data/` của repository; chọn file
trực tiếp trong **Try it out** của Swagger, không dán nội dung CSV vào JSON.

| Fixture | Endpoint Swagger | Dữ liệu và mục đích |
| --- | --- | --- |
| [`phase2_universal_csv_test.csv`](../backend/test_data/phase2_universal_csv_test.csv) | `POST /api/hardware/analyze` | CSV dấu `;`, 6 dòng sensor CPU/GPU/memory/fan và metadata host. Dùng để kiểm tra profiling, semantic mapping, đơn vị và evidence. |
| [`m14_multifile_events.csv`](../backend/test_data/m14_multifile_events.csv) | `POST /api/hardware/analyze` hoặc `POST /api/hardware/analyze-multiple` | 5 event; có `event_id` lặp, `device_id` thiếu và timestamp sai định dạng có chủ đích. Dùng để xem quality findings và giữ nguyên bằng chứng dữ liệu lỗi. |
| [`material_intelligence_test.csv`](../backend/test_data/material_intelligence_test.csv) | `POST /api/material-intelligence/analyze` | 15 dòng, 3 vật liệu/nhà cung cấp/sản phẩm, 15 lô và nhiều đơn vị. File dùng dấu `;`; giữ `include_ai=false` để kết quả deterministic. |
| [`predictive_intelligence_test.csv`](../backend/test_data/predictive_intelligence_test.csv) | `POST /api/predictive-intelligence/analyze` | 90 dòng trong 45 ngày, 2 line/machine, có trạng thái lỗi và breakdown. Thử `horizon=7`; đơn vị trong fixture là phút và unit. |
| [`quality_intelligence_test.csv`](../backend/test_data/quality_intelligence_test.csv) | `POST /api/quality/analyze` | 40 dòng/20 subgroup đo lường; 32 ô `Defect_Type` trống là missingness có chủ đích. Giữ `include_ai=false`. |
| [`root_cause_intelligence_test.csv`](../backend/test_data/root_cause_intelligence_test.csv) | `POST /api/root-cause/analyze` | 40 quan sát có product, line, shift, machine, process, operator, material và lot; dùng một file và đặt problem statement. Giữ `include_ai=false`; correlation chỉ là association, không chứng minh nguyên nhân. |

### Thao tác upload file

1. Mở `http://127.0.0.1:8000/docs`, đăng nhập/authorize theo mục 1.
2. Tìm endpoint ở bảng trên, bấm **Try it out**.
3. Với endpoint hardware, dùng tài khoản `admin` hoặc `operator`. Chọn file ở
   field `file`; không đổi sang JSON.
4. Với endpoint cần thêm form field, điền như sau:

| Endpoint | Giá trị gợi ý |
| --- | --- |
| `/api/hardware/analyze` | `custom_prompt` để trống ở lượt đầu. Lượt sau có thể nhập `Chỉ phân tích nhiệt độ GPU`. |
| `/api/hardware/analyze-multiple` | Chọn `phase2_universal_csv_test.csv` và `m14_multifile_events.csv` trong field `files`; upload đúng hai file. Đây là hai định dạng/miền hardware khác nhau; kỳ vọng hệ thống giữ phân tích riêng và không tự join nếu không có khóa được xác minh. |
| `/api/material-intelligence/analyze` | `include_ai=false`; không cần `column_mapping` với header fixture hiện tại. |
| `/api/predictive-intelligence/analyze` | `horizon=7`, `source_timezone=UTC`, `downtime_unit=minutes`, `production_unit=unit`. |
| `/api/quality/analyze` | `include_ai=false`; để trống `column_mapping` ở lượt đầu để thử auto-mapping. |
| `/api/root-cause/analyze` | `problem_statement=Why is defect rate elevated?`, `include_ai=false`; upload fixture tại field `file`. |

### Ví dụ nhập liệu theo từng fixture

Các đoạn CSV dưới đây chỉ minh họa dữ liệu trong file. Để giữ đúng encoding,
dấu phân cách và toàn bộ số dòng của test, hãy chọn **file đầy đủ** ở nút
**Choose File** trong Swagger; chỉ dùng đoạn trích nếu muốn tự tạo file nhỏ.
Ví dụ đường dẫn local là
`D:\AIpicture\backend\test_data\phase2_universal_csv_test.csv`; không nhập
đường dẫn này vào ô upload.

#### 1. `phase2_universal_csv_test.csv` — Hardware analysis

Trong `POST /api/hardware/analyze`:

```text
file (Choose File): backend/test_data/phase2_universal_csv_test.csv
custom_prompt: (để trống)
```

Đầu file có metadata và header phân cách bằng dấu `;`:

```csv
# HWiNFO-like hardware export
# Host=LAB-WS-01;Collected=2026-11-30T10:00:00
Sensor;Value;Unit;Device
CPU Package Temperature;87;deg C;Intel Core i7-13700K
CPU Core Voltage;1.31;V;Intel Core i7-13700K
GPU Temperature;73;C;NVIDIA RTX 4070
GPU Memory Used;8.4;GiB;NVIDIA RTX 4070
Memory Clock;2800;MHz;DDR5
Fan Speed;1450;RPM;CPU Fan
```

Kỳ vọng: 6 dòng sensor; raw value, đơn vị, device và nguồn vẫn có thể truy
vết trong kết quả profiling/telemetry.

#### 2. `m14_multifile_events.csv` — Event telemetry và multi-file

Trong `POST /api/hardware/analyze` chọn file này một mình để xem profiling;
hoặc trong `POST /api/hardware/analyze-multiple`, thêm **cả file này và**
`phase2_universal_csv_test.csv` vào field `files`.

```text
file (Choose File): backend/test_data/m14_multifile_events.csv
custom_prompt: (để trống nếu endpoint hiển thị field này)
```

Một số dòng có chủ ý chứa bất thường:

```csv
event_id,device_id,event_timestamp,event_type,metric_name,metric_value,metric_unit,severity
EVT-010,HW-001,2026-11-10T10:00:00Z,measurement,cpu_temperature,78,Cel,medium
EVT-012,HW-002,2026-11-10T10:02:00Z,maintenance_note,note_code,CABLE_CHECK,,low
EVT-012,HW-002,2026-11-10T10:03:00Z,maintenance_note,note_code,CABLE_CHECK_DUPLICATE,,low
EVT-014,,2026-11-10T10:04:00Z,unassigned_event,fan_speed_rpm,1300,RPM,unknown
EVT-015,HW-003,NOT_A_TIMESTAMP,timestamp_error,gpu_temperature,85,Cel,high
```

Kỳ vọng: duplicate `event_id`, thiếu `device_id` và timestamp sai được giữ
thành evidence/finding; không coi `CABLE_CHECK` là số đo. Khi thử multi-file,
hệ thống phân tích từng file riêng và không tự join hay nối dòng. Ở endpoint
multi-file, chọn cả fixture này và
`backend/test_data/phase2_universal_csv_test.csv` trong field `files`.

#### 3. `material_intelligence_test.csv` — Material intelligence

Trong `POST /api/material-intelligence/analyze`:

```text
file (Choose File): backend/test_data/material_intelligence_test.csv
include_ai: false
column_mapping: (để trống)
```

Ví dụ header và 2 dòng đầu (delimiter là dấu `;`):

```csv
Date;Product;Production;Material;Material Type;Material Lot;Supplier;Process;Material Unit;Planned Consumption;Actual Consumption;Material Stock;Material Loss;Scrap Material;Material Unit Cost;Material Cost;Currency;Defects;Inspected Quantity;Defective Units
2026-01-05;Product A;1000;Steel;Metal;ST-001;Supplier Alpha;Cutting;kg;120;130;500;8;5;2.5;325;USD;8;1000;8
2026-01-12;Product A;1100;Steel;Metal;ST-002;Supplier Alpha;Cutting;kg;132;140;480;10;6;2.5;350;USD;12;1100;12
```

Kỳ vọng: đủ 15 lô và 3 vật liệu/nhà cung cấp/sản phẩm. Một số vật liệu dùng
đơn vị khác nhau; tổng tiêu thụ không được cộng chéo đơn vị.

#### 4. `predictive_intelligence_test.csv` — Predictive intelligence

Trong `POST /api/predictive-intelligence/analyze`:

```text
file (Choose File): backend/test_data/predictive_intelligence_test.csv
horizon: 7
source_timezone: UTC
downtime_unit: minutes
production_unit: unit
```

Ví dụ hai dòng đầu; CSV có quote và delimiter dấu `;`:

```csv
"Date";"Product";"Production";"Planned_Production";"Line";"Shift";"Machine";"Machine_Status";"Downtime_Type";"Downtime_Planned";"Downtime";"Available_Time";"Operating_Time";"Defects";"Inspected_Quantity";"Defective_Units";"Material";"Material_Type";"Material_Lot";"Material_Unit";"Actual_Consumption";"Planned_Consumption";"Material_Stock";"Process"
"2026-01-01";"Product-A";"492";"500";"LINE-01";"Day";"M-01";"Running";"Routine";"Yes";"12";"480";"468";"4";"492";"4";"Steel";"Metal";"ST-001";"kg";"3";"2.85";"187";"Cutting"
"2026-01-01";"Product-A";"468";"500";"LINE-02";"Day";"M-02";"Running";"Routine";"Yes";"12";"480";"468";"4";"468";"4";"Plastic";"Polymer";"PL-001";"kg";"2.1";"1.995";"148";"Molding"
```

Kỳ vọng với **file đầy đủ**: 90 dòng trên 45 ngày; forecast tối đa 7 ngày
theo horizon. Kết quả là baseline thống kê, không phải lời khẳng định sự cố sẽ
xảy ra.

#### 5. `quality_intelligence_test.csv` — Quality analysis

Trong `POST /api/quality/analyze`:

```text
file (Choose File): backend/test_data/quality_intelligence_test.csv
include_ai: false
column_mapping: (để trống)
```

Ví dụ hai phép đo thuộc cùng subgroup; ô `Defect_Type` trống là null có chủ
đích, không thay bằng `0`:

```csv
"Date","Product","Line","Shift","Process","Inspected_Quantity","Defective_Units","Defects","Defect_Type","First_Pass_Inspected","First_Pass_Passed","Reworked_Units","Scrapped_Units","Subgroup_ID","Measurement_Characteristic","Measurement_Value","Lower_Spec_Limit","Upper_Spec_Limit"
"2026-10-01","Product-A","Line-01","Morning","Assembly","50","1","1","Surface Scratch","50","49","1","0","SG001","Diameter","9.98","9.5","10.5"
"2026-10-01","Product-A","Line-01","Morning","Assembly","50","0","0","","50","50","0","0","SG001","Diameter","10.02","9.5","10.5"
```

Kỳ vọng: 40 dòng/20 subgroup; tổng mẫu số, defect rate, subgroup chart phải
dựa trên dữ liệu có sẵn; không tự điền defect type thiếu.

#### 6. `root_cause_intelligence_test.csv` — Root cause analysis

Trong `POST /api/root-cause/analyze`:

```text
file (Choose File): backend/test_data/root_cause_intelligence_test.csv
problem_statement: Why is defect rate elevated?
include_ai: false
group_dimensions: (để trống để dùng mặc định)
```

Ví dụ dữ liệu giữ các chiều product, line, machine, process, operator và lot:

```csv
"Date","Product","Production","Planned Production","Defects","Inspected Quantity","Defective Units","Downtime","Cycle Time","Waiting Time","Line","Shift","Machine","Process","Operator","Material","Material Lot","Defect Type"
"2026-10-01","Product-A","99","110","1","100","1","9","27","3","L-01","Day","M-01","Cutting","OP-01","MAT-A","LOT-01","Surface"
"2026-10-02","Product-A","98","110","1","100","1","13","29","4","L-01","Night","M-01","Cutting","OP-01","MAT-A","LOT-02","Surface"
```

Kỳ vọng: phân tích associations có evidence và ghi rõ giới hạn; không xem
tương quan hoặc xếp hạng yếu tố là quan hệ nhân quả đã được chứng minh.

#### 7. Dùng một event làm JSON cho Hardware Telemetry API

`m14_multifile_events.csv` không upload trực tiếp vào endpoint records. Có thể
dùng dòng `EVT-010` làm nguồn nhập thử: tạo dataset theo ví dụ mục 3, rồi
gọi `POST /api/hardware/telemetry/datasets/{dataset_id}/records` với body:

```json
{
  "records": [
    {
      "device_id": "HW-001",
      "metric": "cpu_temperature",
      "value": 78,
      "unit": "Cel",
      "observed_at": "2026-11-10T10:00:00Z",
      "source": "m14_multifile_events.csv",
      "quality_status": "valid",
      "metadata": {
        "event_id": "EVT-010",
        "severity": "medium"
      }
    }
  ]
}
```

Ở API này `event_id` nằm trong metadata; khóa duplicate là bộ
`device_id`/`metric`/`observed_at`, không phải `event_id` riêng lẻ.

#### 8. Dùng case trong `analysis_routing_ground_truth.json`

JSON này là ground truth, không upload trực tiếp. Để thử case CPU đầu tiên,
tạo file CSV `cpu_inventory.csv` với nội dung:

```csv
Device ID,CPU Model,CPU Cores,CPU Threads
HW-01,Intel Xeon W5-2455X,12,24
```

Upload file vừa tạo vào `POST /api/hardware/analyze`, để `custom_prompt` trống.
Kỳ vọng `analysis_routing.selected_analyzer_ids` có `cpu`. Muốn thử prompt chỉ
định GPU, tạo CSV có `Device ID,GPU Model,GPU Temperature C` và một dòng giá
trị GPU, rồi nhập `Only analyze GPU temperature`; kỳ vọng route GPU và thermal
nếu các prerequisite trong file được đáp ứng.

Sau khi chạy, đọc đúng response thay vì chỉ dựa vào HTTP status. Với hardware,
kiểm tra `file_profile`, `analysis_routing`, `hardware_profile`,
`recognized_sensors`, `telemetry`, `evidence` và `analysis_contract`.
Với production/quality/predictive/root-cause, kiểm tra `data_quality`,
`analysis_history_id`, các KPI và trạng thái `insufficient_data` nếu dữ liệu
không đáp ứng prerequisite. Không diễn giải `insufficient_data` thành lỗi
server.

### Fixture nào không upload trực tiếp

- [`hardware_intelligence_benchmark.json`](../backend/test_data/hardware_intelligence_benchmark.json)
  là bộ ground truth cho test tự động; upload file này không chạy benchmark.
  Hãy upload CSV sensor tương ứng ở trên. Ví dụ trong case đầu, sensor
  `CPU Package Temperature` có `value_raw=87`, `unit_raw=deg C` và
  `canonical_metric=cpu.temperature`; dùng các giá trị này để đối chiếu
  response của `/api/hardware/analyze`.
- [`hardware_qa_report.json`](../backend/test_data/hardware_qa_report.json)
  là kết quả evaluator đã tạo, không phải dữ liệu đầu vào. Sau khi chạy test
  tự động, các trường `case_count`, `passed_case_count`,
  `failed_case_ids` cho biết kết quả; `target_status=not_certified` có nghĩa
  số case regression nhỏ chưa đủ để chứng nhận độ chính xác. Chạy
  `cd D:\AIpicture\backend; .\venv\Scripts\python.exe -m scripts.run_hardware_qa`
  để tạo lại report.
- [`analysis_routing_ground_truth.json`](../knowledge_base/evaluations/analysis_routing_ground_truth.json)
  chứa các case inline để test router; không phải fixture upload.
- Workbook đa sheet M14 trong một số test được tạo trong bộ nhớ khi pytest
  chạy, không có file XLSX tương ứng trong `backend/test_data/`. Để kiểm tra
  workbook qua Swagger, dùng một workbook test riêng đã được kiểm duyệt; không
  nhầm file ground truth JSON với workbook.
- `m14_multifile_events.csv` có thể upload vào `/api/hardware/analyze` hoặc
  `/api/hardware/analyze-multiple`, nhưng không phải schema ingest trực tiếp
  của `/api/hardware/telemetry/datasets/{dataset_id}/records`. Telemetry API
  nhận JSON `{"records":[...]}`; hãy dùng ví dụ ingest ở mục 3, không upload
  CSV này vào endpoint JSON.

## 9. Tạo báo cáo JSON rút gọn từ response

Quy trình này áp dụng chung cho response JSON của các endpoint phân tích:

1. Trong Swagger, chạy endpoint cần kiểm thử và lưu phần **Response body**
   thành file JSON, ví dụ `D:\AIpicture\analysis_result.json`. Không lưu
   access token, request headers hoặc thông tin đăng nhập vào file.
2. Chạy script từ thư mục backend:

```powershell
cd D:\AIpicture\backend
.\venv\Scripts\python.exe scripts\summarize_analysis_response.py `
  D:\AIpicture\analysis_result.json `
  --output D:\AIpicture\analysis_compact.json
```

3. Gửi nội dung `analysis_compact.json` để đánh giá kết quả. Script chỉ đọc
   response đã lưu; không gọi API hoặc chạy lại phân tích.

Không truyền tham số thì script đọc `analysis_result.json` và tạo
`analysis_compact.json` trong thư mục hiện tại. Báo cáo giữ gọn các trường
chính, mọi quyết định routing, trạng thái từng execution node, sensor,
chất lượng dữ liệu, domain summaries, warnings và số liệu evidence
traceability. Các mảng nhận cả dạng JSON list lẫn dạng object có khóa `items`.
Trường không có trong response được để trống hoặc bỏ qua theo cấu trúc mục
đó; vì vậy response gốc vẫn cần được giữ để đối chiếu evidence chi tiết.

Ví dụ báo cáo:

```json
{
  "analysis_type": "hardware_analysis",
  "title": "Hardware analysis",
  "summary": "Analysis complete.",
  "ai_status": "not_configured",
  "analysis_history_id": "history-id",
  "dataset_domains": ["cpu_processor", "power_thermal"],
  "sensors": [
    {
      "sensor_raw": "CPU Package Temperature",
      "sensor_id": "cpu_package_temperature",
      "unit": "Cel",
      "category": "cpu_processor"
    }
  ],
  "data_quality": {
    "status": "passed",
    "row_count": 6,
    "completeness": "passed",
    "validity": "passed",
    "consistency": "passed",
    "uniqueness": "passed",
    "temporal_integrity": "not_evaluated"
  },
  "domains": {
    "cpu": {"summary": "Three CPU readings."}
  },
  "routing": {
    "status": "completed",
    "selected": ["cpu"],
    "decisions": []
  },
  "execution": [],
  "warnings": [],
  "evidence_traceability": {
    "status": "available",
    "reference_count": 12,
    "total_evidence_count": 12
  }
}
```

Script nằm tại [`summarize_analysis_response.py`](../backend/scripts/summarize_analysis_response.py).
Nếu file đầu vào không đọc được hoặc JSON không hợp lệ, script báo lỗi ra
terminal và thoát với mã lỗi thay vì tạo báo cáo giả.

## 10. Kiểm tra response và lỗi

- `200`/`201`: đọc response, copy ID trả về cho bước tiếp theo.
- `401`: chưa authorize hoặc token hết hạn.
- `403`: role hoặc Plant scope không đủ.
- `404`: ID sai hoặc tài nguyên bị ẩn do ACL.
- `409`: trạng thái không cho phép chuyển tiếp.
- `413`: file vượt giới hạn.
- `422`: thiếu trường bắt buộc, sai enum, JSON mapping không hợp lệ hoặc sai
  ngày/đơn vị.
- `429`: rate limit hoặc giới hạn hàng đợi.

Lưu `X-Request-ID` khi gặp 500; không gửi token, mật khẩu, API key hoặc file
nhạy cảm trong log hỗ trợ. Chi tiết request models và toàn bộ endpoint hiện
hành luôn nằm trong Swagger local `/docs` hoặc OpenAPI JSON của đúng phiên bản.

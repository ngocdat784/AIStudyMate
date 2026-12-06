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

## 8. Kiểm tra response và lỗi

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

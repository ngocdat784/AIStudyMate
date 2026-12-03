import Link from "next/link";

const workflows = [
  {
    title: "Phân tích phần cứng",
    description:
      "Tải một tệp để xem phân loại, chất lượng dữ liệu, kết quả analyzer và bằng chứng nguồn.",
    href: "/",
    action: "Mở phân tích",
  },
  {
    title: "Lịch sử phân tích",
    description:
      "Tìm lại kết quả đã lưu, mở chi tiết và kiểm tra nguồn gốc của lần chạy.",
    href: "/history",
    action: "Mở lịch sử",
  },
  {
    title: "Giám sát và cảnh báo",
    description:
      "Quản lý snapshot, lịch đánh giá, quy tắc và vòng đời cảnh báo theo phạm vi được cấp.",
    href: "/monitoring",
    action: "Mở giám sát",
  },
  {
    title: "Tích hợp tệp dữ liệu",
    description:
      "Xem registry, preview CSV/XLSX, ánh xạ cột và theo dõi các lần đồng bộ.",
    href: "/integrations",
    action: "Mở tích hợp",
  },
  {
    title: "Báo cáo",
    description:
      "Tạo báo cáo có nguồn phân tích, quản lý phiên bản và quy trình duyệt/phát hành.",
    href: "/reports",
    action: "Mở báo cáo",
  },
  {
    title: "Tổng quan",
    description:
      "Xem kết quả phân tích gần đây, xu hướng và các công việc cần theo dõi.",
    href: "/dashboard",
    action: "Mở tổng quan",
  },
];

export default function HelpPage() {
  return (
    <main className="help-page">
      <div className="help-content">
        <header className="help-header">
          <span className="executive-eyebrow">HARDWAREAI · HƯỚNG DẪN</span>
          <h1>Trợ giúp và hướng dẫn sử dụng</h1>
          <p>
            Bắt đầu từ tệp dữ liệu bạn có. Kết quả phân tích phụ thuộc vào
            chất lượng, định dạng và bằng chứng trong nguồn.
          </p>
        </header>

        <section className="help-card" aria-labelledby="help-start-title">
          <h2 id="help-start-title">Bắt đầu trong 4 bước</h2>
          <ol className="help-steps">
            <li>
              <strong>Đăng nhập</strong> tại trang{" "}
              <Link href="/monitoring">Giám sát</Link> bằng tài khoản do quản
              trị viên cấp. Người đăng ký mới có quyền viewer mặc định.
            </li>
            <li>
              <strong>Chọn đúng loại phân tích</strong>: phần cứng ở trang chính;
              sản xuất, chất lượng, nguyên nhân và dự báo có trang riêng trong
              menu Phân tích.
            </li>
            <li>
              <strong>Tải tệp phù hợp</strong>, kiểm tra cột, đơn vị và khoảng
              thời gian trước khi gửi. Không tải dữ liệu nhạy cảm nếu chưa được
              tổ chức cho phép.
            </li>
            <li>
              <strong>Đọc bằng chứng và giới hạn</strong> cùng với kết luận;
              lưu mã lịch sử để xem lại hoặc lập báo cáo.
            </li>
          </ol>
        </section>

        <section className="help-workflows" aria-labelledby="help-workflows-title">
          <h2 id="help-workflows-title">Các khu vực trong ứng dụng</h2>
          <div className="help-workflow-grid">
            {workflows.map((workflow) => (
              <article className="help-card help-workflow" key={workflow.href}>
                <h3>{workflow.title}</h3>
                <p>{workflow.description}</p>
                <Link href={workflow.href}>{workflow.action}</Link>
              </article>
            ))}
          </div>
        </section>

        <section className="help-card" aria-labelledby="help-evidence-title">
          <h2 id="help-evidence-title">Cách đọc kết quả AI</h2>
          <ul>
            <li>
              <strong>Dữ liệu quan sát được:</strong> giá trị, đơn vị, nguồn và
              dòng/cột có thể truy về tệp đầu vào.
            </li>
            <li>
              <strong>Phân tích xác định:</strong> phép tính và kiểm tra quy tắc
              được tính từ dữ liệu; không phải kết luận của mô hình ngôn ngữ.
            </li>
            <li>
              <strong>Giả thuyết:</strong> gợi ý nguyên nhân cần kiểm tra thêm,
              không khẳng định quan hệ nhân quả.
            </li>
            <li>
              <strong>Thiếu hoặc mâu thuẫn dữ liệu:</strong> xem cảnh báo/giới
              hạn; không điền giá trị còn thiếu bằng suy đoán.
            </li>
          </ul>
          <p>
            Một ảnh chụp dữ liệu đơn lẻ không đủ để xác nhận bottleneck, hỏng
            hóc hoặc thermal throttling. Đối chiếu timestamp, thiết bị và nhiều
            quan sát trước khi hành động.
          </p>
        </section>

        <section className="help-card" aria-labelledby="help-permissions-title">
          <h2 id="help-permissions-title">Tài khoản và quyền truy cập</h2>
          <p>
            Vai trò <strong>viewer</strong> dùng các màn hình đọc được cấp quyền;
            <strong> operator</strong> có thể chạy phân tích và cập nhật nghiệp
            vụ trong phạm vi được cấp; <strong>admin</strong> quản lý tài khoản,
            phạm vi tổ chức và cấu hình quản trị. Một số trang/API yêu cầu quyền
            admin hoặc operator và Plant access cụ thể.
          </p>
          <p>
            Nếu bị từ chối truy cập, hãy kiểm tra vai trò và phạm vi Plant với
            quản trị viên. Không chia sẻ API token hoặc mật khẩu qua báo cáo hỗ
            trợ.
          </p>
        </section>

        <nav className="help-reference-links" aria-label="Tài liệu tham khảo">
          <a
            href="https://github.com/ngocdat784/AIStudyMate/tree/main/docs"
            target="_blank"
            rel="noreferrer"
          >
            Bộ tài liệu kỹ thuật
          </a>
          <a
            href="https://aistudymate-production.up.railway.app/docs"
            target="_blank"
            rel="noreferrer"
          >
            Swagger API
          </a>
        </nav>
      </div>
    </main>
  );
}

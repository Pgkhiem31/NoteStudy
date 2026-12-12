# Deploy NoteStudy trên máy cá nhân bằng Cloudflare Tunnel

Hướng dẫn này đưa NoteStudy đang chạy trên máy Windows ra Internet qua HTTPS. Không cần mở port trên router, không cần IP tĩnh và không cần Docker. Ứng dụng vẫn chỉ nghe ở `127.0.0.1`; `cloudflared` kết nối ra ngoài tới Cloudflare và chuyển yêu cầu về máy.

```
Trình duyệt ──HTTPS──▶ Cloudflare ──tunnel──▶ cloudflared (máy bạn) ──HTTP──▶ 127.0.0.1:8000 (FastAPI + giao diện)
                                                                              └──▶ 127.0.0.1:11434 (Ollama, không công khai)
```

## Cần chuẩn bị

- Tài khoản Cloudflare (gói Free là đủ).
- Một tên miền đã chuyển nameserver về Cloudflare. Ví dụ bên dưới dùng `notestudy.example.com`, hãy thay bằng tên miền của bạn.
- NoteStudy đã chạy được trên máy theo [README.md](README.md): có `.venv`, `.env` và Supabase đã cài schema theo [SUPABASE.md](SUPABASE.md).

## 1. Build giao diện

FastAPI phục vụ giao diện từ `frontend/dist`. Build lại mỗi khi sửa frontend:

```powershell
npm --prefix frontend ci
```

```powershell
npm --prefix frontend run build
```

## 2. Chạy backend

Giữ `--host 127.0.0.1` để cổng 8000 không lộ ra mạng LAN. Giữ một worker vì lập chỉ mục tài liệu chạy nền trong tiến trình.

```powershell
.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Mở `http://127.0.0.1:8000/` để chắc chắn ứng dụng chạy trước khi tạo tunnel.

Ollama (nếu dùng) chạy như bình thường với `OLLAMA_HOST=127.0.0.1:11434`. Không tạo public hostname cho cổng 11434.

## 3. Cài cloudflared

```powershell
winget install --id Cloudflare.cloudflared
```

Mở terminal mới rồi kiểm tra:

```powershell
cloudflared --version
```

## 4. Tạo tunnel trên dashboard Cloudflare

Cách này lưu cấu hình trên Cloudflare và cài `cloudflared` thành Windows service tự chạy khi khởi động máy.

1. Vào **Cloudflare dashboard → Zero Trust → Networks → Tunnels → Create a tunnel**.
2. Chọn **Cloudflared**, đặt tên `notestudy`.
3. Ở bước cài connector, chọn **Windows**. Dashboard hiện lệnh dạng:

   ```powershell
   cloudflared.exe service install <TOKEN>
   ```

   Chạy lệnh đó trong PowerShell **Run as administrator**. Token là bí mật: không đưa vào git, `.env.example` hay ảnh chụp màn hình.
4. Đợi connector báo **Healthy**, rồi sang bước **Public Hostname** (hoặc tab **Published application routes** tùy phiên bản dashboard):
   - **Subdomain:** `notestudy`, **Domain:** `example.com`
   - **Service type:** `HTTP`, **URL:** `127.0.0.1:8000`
5. Lưu. Cloudflare tự tạo bản ghi DNS và chứng chỉ HTTPS.

Mở `https://notestudy.example.com/`. Trang đăng nhập NoteStudy phải hiện ra.

> Tên mục trong dashboard Zero Trust thỉnh thoảng thay đổi. Nếu không thấy đúng tên, tìm mục **Tunnels** trong phần **Networks**.

### Kiểm tra HTTPS phía ứng dụng

`api/app.py` chặn yêu cầu ghi (POST, PATCH, PUT, DELETE) có header `Origin` khác `request.base_url`, và Gmail OAuth so `redirect_uri` với cùng giá trị này. `cloudflared` gửi `X-Forwarded-Proto: https` từ `127.0.0.1`, và uvicorn mặc định tin header này từ `127.0.0.1`, nên `base_url` sẽ là `https://notestudy.example.com/`.

Thử tạo một NoteStudy mới sau khi đăng nhập. Nếu bị lỗi 403 khi tạo hoặc xóa, khởi động uvicorn với cờ rõ ràng:

```powershell
.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips 127.0.0.1
```

## 5. Cập nhật URL ở Supabase và Google

**Supabase → Authentication → URL Configuration**

- **Site URL:** `https://notestudy.example.com/`
- **Redirect URLs:** thêm `https://notestudy.example.com/`. Giữ các URL `127.0.0.1` nếu vẫn phát triển trên máy.

**Google Cloud Console** (đăng nhập Google và Hộp thư học tập)

- OAuth client của Supabase Google provider: thêm `https://notestudy.example.com` vào **Authorized JavaScript origins**.
- OAuth client của Gmail: thêm `https://notestudy.example.com` vào **Authorized redirect URIs** (không có `/` ở cuối).
- Ứng dụng Gmail ở chế độ **Testing** chỉ cho tối đa 100 test user đã khai báo đăng nhập.

## 6. Tự khởi động khi bật máy

`cloudflared` đã là service sau bước 4. Backend và Ollama cần tự chạy:

1. Tạo `start-notestudy.ps1` ở thư mục gốc dự án:

   ```powershell
   Set-Location 'H:\NoteStudy'
   & '.\.venv\Scripts\python.exe' -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --workers 1
   ```

2. Mở **Task Scheduler → Create Task**:
   - **Triggers:** *At log on* (hoặc *At startup* nếu chạy cả khi chưa đăng nhập).
   - **Actions:** `powershell.exe` với đối số `-NoProfile -ExecutionPolicy Bypass -File H:\NoteStudy\start-notestudy.ps1`.
   - **Settings:** bỏ chọn *Stop the task if it runs longer than*.
3. Làm tương tự cho Ollama nếu dùng.
4. **Power Options → Sleep:** đặt *Never* khi cắm sạc. Máy ngủ hoặc tắt thì trang web cũng ngừng.

## 7. Bảo vệ khi đã công khai

Ai có link cũng mở được trang và đăng ký tài khoản, rồi dùng quota Gemini của bạn. Chọn ít nhất một cách:

- **Cloudflare Access (khuyến nghị khi chỉ cho vài người dùng):** Zero Trust → Access → Applications → Add an application → Self-hosted, chọn `notestudy.example.com`, thêm policy *Allow* với danh sách email được phép. Người lạ bị chặn trước khi tới máy bạn. Gói Free cho tối đa 50 người dùng.
- **Tắt đăng ký tự do:** Supabase → Authentication → tắt *Allow new users to sign up*, rồi mời từng người.
- **Giới hạn tần suất:** Cloudflare → Security → WAF → Rate limiting rules, ví dụ giới hạn số yêu cầu tới `/notes/*/ask` mỗi phút theo IP. Gói Free có một rule.

Không mở public hostname cho Ollama (`11434`) hay cho `/docs` nếu không cần.

## 8. Giới hạn cần biết

- **Thời gian chờ 100 giây:** Cloudflare trả lỗi 524 nếu máy chủ không phản hồi trong khoảng 100 giây. Câu hỏi tóm tắt chạy bằng Ollama trên tài liệu dài (nhiều lô cộng thêm bước gộp) có thể vượt mức này dù máy vẫn đang xử lý. Khi gặp 524, chọn một tệp để thu hẹp phạm vi hoặc dùng Gemini.
- **Kích thước tệp:** gói Free giới hạn body 100 MB mỗi yêu cầu, lớn hơn `MAX_UPLOAD_BYTES` mặc định (25 MB).
- **Hiệu năng:** mọi người dùng chung CPU, GPU và mạng upload của máy. Ollama xử lý lần lượt, nên câu hỏi cùng lúc phải chờ nhau.
- **Lỗi 502/1033:** backend chưa chạy hoặc `cloudflared` mất kết nối. Kiểm tra `http://127.0.0.1:8000/` trên máy và trạng thái connector trong dashboard.

## Gỡ tunnel

1. Dashboard: xóa public hostname rồi xóa tunnel `notestudy`.
2. PowerShell **Run as administrator**:

   ```powershell
   cloudflared.exe service uninstall
   ```

3. Trả Site URL và Redirect URLs ở Supabase, Google về giá trị cũ nếu cần.

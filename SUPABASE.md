# Supabase cho NoteStudy

## Cài schema

Chạy toàn bộ [`sql/004_account_notestudy.sql`](sql/004_account_notestudy.sql) trong **Supabase → SQL Editor** với quyền quản trị dự án. Script chạy được trên một dự án Supabase mới. Script tạo bucket riêng tư `notestudy-documents` và bật RLS cho các bảng của ứng dụng. Nếu dự án có bảng `public.profiles` từ ứng dụng khác, dùng dự án riêng hoặc đối chiếu schema bảng đó trước khi chạy.

```mermaid
erDiagram
    AUTH_USERS ||--o| PROFILES : "user_id"
    AUTH_USERS ||--o{ NS_NOTES : "user_id"
    NS_NOTES ||--o{ NS_FILES : "user_id, note_id"
    NS_FILES ||--o{ NS_CHUNKS : "user_id, note_id, file_id"
    NS_NOTES ||--o{ NS_EXCHANGES : "user_id, note_id"
    NS_FILES ||--|| STORAGE_OBJECT : "user_id/note_id/doc_id"
```

| Bảng | Nội dung |
| --- | --- |
| `auth.users`, `public.profiles` | Supabase quản lý tài khoản. Trigger tạo hồ sơ với tên hiển thị, ảnh đại diện và ngày tạo. |
| `public.ns_notes` | Tên Note, chủ sở hữu, ngày tạo và lần cập nhật gần nhất. Thay đổi tệp và hội thoại cập nhật mốc này. |
| `public.ns_files` | Tên tệp gốc, trạng thái lập chỉ mục, mã tệp và metadata phục vụ trích dẫn. |
| `public.ns_chunks` | Đoạn văn, vị trí nguồn, vector 1536 chiều và dữ liệu từ khóa cho BM25. Tìm vector dùng cosine chính xác trong phạm vi Note. |
| `public.ns_exchanges` | Câu hỏi, câu trả lời, nguồn, nhà cung cấp và mốc thời gian. |
| Bucket `notestudy-documents` | Tệp gốc theo đường dẫn `<user_id>/<note_id>/<doc_id>`. |

Quyền dựa trên `auth.uid()`. Khóa ngoại ghép ràng buộc tài liệu, chỉ mục và hội thoại với đúng chủ sở hữu của Note. Khi xóa Note, API đánh dấu Note đang xóa, xóa tệp vật lý qua Storage API rồi xóa bản ghi Note để Postgres xóa dây chuyền dữ liệu liên quan. Có thể thử lại thao tác nếu Storage gặp lỗi. [Supabase Storage](https://supabase.com/docs/guides/storage/management/delete-objects)

## Lập chỉ mục theo lô (bắt buộc)

Chạy [`sql/006_batched_index.sql`](sql/006_batched_index.sql) **trước khi khởi động backend bản mới**. Tệp này thay hàm `ns_commit_index` (gửi cả tệp trong một lần) bằng `ns_stage_chunks` (thêm từng lô 25 đoạn) và `ns_finish_index` (đánh dấu tệp sẵn sàng sau lô cuối). Mỗi yêu cầu chỉ khoảng 0,5 MB nên không còn chạm timeout 25 giây của ứng dụng hay giới hạn 8 giây của Supabase, và tệp dài tới giới hạn `MAX_UPLOAD_BYTES` đều lập chỉ mục được. Đoạn đã gửi chưa hiện trong tìm kiếm cho tới khi tệp xong. Backend bản mới chạy với cơ sở dữ liệu chưa có tệp này sẽ báo lỗi ở mọi lần tải tệp.

## Lưu lịch sử ôn tập

Sau khi chạy `004`, chạy tiếp [`sql/005_study_history.sql`](sql/005_study_history.sql) trong SQL Editor để lưu các quiz, flashcard và mindmap đã tạo vào bảng `public.ns_study` (RLS theo `auth.uid()`, xóa theo Note, giữ 30 lần mới nhất mỗi Note). Chưa chạy tệp này thì bài vẫn tạo được nhưng chỉ hiện đến khi tải lại trang, kèm cảnh báo "chưa được lưu".

## Cấu hình email và Google OAuth

1. Vào **Authentication → URL Configuration**. Đặt **Site URL** là URL của ứng dụng. Thêm đúng URL gốc vào danh sách chuyển hướng, gồm `http://127.0.0.1:5173/` cho Vite hoặc `http://127.0.0.1:8000/` khi FastAPI phục vụ bản dựng. Thêm URL HTTPS của ứng dụng khi triển khai. [Redirect URLs](https://supabase.com/docs/guides/auth/redirect-urls)
2. Bật **Email** trong cấu hình nhà cung cấp của Supabase Auth. Giữ xác nhận email nếu cần xác minh địa chỉ. Cấu hình SMTP riêng nếu gửi email đăng ký cho người dùng ngoài dự án. Người dùng có thể sử dụng Gmail hoặc địa chỉ email hợp lệ khác. Với PKCE, mở liên kết xác nhận trong cùng trình duyệt đã bắt đầu đăng ký. [Password-based Auth](https://supabase.com/docs/guides/auth/passwords)
3. Trong **Google Auth Platform**, khai báo ứng dụng và đối tượng sử dụng, thêm người thử nếu ứng dụng đang ở chế độ Testing. Tạo OAuth client loại **Web application**. Thêm origin của NoteStudy vào **Authorized JavaScript origins**. Sao chép **Callback URL** hiển thị tại trang cấu hình Google provider của Supabase, thường là `https://<project-ref>.supabase.co/auth/v1/callback`, vào **Authorized redirect URIs**. Dùng `http://localhost:5173/` và thêm URL đó vào allow list của Supabase nếu Google Cloud yêu cầu origin localhost khi phát triển. [Google OAuth trên Supabase](https://supabase.com/docs/guides/auth/social-sign-in/auth-google)
4. Bật **Google** trong Supabase và lưu **Client ID**, **Client Secret** từ Google. Secret chỉ nằm trong cấu hình Supabase. Nếu Google yêu cầu hoàn tất thiết lập và phát hành consent screen trước khi cho phép người dùng bên ngoài, thực hiện bước đó trong Google Auth Platform. [Google OAuth trên Supabase](https://supabase.com/docs/guides/auth/social-sign-in/auth-google)

## Kết nối ứng dụng

Điền backend `.env` và giữ cấu hình Gemini/Ollama hiện dùng cho hỏi đáp và embedding.

```dotenv
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
```

Frontend React tải URL và publishable key từ `GET /auth/config`, dùng `@supabase/supabase-js` với PKCE để đăng ký, đăng nhập và khôi phục phiên. Mọi yêu cầu `/notes` gửi access token. FastAPI xác thực token qua Supabase Auth rồi dùng chính token đó cho PostgREST, chỉ mục và Storage. Chế độ tài khoản chỉ cần publishable key (hoặc khóa `anon` cũ). Danh sách phương thức xã hội nằm trong `frontend/src/AuthDialog.tsx`; để thêm GitHub hoặc Facebook, cấu hình provider trong Supabase Auth rồi thêm một mục vào danh sách.

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
# Ở terminal khác
cd frontend
npm ci
npm run dev
```

Mở ứng dụng, tạo hai tài khoản thử và kiểm tra từng tài khoản có danh sách Note riêng. Tải một tài liệu, hỏi đáp rồi đăng nhập bằng tài khoản thứ hai để xác nhận đường dẫn Note của tài khoản đầu trả HTTP 404. Có thể chạy thêm [`tests/account_rls.sql`](tests/account_rls.sql) trên cơ sở dữ liệu thử nghiệm có schema mới.

## Dữ liệu từ bản cũ

Bản một người dùng (không đăng nhập) đã bị gỡ khỏi ứng dụng. Dữ liệu của nó, gồm `.notestudy/notes.sqlite3` và các bảng `documents`, `document_chunks` cũ trên Supabase, vẫn còn nhưng ứng dụng không đọc nữa. Muốn dùng tài liệu cũ, tải lại chúng vào một Note. Mã của bản cũ nằm trong lịch sử git trước commit gỡ bỏ.

## Hộp thư học tập (Gmail) & Gia cố bảo mật

1. Chạy lần lượt trong SQL Editor (các file đều idempotent, chạy lại an toàn):
   - [`sql/007_study_mail.sql`](sql/007_study_mail.sql): tạo `ns_mail_accounts`, `ns_mails` và RLS `own_rows`.
   - [`sql/008_delete_account_cascade.sql`](sql/008_delete_account_cascade.sql): sửa trigger `touch_parent` khi xóa tài khoản trên Supabase Auth.
   - [`sql/009_mail_send.sql`](sql/009_mail_send.sql): thêm cột `can_send` và bảng `ns_mail_drafts` (duyệt bằng SHA-256 digest, gửi 1 lần).
   - [`sql/010_mail_attachments.sql`](sql/010_mail_attachments.sql): tạo bảng `ns_mail_attachments` (tệp đính kèm bản nháp, khóa ngoại ghép theo chủ sở hữu).
   - [`sql/011_hardening_and_mail_fixes.sql`](sql/011_hardening_and_mail_fixes.sql): ràng buộc khóa ngoại ghép `(reply_to, user_id)` giữa `ns_mail_drafts` và `ns_mails`.
   - [`sql/012_chunk_page_end.sql`](sql/012_chunk_page_end.sql): trả về trang đầu và trang cuối của đoạn trong `ns_search_vector` và `ns_list_chunks`.
2. Google Cloud Console: tạo dự án, bật **Gmail API**; màn hình đồng ý OAuth ở chế độ **Testing**, thêm scope `gmail.readonly` và `gmail.send`, thêm Gmail người dùng thử vào **Test users** (tối đa 100); tạo OAuth Client loại **Web application** với redirect URI `http://127.0.0.1:8000` và `http://127.0.0.1:5173` (không có dấu `/` cuối).
3. Ghi `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` và `MAIL_TOKEN_ENCRYPTION_KEY` (khuyến nghị, chuỗi ngẫu nhiên dài để mã hóa `refresh_token` khi lưu DB) vào `.env` rồi khởi động lại backend.
4. Có thể kiểm tra toàn bộ RLS (gồm cả `ns_study` và 4 bảng mail) bằng [`tests/account_rls.sql`](tests/account_rls.sql) trên DB thử nghiệm.

Ngắt kết nối sẽ thu hồi token ở Google và xóa mọi thư, bản nháp và tệp đính kèm đã lưu (xóa `ns_mail_accounts` cascade toàn bộ).

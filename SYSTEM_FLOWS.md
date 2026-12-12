# NoteStudy — Các luồng xử lý end-to-end

Ngày đối chiếu mã nguồn: **12/12/2026 (UTC+7)**. Bản đồ kiến trúc và kỹ thuật theo luồng: [ARCHITECTURE.md](ARCHITECTURE.md).

Tài liệu mô tả hành vi trong workspace hiện tại: từ thao tác trên giao diện, qua API và dịch vụ xử lý, đến dữ liệu được lưu và kết quả trả về. Đây là tài liệu đọc mã nguồn; không phải biên bản kiểm thử tích hợp với các dịch vụ thật. Các giá trị cấu hình bên dưới là mặc định trong mã, có thể được thay bằng biến môi trường.


> **Prompt (2026-12-12):** Gemini và Ollama dùng chung một bộ prompt trong `prompts/`. Cơ chế prompt riêng theo provider (`prompts/<name>.<profile>.md`) đã gỡ vì không dùng; quote-then-answer cho qwen3:4b từng thử và bỏ vì eval kém hơn (`reports/eval-history/README.md`).

## 1. Tổng quan hệ thống

NoteStudy có hai không gian nghiệp vụ:

- **Note học tập:** quản lý tài liệu PDF/DOCX/PPTX, hỏi đáp có nguồn, tóm tắt và tạo quiz/flashcard/mindmap.
- **Hộp thư học tập:** kết nối một Gmail theo tài khoản NoteStudy, đồng bộ thư theo bộ lọc người gửi, trích xuất việc cần làm và hỏi đáp về thư.

| Thành phần | Trách nhiệm | Mã nguồn chính |
| --- | --- | --- |
| React + TypeScript | Đăng nhập, điều hướng, tải tệp, hiển thị trạng thái và kết quả | [App.tsx](frontend/src/App.tsx), [api.ts](frontend/src/api.ts) |
| FastAPI | Kiểm tra đầu vào, xác thực, điều phối nghiệp vụ, chuẩn hóa lỗi | [main.py](api/main.py), [app.py](api/app.py) |
| Supabase Auth | Đăng ký, đăng nhập, quản lý phiên | [auth.ts](frontend/src/auth.ts), [account_store.py](api/account_store.py) |
| Supabase Postgres và Storage | Lưu dữ liệu theo chủ tài khoản, tệp gốc, chỉ mục và lịch sử | [account_store.py](api/account_store.py), [sql](sql) |
| Ingest | Trích xuất văn bản, chia đoạn, tạo embedding và chỉ mục từ khóa | [service.py](ingest/service.py) |
| LangGraph | Định tuyến, viết lại câu hỏi, truy xuất và tổng hợp câu trả lời | [builder.py](graph/builder.py) |
| Dịch vụ AI | Gemini hoặc Ollama cho sinh nội dung; Gemini cho embedding | [gemini_clients.py](retrieval/gemini_clients.py), [ollama_client.py](retrieval/ollama_client.py) |
| Gmail API và Google OAuth | Cấp quyền đọc và lấy thư | [mail_routes.py](api/mail_routes.py) |

Đường đi chung: **người dùng → React → FastAPI → Supabase/dịch vụ AI → FastAPI → React**. Đăng nhập đi trực tiếp từ trình duyệt tới Supabase Auth. Với Gmail, trình duyệt đi qua màn hình cấp quyền Google; backend đổi mã và gọi Gmail API.

### Khởi động và phục vụ giao diện

1. `python -m api.main` nạp `Settings`, khởi tạo Gemini embedding, các chat provider và bộ hợp nhất RRF.
2. Chọn reranker theo thứ tự: có `COHERE_API_KEY` thì dùng Cohere; nếu không, có `LOCAL_RERANK_MODEL` thì dùng mô hình cục bộ; còn lại giữ thứ tự RRF.
3. Đăng ký router tài khoản và router `/mail`.
4. FastAPI phục vụ `frontend/dist/index.html` tại `/` và tài nguyên tại `/assets` nếu đã build. Nếu chưa có bản build, `/` trả 404 kèm hướng dẫn.
5. Khi phát triển, Vite phục vụ giao diện ở cổng 5173 và proxy API đến backend mặc định ở cổng 8000; xem [vite.config.ts](frontend/vite.config.ts).

## 2. Dữ liệu được lưu ở đâu?

| Nơi lưu | Dữ liệu | Vòng đời |
| --- | --- | --- |
| `auth.users`, `profiles` | Tài khoản và hồ sơ | Theo tài khoản Supabase |
| `ns_notes` | Tên Note, chủ sở hữu, thời gian, cờ `deleting` | Tạo/đổi tên/xóa Note |
| `ns_files` | Tệp thuộc Note, `doc_id`, model embedding, trạng thái, lượt xử lý `attempt`, metadata | Theo tệp |
| `ns_chunks` | Văn bản đoạn, vị trí nguồn, vector, tần suất từ, kỹ thuật chia | Xóa dây chuyền khi xóa tệp |
| Storage `notestudy-documents` | Byte tệp gốc tại `{user_id}/{note_id}/{doc_id}` | Dọn bằng API Storage |
| `ns_exchanges` | Câu hỏi, provider, câu trả lời và nguồn, thời gian hỏi/đáp | Xóa lịch sử hoặc xóa Note |
| `ns_study` | Nội dung quiz, flashcard, mindmap đã tạo | Giữ 30 lần mới nhất mỗi Note khi lưu thành công và dọn lịch sử |
| `ns_mail_accounts` | Gmail được kết nối, refresh token, bộ lọc người gửi, lần đồng bộ | Một Gmail cho mỗi tài khoản NoteStudy |
| `ns_mails` | Nội dung thư, metadata, tóm tắt, môn học, việc cần làm, tên đính kèm | Xóa dây chuyền khi xóa kết nối Gmail |
| `localStorage` | Danh sách tệp bỏ chọn theo Note | Theo trình duyệt |
| `sessionStorage` | OAuth state và mã trả về tạm thời của luồng Gmail | Theo phiên tab, được xóa khi xử lý |
| React state | Trạng thái đang xử lý, đáp án quiz đã chọn, vị trí thẻ, câu trả lời trợ lý thư | Không phải dữ liệu bền vững trên server |

Schema và quyền truy cập: [004_account_notestudy.sql](sql/004_account_notestudy.sql), [005_study_history.sql](sql/005_study_history.sql), [006_batched_index.sql](sql/006_batched_index.sql), [007_study_mail.sql](sql/007_study_mail.sql). Hướng dẫn thiết lập nằm trong [SUPABASE.md](SUPABASE.md).

## 3. Đăng ký, đăng nhập và kiểm tra quyền

**Điểm bắt đầu:** người dùng mở trang chủ hoặc bấm đăng nhập.

1. Frontend gọi `GET /auth/config` để lấy Supabase URL và publishable key. API này không yêu cầu phiên đăng nhập và trả `Cache-Control: no-store`.
2. `loadAuth()` tạo Supabase client với `flowType: "pkce"`, đọc phiên hiện tại và theo dõi thay đổi phiên.
3. Người dùng chọn một trong các cách: đăng ký email/mật khẩu, đăng nhập email/mật khẩu hoặc Google qua Supabase OAuth. Nếu đăng ký yêu cầu xác nhận email và chưa có session, UI hiển thị hướng dẫn xác nhận.
4. Sau khi có session, UI hiển thị danh sách Note. Hash `#note/{uuid}` mở một Note; `#mail` mở hộp thư.
5. Mọi lời gọi API nghiệp vụ dùng helper `request()` để lấy access token và gắn `Authorization: Bearer ...`.
6. Backend kiểm tra cú pháp Bearer, gọi Supabase `/auth/v1/user` để xác minh phiên và lấy `user_id`.
7. `AccountStore` chuyển tiếp publishable key và JWT của người dùng khi gọi PostgREST, RPC hoặc Storage. Các bảng dùng RLS theo `auth.uid()`; API còn kiểm tra Note tồn tại và không đang xóa.
8. Đăng xuất dùng `signOut({ scope: "local" })`, trở về trang chủ và tháo giao diện tài khoản hiện tại.

**Nhánh lỗi:** thiếu hoặc sai token → 401; Note không nhìn thấy trong phạm vi tài khoản → 404; Note đang xóa → 409. Các yêu cầu ghi có header `Origin` khác origin của backend bị middleware từ chối với 403.

Đăng nhập Google vào NoteStudy và cấp quyền đọc Gmail là **hai luồng riêng**. Gmail kết nối có thể khác địa chỉ dùng để đăng nhập NoteStudy.

Nguồn: [AuthDialog.tsx](frontend/src/AuthDialog.tsx), [auth.ts](frontend/src/auth.ts), [account_routes.py](api/account_routes.py), [account_store.py](api/account_store.py).

## 4. Tạo, mở và đổi tên Note

1. Trang chủ gọi `GET /notes`. Backend đọc các Note theo `updated_at` giảm dần và đếm tệp `ready` của model embedding đang cấu hình.
2. Tạo Note: nhập tên → `POST /notes` → kiểm tra tên đã bỏ khoảng trắng, dài 1–120 ký tự → ghi `ns_notes` → trả 201 và Note mới.
3. Mở Note: chuyển hash → `NoteWorkspace` gọi `GET /notes/{note_id}` lấy thông tin Note và lịch sử `ns_exchanges`; luồng tải trạng thái tệp gọi `/uploads` riêng.
4. Đổi tên: `PATCH /notes/{note_id}` → kiểm tra quyền và trạng thái → cập nhật tên → trả Note mới cho UI.
5. Mở tab ôn tập sẽ tải lịch sử bài đã tạo qua `GET /notes/{note_id}/study`.

Nguồn: [Landing.tsx](frontend/src/Landing.tsx), [NoteManagement.tsx](frontend/src/NoteManagement.tsx), [NoteWorkspace.tsx](frontend/src/NoteWorkspace.tsx), [account_routes.py](api/account_routes.py).

## 5. Tải tài liệu và lập chỉ mục nền

### 5.1. Tiếp nhận và chống trùng

**Đầu vào:** một hoặc nhiều PDF, DOCX, PPTX do người dùng chọn. UI gửi từng tệp lần lượt; mỗi request chỉ có một trường multipart `file`.

1. `POST /notes/{note_id}/uploads` xác thực và kiểm tra Note.
2. Kiểm tra đuôi tệp được hỗ trợ; đọc tối đa giới hạn + 1 byte để phát hiện vượt dung lượng. Mặc định tối đa **25 MiB/tệp**; vượt giới hạn trả 413.
3. Chuẩn hóa tên tệp, bỏ phần đường dẫn. Tính `doc_id` xác định từ byte tệp, model embedding, Note và định dạng Office khi có.
4. Nếu cùng `doc_id` đã tồn tại, trả bản ghi hiện tại. Tệp `queued` được lên lịch xử lý; tệp lỗi dùng endpoint retry riêng. Với tệp (PDF, DOCX, PPTX) đang `ready` nhưng phiên bản chia/trích xuất cũ, tải lại chuyển về `queued` để lập lại chỉ mục tại chỗ; lô ghi đầu tiên xóa chunk cũ, nên nếu lập lại thất bại thì tệp ở `error` cho tới khi thử lại.
5. Với tệp mới, lưu byte vào Storage trước, sau đó tạo hàng `ns_files` mặc định `queued`; ràng buộc duy nhất và thao tác bỏ qua trùng hỗ trợ các request trùng nhau.
6. Đăng ký FastAPI `BackgroundTasks` rồi trả **202** cùng bản ghi tệp. 202 có nghĩa đã tiếp nhận, chưa có nghĩa tìm kiếm được tài liệu.

Lưu Storage và tạo hàng DB là hai thao tác riêng, không có giao dịch chung bao trùm cả hai.

### 5.2. Xử lý nội dung

1. `process_upload()` tạo UUID `attempt`, chuyển có điều kiện `queued → indexing`. Nếu tác vụ khác đã nhận tệp, tác vụ hiện tại dừng.
2. Tạo heartbeat mỗi 300 giây để cập nhật dấu thời gian của đúng lượt xử lý.
3. Đọc byte từ Storage và gọi `IngestService.ingest_document()`.
4. Trích xuất theo định dạng:

| Định dạng | Nội dung được đọc | Ý nghĩa vị trí nguồn |
| --- | --- | --- |
| PDF | Văn bản từng trang bằng `pypdf`, có thử lấy layout hỗ trợ bảng | Trang PDF gốc, đánh số từ 1 |
| DOCX | Đoạn và bảng theo thứ tự; nhận Heading qua style/outline, kể cả style kế thừa | Mục theo cấu trúc trích xuất; không phải số trang in trong Word |
| PPTX | Văn bản, bảng, nhóm hình và dữ liệu biểu đồ có thể đọc từ cache | Số slide gốc |

5. Bỏ qua đơn vị không có văn bản nhưng giữ vị trí nguồn. Toàn bộ tệp không có chữ → lỗi. Bộ đọc Office kiểm tra gói nén, giới hạn giải nén và tệp được bảo vệ.
6. Chia văn bản thích ứng: theo cấu trúc/tiêu đề và bảng; chia đệ quy ở ranh giới văn bản; cửa sổ cố định cho mã/log/chuỗi dài; thử chia theo ngữ nghĩa cho vùng phù hợp. Ngân sách ngữ nghĩa tối đa 80 câu/tài liệu, thất bại thì quay về chia đệ quy.
7. Mỗi đoạn giữ `chunk_id`, `doc_id`, tên tệp, vị trí, thứ tự, tiêu đề mục và kỹ thuật chia.
8. Chạy đồng thời tokenization tiếng Việt và embedding. Tokenization tạo `term_freqs`, `doc_len`; Gemini tạo vector. Lô embedding mặc định 32 đoạn, tối đa 4 lô chạy đồng thời.

### 5.3. Lưu chỉ mục và công bố tệp sẵn sàng

1. `AccountIndex` dùng RPC `ns_stage_chunks` gửi **25 đoạn/lô**. Payload có nội dung, metadata, vector và thống kê từ; không gửi lại danh sách token đầy đủ.
2. RPC kiểm tra chủ sở hữu, Note chưa xóa, trạng thái `indexing` và `attempt` còn hiệu lực. Lô đầu dọn chỉ mục trước đó; trùng chunk được bỏ qua.
3. Khi tất cả lô đã gửi, `ns_finish_index` đếm số đoạn thực lưu, ghi metadata rồi chuyển tệp thành `ready`, xóa lỗi và `attempt`.
4. Các RPC tìm kiếm chỉ đọc tệp `ready`. Các lô đã ghi dở không xuất hiện trong kết quả tìm kiếm.
5. Frontend gọi `GET /notes/{note_id}/uploads` khi mở Note và tiếp tục thăm dò khoảng 3 giây sau mỗi lần kiểm tra khi còn tệp đang xử lý. Khi `ready`, tệp xuất hiện trong phạm vi có thể dùng để hỏi/ôn tập.

Đây là ghi nhiều lô rồi công bố bằng trạng thái `ready`, không phải một giao dịch DB duy nhất cho toàn tệp.

### 5.4. Trạng thái và phục hồi

| Chuyển trạng thái | Khi nào xảy ra? |
| --- | --- |
| Chưa có → `queued` | Lưu tệp mới thành công |
| `queued` → `indexing` | Tác vụ nhận được quyền xử lý |
| `indexing` → `ready` | Hoàn tất lưu tất cả đoạn và metadata |
| `indexing` → `error` | Trích xuất, embedding hoặc lưu chỉ mục thất bại và cập nhật lỗi thành công |
| `error` → `queued` | Người dùng gọi `POST /notes/{note_id}/uploads/{upload_id}/retry` |
| `indexing` → `queued` | Lần gọi GET uploads phát hiện không cập nhật hơn 15 phút |
| `ready` → `queued` | Tải lại tệp có phiên bản chỉ mục cũ |

Retry mạng khi tải byte lên Storage: tối đa 3 lần, timeout riêng 120 giây/lần, chờ 2 rồi 4 giây. Gửi lô chỉ mục cũng thử lại tối đa 3 lần với lỗi mạng 503/504; không mặc định thử lại mọi lỗi HTTP từ Supabase.

Tác vụ nền nằm trong tiến trình FastAPI, chưa có worker/queue độc lập. Phục hồi tác vụ treo được kích hoạt bởi GET uploads, không phải lịch chạy tự động riêng. Tác vụ dùng phiên người dùng; nếu phiên không còn dùng được, việc xử lý/cập nhật lỗi có thể phải chờ một lần truy cập hợp lệ sau đó.

Nguồn: [account_routes.py](api/account_routes.py), [ingest/service.py](ingest/service.py), [document_extractor.py](ingest/document_extractor.py), [adaptive_chunker.py](ingest/adaptive_chunker.py), [supabase_store.py](retrieval/supabase_store.py), [006_batched_index.sql](sql/006_batched_index.sql).

## 6. Chọn tài liệu và gửi câu hỏi

1. Người dùng tick tệp trong thư viện; mặc định chọn tất cả tệp sẵn sàng. UI nhớ danh sách bỏ tick bằng `localStorage` theo Note.
2. UI chặn gửi khi không có tệp được chọn. Nếu chọn toàn bộ, có thể bỏ `doc_ids`; nếu chọn một phần, gửi danh sách mã đã chọn.
3. Gửi `POST /notes/{note_id}/ask` với `question`, `chat_provider` và tùy chọn `doc_ids` hoặc `doc_id`. Provider mặc định là `gemini`.
4. Backend kiểm tra câu hỏi không rỗng, giới hạn 8.000 ký tự và các mã được chọn phải thuộc tài liệu `ready` của Note/model hiện tại. Danh sách `doc_ids` rỗng không hợp lệ.
5. Đọc lịch sử gần nhất của Note từ `ns_exchanges` (không phân biệt provider), chuyển thành tin nhắn user/assistant, giới hạn mặc định 10 tin nhắn. Đổi Gemini/Ollama không làm đứt ngữ cảnh nối tiếp.
6. Tạo `GraphService` với `AccountIndex` gắn Note và JWT hiện tại; truyền bộ lọc Note, tài liệu được chọn và lịch sử vào graph.

## 7. Hỏi đáp: định tuyến → truy xuất → tạo câu trả lời

### 7.1. Định tuyến và viết lại câu hỏi

1. `route_query` chọn `direct` hoặc `pdf`, chế độ `search` hoặc `overview`, và ngôn ngữ trả lời. Tên route `pdf` là tên kỹ thuật dùng chung cho cả PDF/DOCX/PPTX. Trong note có tài liệu (hoặc đang chọn tệp), code chỉ giữ `direct` cho câu xã giao (`_is_small_talk`: chào, cảm ơn, "bạn giúp được gì"); mọi câu khác, kể cả kiến thức chung hay câu hỏi về cách NoteStudy hoạt động, chuyển sang tìm trong tài liệu và trả "không đủ thông tin" nếu tài liệu không có. Prompt `direct_answer` cấm mô tả cấu trúc bên trong NoteStudy.
2. Các mẫu yêu cầu tóm tắt rõ ràng (ví dụ "tóm tắt tài liệu này", "tóm tắt những ý chính trong tài liệu", "nêu toàn bộ ý chính") đi thẳng vào chế độ `overview` bằng quy tắc trong mã. Các trường hợp khác gọi router model.
3. Nếu router chọn overview nhưng câu hỏi không có dấu hiệu yêu cầu tổng hợp, mã đưa về search. Có quy tắc sửa lựa chọn tiếng Anh khi câu hỏi thực tế viết bằng tiếng Việt.
4. Với nhánh tài liệu, `rewrite_query` dùng lịch sử để biến câu nối tiếp thành câu độc lập. Lượt trả lời cũ đưa vào lịch sử đã bỏ phần "Nguồn", tiêu đề và nhãn tên tệp, để tên tệp của lượt trước không thu hẹp phạm vi lượt sau. Bỏ bước gọi mô hình khi không có lịch sử hoặc là yêu cầu tóm tắt rõ ràng.
5. `apply_metadata_filter` đối chiếu tên tệp trong câu hỏi, rồi câu viết lại nếu cần. Khi nhận diện đúng một tệp, thu hẹp về tệp đó. Tên mơ hồ hoặc tên có đuôi tài liệu nhưng không tìm thấy trong **câu gốc** sẽ báo lỗi; tên do bước viết lại thêm vào chỉ được dùng nếu khớp (`strict=False`), không khớp thì giữ phạm vi đang tick. Nhận diện tên không tự tạo chỉ mục cho tệp chưa sẵn sàng.

### 7.2. Nhánh trả lời trực tiếp

`direct → generate_direct_answer → kết thúc graph`.

Mô hình nhận câu hỏi và lịch sử để trả lời hội thoại; không chạy tìm kiếm, không tạo trích dẫn tài liệu. Kết quả vẫn được lưu vào lịch sử Note ở bước chung cuối cùng.

### 7.3. Nhánh tra cứu Hybrid RAG

Đường đi: `rewrite_query → apply_metadata_filter → [vector_search + keyword_search] → fuse_candidates → rerank_candidates → select_context → generate_grounded_answer`.

1. Tạo các truy vấn không trùng: câu viết lại, câu gốc, tối đa 3 câu hỏi con từ router và bản tiếng Anh nếu có.
2. **Vector:** gửi các truy vấn trong một lô embedding Gemini, sau đó gọi tìm kiếm cosine qua `ns_search_vector`. Áp dụng phạm vi tài khoản, Note, model và tệp; mặc định lấy 20 kết quả mỗi truy vấn.
3. **Từ khóa:** đọc các trang chunk và `term_freqs` qua `ns_list_chunks`, tính exact BM25 bằng Python trên tập tài liệu đã lọc; mặc định lấy 20 kết quả mỗi truy vấn. Các biến thể truy vấn dùng chung cache trang chunk trong một `AccountIndex` của lượt hỏi.
4. Hai nhánh chạy song song. LangGraph chờ cả hai xong rồi hợp nhất bằng RRF, mặc định `k=60`, giữ tối đa 20 ứng viên. Có quy tắc bỏ ảnh hưởng truy vấn tiếng Anh khi các kết quả đầu chủ yếu là tiếng Việt.
5. Reranker Cohere/cục bộ xếp lại ứng viên nếu được cấu hình; nếu không có, giữ thứ tự RRF. Cohere hết hạn mức, quá thời gian chờ hoặc lỗi sau các lần thử lại (`ExternalServiceError`) thì ghi log `rerank_skipped` và dùng thứ tự RRF, câu hỏi vẫn có câu trả lời.
6. Lọc đoạn chỉ có tiêu đề và đoạn trang mục lục (`is_contents_page_chunk`), áp dụng ngưỡng điểm nếu cấu hình và lấy tối đa `RERANK_TOP_N` đoạn, mặc định 8.
7. Chuyển sang tạo câu trả lời có nguồn.

Nếu **bước tạo embedding truy vấn** lỗi dịch vụ, nhánh vector trả rỗng và BM25 vẫn chạy. Đây không phải cơ chế bỏ qua mọi lỗi truy xuất hoặc tự chuyển nhà cung cấp chat.

### 7.4. Tạo và kiểm tra trích dẫn

1. Gán mã ngắn `C1`, `C2`… cho các đoạn được cấp cho mô hình. Nội dung tài liệu và câu hỏi được escape khi đặt trong khối XML của prompt.
2. Gọi mô hình sinh cấu trúc `claims`: mỗi ý có văn bản và danh sách mã đoạn. Lịch sử trả lời cũ không được coi là bằng chứng cho bước này.
3. Ánh xạ mã ngắn về chunk thật; loại mã không nằm trong tập đã cung cấp.
4. Khi trả lời tiếng Việt từ đoạn nguồn tiếng Anh (mọi định dạng), bước dịch viết lại các ý/tiêu đề còn văn xuôi tiếng Anh. Lời nhắc bổ sung trong prompt chỉ dùng cho tóm tắt và DOCX. Nếu bước dịch không đạt, trả lỗi thay vì âm thầm coi là hoàn tất.
5. `verify_claims_and_build_citations` bỏ ý rỗng/không có nguồn hợp lệ, bỏ tham chiếu vị trí tự viết trong nội dung và kiểm tra một số tên địa danh theo nguồn được dẫn.
6. Backend tự sinh tên tệp, trang/mục/slide, nhãn trích dẫn và snippet; loại nguồn trùng theo tài liệu/vị trí.
7. Không có bằng chứng hoặc không còn ý hợp lệ → `status: "insufficient_context"` và thông báo thiếu thông tin. Đây là kết quả nghiệp vụ, không đồng nghĩa lỗi dịch vụ.

Kiểm tra mã nguồn trích dẫn bảo đảm nguồn trỏ đến đoạn đã cung cấp; không phải bộ chứng minh đầy đủ rằng mọi diễn giải của mô hình đều đúng.

### 7.5. Lưu lịch sử và trả kết quả

1. Graph trả `request_id`, route, chế độ truy xuất, câu độc lập, nội dung, claims, sources, `coverage_note` và trạng thái.
2. Backend thêm provider, lưu câu hỏi và toàn bộ đáp án vào `ns_exchanges` rồi trả `NoteExchange` cho frontend.
3. UI hiển thị câu hỏi, đáp án, nguồn và ghi chú phạm vi nếu có. Trích dẫn dùng trang PDF, mục Word hoặc slide PowerPoint.
4. Khi mở lại Note, lịch sử được đọc từ DB. Nếu lưu `ns_exchanges` thất bại, đáp án vẫn được trả với `id=0` để UI báo chưa lưu. Lịch sử đưa vào lượt hỏi sau gồm các lượt của mọi provider.

Nguồn: [graph/service.py](graph/service.py), [builder.py](graph/builder.py), [document_scope.py](graph/document_scope.py), [citations.py](graph/citations.py), [AnswerContent.tsx](frontend/src/AnswerContent.tsx).

## 8. Tóm tắt tài liệu theo nhiều lô

**Điểm vào:** cùng endpoint `/ask`, nhưng router chọn `retrieval_mode: "overview"`.

1. Thay vì top-k vector/BM25, đọc chunk của từng tệp trong phạm vi. Mỗi tệp xét tối đa 400 đoạn; đọc thêm một đoạn để nhận biết bị cắt giới hạn.
2. Sắp theo vị trí và thứ tự chunk, phân bổ số lô giữa các tệp, chọn đoạn rải đều trong phần đã đọc. Một lô không trộn nhiều tệp.
3. Giới hạn mỗi lô theo cả số đoạn và ký tự; giới hạn số lô và mức song song theo provider.

| Provider | Tối đa lô | Đoạn/lô | Ký tự/lô | Số lô song song |
| --- | --- | --- | --- | --- |
| Ollama / ngân sách mô hình nhỏ | 10 | 12 | 7.600 | 1 |
| Gemini | 12 | 28 | 26.000 | 4 |

4. Gọi mô hình cho từng lô và ghép kết quả theo thứ tự lô, loại ý trùng. Một lô lỗi có thể được bỏ qua để giữ kết quả từ lô khác; nếu tất cả lô lỗi thì trả lỗi dịch vụ.
5. Khi cần gom nhiều lô/tệp, bước reduce chọn và nhóm mã ý theo từng tệp, tối đa 16 ý/tệp. Nội dung ý và nguồn được giữ; reduce lỗi thì chọn rải đều các ý có sẵn.
6. Kiểm tra trích dẫn, lưu lịch sử và trả kết quả giống luồng hỏi đáp thường.

`coverage_note` báo khi ngân sách chọn đoạn không bao phủ phần đã đọc hoặc bị giới hạn đọc, và được bổ sung **sau khi gọi các lô**: nếu có lô lỗi, ghi chú nêu số phần và số đoạn không đọc được. Tóm tắt là theo ngân sách, không bảo đảm đọc trọn mọi tệp dài.

Nguồn: [builder.py](graph/builder.py), [retrieval/models.py](retrieval/models.py), [gemini_clients.py](retrieval/gemini_clients.py).

## 9. Tạo và sử dụng quiz, flashcard, mindmap

1. Trong tab Ôn tập, người dùng chọn loại bài, số lượng và provider; phạm vi lấy từ các tệp đang tick.
2. UI gọi `POST /notes/{note_id}/study`. Backend kiểm tra Note và tài liệu `ready`; không có tài liệu hợp lệ → 400.
3. `make_study()` đọc tối đa 400 chunk/tệp, sắp theo vị trí và lấy mẫu rải đều theo ngân sách của provider. Luồng này không chạy tìm kiếm theo câu hỏi và không tạo embedding mới.
4. Trước khi tạo, backend đọc 2 bài gần nhất cùng loại để lập danh sách `avoid` (câu hỏi quiz, mặt trước flashcard; tối đa 30; mindmap không dùng), đưa vào `<already_covered>` để "Tạo lại" ra nội dung khác.
   Quiz chạy theo khái niệm: mỗi tệp chia thành tối đa 4 phần liên tiếp, mỗi phần một lần gọi `study_concepts` để rút khái niệm; code gộp trùng tên, ưu tiên khái niệm xuất hiện nhiều phần, giữ thứ tự tài liệu. Mỗi khái niệm một lần gọi `study_quiz` với chunk gốc cùng tối đa 2 chunk trùng từ nhiều nhất trong tệp, kèm tên các khái niệm khác để làm đáp án nhiễu. Số câu được chia cho các tệp.
   Flashcard và mindmap cũng rút khái niệm trước (mindmap gom khái niệm của mọi tệp vào một lần gọi), prompt nhận danh sách `<concepts>`; tệp không rút được khái niệm thì dùng chunk rải đều. Flashcard với nhiều tệp: chia số mục cho các tệp và gọi mô hình riêng cho từng tệp có phần được phân bổ. Mindmap: một lần gọi chung từ các tệp. Với một tệp cũng chỉ cần một lần gọi.
5. Mô hình sinh cấu trúc có mã chunk. Máy chủ loại nguồn lạ, làm sạch mã `C...` bị chép vào văn bản; quiz cần 4 đáp án không rỗng/không trùng và được xáo thứ tự, cập nhật lại chỉ số đáp án đúng.
6. Lỗi dịch vụ của một tệp có thể được bỏ qua khi tệp khác tạo thành công. Kết quả thực tế có thể ít hơn số yêu cầu do chia phần, lỗi hoặc lọc mục không hợp lệ; không còn mục hợp lệ thì trả lỗi.
7. Lưu `StudyResult` vào `ns_study`, dọn các bản cũ ngoài 30 lần mới nhất. Nếu khối lưu/dọn lịch sử phát sinh `NoteStudyError`, trả bài với `id=0`; UI hiển thị cảnh báo chưa lưu.
8. `GET /notes/{note_id}/study` tải lại các bài; UI mở bài đã lưu, chấm quiz tại trình duyệt, lật flashcard hoặc mở/đóng nhánh mindmap.
9. `DELETE /notes/{note_id}/study/{entry_id}` xóa một bài sau thao tác xác nhận trên giao diện.

| Loại | Số lượng mặc định | Tối đa |
| --- | --- | --- |
| Quiz | 5 câu | 10 câu |
| Flashcard | 10 thẻ | 20 thẻ |
| Mindmap | 6 nhánh | 8 nhánh |

Nội dung bài được lưu; điểm quiz, đáp án người học đã chọn và vị trí thẻ chưa lưu vào DB. Nếu số tệp lớn hơn số câu/thẻ yêu cầu, một số tệp không được phân bổ mục.

Nguồn: [study.py](graph/study.py), [StudyPanel.tsx](frontend/src/StudyPanel.tsx), [Mindmap.tsx](frontend/src/Mindmap.tsx), [account_routes.py](api/account_routes.py).

## 10. Kết nối Gmail

**Điều kiện:** đã đăng nhập NoteStudy; backend có Google Client ID/Secret và schema hộp thư.``

1. Mở `#mail` → `GET /mail` phục hồi các bản nháp bị treo ở trạng thái `sending` quá 5 phút sang `unknown`, rồi trả cấu hình kết nối, tài khoản Gmail nếu có, tối đa 200 thư đã lưu mới nhất và tối đa 50 bản nháp (kèm metadata tệp đính kèm). API không trả refresh token trong phản hồi này.
2. Bấm kết nối → tạo OAuth `state` ngẫu nhiên, lưu trong `sessionStorage`, chuyển tới Google với scope `gmail.readonly` và `gmail.send` (quyền gửi là tùy chọn), `access_type=offline`, `prompt=consent select_account`, redirect là origin của ứng dụng.
3. Người dùng chọn Gmail và cấp quyền. Google quay lại với `code` và `state`.
4. Trước khi khởi tạo Supabase client, `main.tsx` kiểm tra state khớp, giữ code tạm, xóa state và dọn URL về `#mail`. Bước này tránh Supabase xử lý nhầm code Gmail như code đăng nhập của mình.
5. `MailWorkspace` lấy và xóa code tạm, gọi `POST /mail/connect` với code và `redirect_uri`.
6. Backend xác thực NoteStudy, kiểm tra redirect đúng origin, đổi code lấy token, yêu cầu đủ scope đọc Gmail và có refresh token, rồi gọi Gmail profile để xác định email thật.
7. Lưu `ns_mail_accounts`. Nếu kết nối lại cùng email, giữ bộ lọc cũ; nếu đổi Gmail, xóa tài khoản thư cũ và thư đã lưu rồi tạo kết nối mới với bộ lọc mặc định.
8. Tải lại hộp thư. Kết nối thành công chưa tự đồng bộ nội dung; người dùng bấm đồng bộ.

Bộ lọc mặc định: `edu`, `edu.vn`, `classroom.google.com`, `instructure.com`. Người dùng cập nhật qua `PUT /mail/senders`, tối đa 20 mục địa chỉ/tên miền được chuẩn hóa và kiểm tra định dạng.

Refresh token được mã hóa bằng Encrypt-then-MAC (`enc:v1:...`) ở tầng ứng dụng khi đặt `MAIL_TOKEN_ENCRYPTION_KEY` trong `.env` (tương thích ngược với token cũ chưa mã hóa).

Nguồn: [MailConnect.tsx](frontend/src/mail/MailConnect.tsx), [main.tsx](frontend/src/main.tsx), [mail_routes.py](api/mail_routes.py), [007_study_mail.sql](sql/007_study_mail.sql), [009_mail_send.sql](sql/009_mail_send.sql), [010_mail_attachments.sql](sql/010_mail_attachments.sql), [011_hardening_and_mail_fixes.sql](sql/011_hardening_and_mail_fixes.sql).

## 11. Đồng bộ thư và trích xuất việc học tập

1. Bấm Đồng bộ → UI gọi `POST /mail/sync` với provider đã chọn.
2. Backend lấy refresh token, đổi lấy access token Google mới.
3. Gọi Gmail list với truy vấn `newer_than:60d from:(... OR ...)`, `maxResults=100`, tự động đi qua `nextPageToken` tối đa 2 trang (200 thư mới nhất khớp bộ lọc).
4. Đối chiếu `gmail_id` với `ns_mails`, chọn tối đa **10 thư chưa lưu** cho một request.
5. Lấy từng thư với `format=full`; duyệt MIME, ưu tiên `text/plain`, nếu không có thì chuyển HTML thành text. Đọc người gửi, tiêu đề, ngày gửi và tên tệp đính kèm.
6. Chuẩn hóa nội dung, giữ tối đa 8.000 ký tự body để lưu và tối đa 20 tên đính kèm. Không tải nội dung đính kèm.
7. `read_mail()` đưa tối đa 4.000 ký tự body vào mô hình dưới khối dữ liệu không tin cậy, yêu cầu tiếng Việt. Kết quả gồm loại `lms/teacher/school/other`, môn, tóm tắt và tasks.
8. Chuẩn hóa kết quả: tóm tắt tối đa 600 ký tự, môn 80 ký tự, tối đa 8 task; bỏ tiêu đề task rỗng, đặt `done=false`, bỏ hạn không đọc được hoặc cách ngày thư hơn 366 ngày.
9. Nếu phân tích AI phát sinh `NoteStudyError`, giữ thư với loại `other` và tóm tắt rỗng để không mắc lại cùng thư ở lần sau. Các lỗi khác không mặc định được xử lý theo nhánh này.
10. Lưu thư bằng thao tác bỏ qua bản ghi trùng, cập nhật `synced_at`, trả `{ added, more }`.
11. UI gọi tiếp khi `more=true`, sau đó gọi `GET /mail` để cập nhật danh sách và hạn nộp.

**Giới hạn hiện tại:** đồng bộ giới hạn tối đa 200 thư mới nhất khớp bộ lọc trong 60 ngày gần đây (khớp giới hạn hiển thị 200 thư của `GET /mail`). Đổi bộ lọc không tự xóa hoặc phân tích lại thư cũ. Thư đã lưu với tóm tắt rỗng cũng không tự được phân tích lại ở lần đồng bộ sau.

Nguồn: [mail_routes.py](api/mail_routes.py), [mail.py](graph/mail.py), [MailWorkspace.tsx](frontend/src/mail/MailWorkspace.tsx).

## 12. Hạn nộp, hỏi đáp thư và ngắt kết nối

### Theo dõi công việc

UI tổng hợp tasks từ các thư đã tải để hiển thị hạn nộp, hỗ trợ xuất file lịch `.ics` (tương thích Google Calendar / Apple Calendar), tick hoàn thành, cũng như thêm hoặc xóa việc thủ công trên từng thư qua `PATCH /mail/messages/{mail_id}` (tối đa 12 mục mỗi thư).

### Hỏi đáp nhiều lượt và tóm tắt tuần

1. Nhập câu hỏi hoặc chọn gợi ý tóm tắt tuần → `POST /mail/ask` với `question`, `chat_provider` và `history` (tối đa 6 lượt gần nhất trong phiên).
2. Backend yêu cầu có Gmail kết nối và lấy tối đa **60 thư mới nhất đã lưu**. Chưa có thư → 400.
3. Dùng giao nhau từ khóa của câu hỏi hiện tại kết hợp câu hỏi gần nhất để chọn tối đa 4 thư gần chủ đề; gửi tối đa 1.500 ký tự body mỗi thư được chọn, cùng tiêu đề, tóm tắt, tasks và `<conversation_history>`.
4. Gán mã `M1`, `M2`… và truyền ngày hiện tại theo UTC+7; gọi mô hình sinh `answer` và `mail_ids`.
5. Chỉ giữ mã nguồn tồn tại, loại mã nguồn lặp, bỏ mã `M...` trong văn bản trả lời; trả metadata thư nguồn để UI tạo liên kết mở Gmail.
6. UI giữ chuỗi hội thoại nhiều lượt trong phiên (có nút "Xóa hội thoại") kèm trích dẫn từng lượt.

### Soạn thư với AI, duyệt và gửi qua Gmail

1. `POST /mail/drafts`: AI viết nháp thư mới (tự tìm tối đa 2 thư liên quan trong hộp thư) hoặc trả lời thư (`reply_to`), điền hồ sơ sinh viên (Họ tên, MSSV, Lớp), tự kiểm tra nếu thiếu số liệu/tệp thì viết lại 1 lần, gắn `warnings` nếu có số liệu ngoài nguồn.
2. `PATCH /mail/drafts/{id}`, `POST/DELETE /mail/drafts/{id}/attachments`: chỉnh sửa nội dung hoặc đính kèm tối đa 5 tệp (tổng 10 MB, chặn đuôi thực thi). Mọi thay đổi tự động hủy trạng thái duyệt.
3. `POST /mail/drafts/{id}/approve`: chặn nếu còn `[chỗ trống]`, khóa nội dung + danh sách tệp bằng SHA-256 `digest` và kiểm tra lạc quan `updated_at`.
4. `POST /mail/drafts/{id}/send`: kiểm tra quyền `can_send`, giới hạn 20 thư/24h, đối chiếu lại SHA-256 trên cả nội dung tệp thực tế, chuyển `approved` → `sending` nguyên tử trước khi gọi Gmail API (giữ `threadId`/`In-Reply-To`), rồi cập nhật `sent`/`failed`/`unknown`. Bản nháp kẹt ở `sending` quá 5 phút được tự phục hồi sang `unknown` khi mở hộp thư.

Luồng hộp thư không chạy LangGraph Hybrid RAG, không dùng embedding hay pgvector. Nút tóm tắt tuần chỉ là câu hỏi gợi ý trong cùng luồng, không tạo bản tin định kỳ. Việc kiểm tra mã nguồn thư không tự loại toàn bộ câu trả lời khi mô hình không trả nguồn hợp lệ.

### Ngắt kết nối

1. Người dùng xác nhận → `DELETE /mail`.
2. Backend thử thu hồi token ở Google. Đây là best effort: lỗi mạng khi thu hồi không chặn bước xóa dữ liệu đã lưu.
3. Xóa `ns_mail_accounts`; khóa ngoại xóa dây chuyền `ns_mails` của tài khoản.
4. UI về trạng thái chưa kết nối. Thư gốc trong Gmail không bị xóa.

Nguồn: [MailDeadlines.tsx](frontend/src/mail/MailDeadlines.tsx), [MailAssistant.tsx](frontend/src/mail/MailAssistant.tsx), [mail.py](graph/mail.py), [mail_routes.py](api/mail_routes.py).

## 13. Xóa lịch sử, xóa tài liệu và xóa Note

| Thao tác | Trình tự backend | Dữ liệu còn lại / xử lý lỗi |
| --- | --- | --- |
| Xóa lịch sử hỏi đáp | Xác thực → kiểm tra Note → xóa `ns_exchanges` của Note | Giữ tệp, chỉ mục và bài ôn tập |
| Xóa một bài ôn tập | Xác thực → kiểm tra Note → xóa hàng `ns_study` theo Note và entry ID | Không ảnh hưởng tài liệu |
| Xóa tệp | Kiểm tra tệp → xóa `ns_files` và cascade `ns_chunks` → cập nhật Note → xóa byte trong Storage | Lỗi dọn Storage được ghi log, API vẫn có thể trả 204; lịch sử hỏi đáp/bài ôn tập đã lưu vẫn giữ nội dung nguồn cũ |
| Xóa Note | Đặt `deleting=true` → liệt kê và xóa Storage theo lô → xóa `ns_notes` | Cascade files/chunks/exchanges/study; lỗi dọn Storage giữ Note ở trạng thái đang xóa để có thể thử lại |

`attempt` và kiểm tra Note còn hiệu lực giúp lượt lập chỉ mục cũ không công bố kết quả sau khi tệp/Note đã bị xóa hoặc tác vụ đã được nhận lại. Xóa Note không xóa hộp thư Gmail vì hộp thư gắn với tài khoản, không gắn với từng Note.

Nguồn: [account_routes.py](api/account_routes.py), [account_store.py](api/account_store.py), [004_account_notestudy.sql](sql/004_account_notestudy.sql), [006_batched_index.sql](sql/006_batched_index.sql).

## 14. Tra nhanh các API

Các đường dẫn `/notes...` và `/mail...` đều yêu cầu JWT Supabase. Các ID Note/upload là UUID; study entry/mail ID là số nguyên.

| Method | Đường dẫn | Mục đích |
| --- | --- | --- |
| GET | `/health` | Kiểm tra trạng thái máy chủ (không lộ khóa bí mật) |
| GET | `/auth/config` | Cấu hình đăng nhập công khai |
| GET / POST | `/notes` | Liệt kê / tạo Note |
| GET / PATCH / DELETE | `/notes/{note_id}` | Mở / đổi tên / xóa Note |
| GET / POST | `/notes/{note_id}/uploads` | Xem trạng thái và phục hồi tác vụ / tải tệp |
| POST | `/notes/{note_id}/uploads/{upload_id}/retry` | Thử lại tệp lỗi |
| DELETE | `/notes/{note_id}/uploads/{upload_id}` | Xóa tệp và chỉ mục |
| POST | `/notes/{note_id}/ask` | Hỏi đáp hoặc tóm tắt |
| DELETE | `/notes/{note_id}/history` | Xóa lịch sử hỏi đáp |
| GET / POST | `/notes/{note_id}/study` | Lấy lịch sử / tạo bài ôn tập |
| DELETE | `/notes/{note_id}/study/{entry_id}` | Xóa một bài |
| GET / DELETE | `/mail` | Đọc hộp thư / ngắt kết nối |
| POST | `/mail/connect` | Đổi code Google và lưu kết nối |
| PUT | `/mail/senders` | Lưu bộ lọc người gửi |
| POST | `/mail/sync` | Đồng bộ một lô thư |
| PATCH | `/mail/messages/{mail_id}` | Cập nhật tasks |
| POST | `/mail/ask` | Hỏi đáp nhiều lượt về các thư đã lưu |
| POST / PATCH / DELETE | `/mail/drafts`, `/mail/drafts/{id}` | Tạo / sửa / xóa thư nháp |
| POST / DELETE | `/mail/drafts/{id}/attachments` | Đính kèm / gỡ tệp của bản nháp |
| POST | `/mail/drafts/{id}/approve`, `/send` | Duyệt (khóa SHA-256) và gửi thư qua Gmail |

API đang chạy có OpenAPI UI tại `/docs`. Schema request/response nằm trong [api/models.py](api/models.py) và [api/mail_routes.py](api/mail_routes.py).

## 15. Lỗi, ranh giới dữ liệu và giới hạn vận hành

| Tình huống | Hành vi chính |
| --- | --- |
| Payload không đúng schema | Handler validation trả 400 với tên trường lỗi |
| Chưa đăng nhập / phiên không hợp lệ | 401 |
| Origin ghi không khớp / Google từ chối quyền | 403 |
| Note/tệp/kết nối không tìm thấy | 404 tùy endpoint |
| Note đang xóa, retry sai trạng thái, Google token bị thu hồi | 409 tùy nhánh |
| Upload quá lớn | 413 |
| Không có chunk để tạo bài ôn tập | 422 ở luồng tạo bài |
| Supabase trả HTTP lỗi dịch vụ | Được ánh xạ thành 502 |
| Không kết nối được / kết nối Supabase bị ngắt | 503 với thông báo phân biệt |
| Supabase hết thời gian chờ | 504 |
| Lỗi ngoài dự kiến | 500 với thông báo chung; log ghi loại lỗi |

Các `NoteStudyError` được trả bằng thông báo tiếng Việt; frontend đọc `detail` để hiển thị. Lượt hỏi tài liệu có `request_id` để đối chiếu log các bước graph. Câu trả lời được trả khi request hoàn tất; hiện chưa có luồng streaming token.

Dữ liệu gửi ra ngoài phụ thuộc thao tác và cấu hình:

- Supabase giữ byte tài liệu, chỉ mục, lịch sử, bài ôn tập và thư đồng bộ theo tài khoản.
- Gemini embedding nhận văn bản đoạn khi ingest và truy vấn khi tìm kiếm. Chọn Ollama cho chat vẫn không làm toàn bộ luồng tài liệu chạy offline.
- Gemini chat hoặc Ollama nhận nội dung theo từng bước: câu hỏi/lịch sử, đoạn tài liệu, ý tóm tắt hoặc thư. Không tự chuyển sang provider khác khi provider đã chọn lỗi.
- Cohere nhận câu hỏi và đoạn ứng viên khi được cấu hình làm reranker.
- Trợ lý hỏi đáp Gmail chỉ đọc và trả lời; tính năng soạn thư chỉ tạo bản nháp và bắt buộc người dùng đọc, duyệt (khóa SHA-256) rồi mới gửi một lần qua Gmail API.

Các giới hạn đáng chú ý khác: chưa OCR cho tài liệu ảnh/scan; tên đính kèm Gmail mới là metadata, chưa được nhập vào Note; chưa có đồng bộ Gmail theo lịch/webhook; chưa lưu tiến độ làm bài ôn tập; lưu DB và dọn Storage không phải giao dịch phân tán. Chi tiết cấu hình và cách chạy ở [README.md](README.md).

## 16. Đối chiếu kiểm thử khi thay đổi các luồng

Bảng này chỉ ra bộ kiểm thử sẵn có để chạy khi sửa mã, không khẳng định các bài đã được chạy lại trong lần viết tài liệu này.

| Luồng | Kiểm thử liên quan |
| --- | --- |
| Xác thực, Note, upload, xóa, lỗi mạng | [test_account_routes.py](tests/test_account_routes.py), [account_rls.sql](tests/account_rls.sql) |
| Trích xuất, chia đoạn, chống trùng | [test_office_ingest.py](tests/test_office_ingest.py), [test_adaptive_chunker.py](tests/test_adaptive_chunker.py), [test_chunker.py](tests/test_chunker.py) |
| Ghi chỉ mục nhiều lô | [test_batched_index.py](tests/test_batched_index.py) |
| Định tuyến, câu nối tiếp, phạm vi tài liệu | [test_routing.py](tests/test_routing.py), [test_notes.py](tests/test_notes.py), [test_document_scopes.py](tests/test_document_scopes.py), [test_e2e.py](tests/test_e2e.py) |
| BM25, hợp nhất, trích dẫn | [test_tokenizer_bm25.py](tests/test_tokenizer_bm25.py), [test_fusion.py](tests/test_fusion.py), [test_citations.py](tests/test_citations.py) |
| Quiz, flashcard, mindmap | [test_study.py](tests/test_study.py) |
| Gmail, phân tích thư, soạn & gửi | [test_mail.py](tests/test_mail.py), [test_mail_send.py](tests/test_mail_send.py) |

Các kiểm thử Python có thể dùng dịch vụ giả lập; kiểm tra RLS thật, Google OAuth, Gmail và chất lượng mô hình thật cần môi trường tích hợp phù hợp.

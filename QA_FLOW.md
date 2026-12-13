# NoteStudy · Luồng hỏi đáp từ tải tệp đến hiển thị câu trả lời

Đối chiếu ngày 12/12/2026 theo cấu hình nạp mới từ [api/main.py](api/main.py). Các nhãn V, K, QM, QM-H và H giữ nguyên theo bản phân công.

**Indexing** là toàn bộ quá trình đọc tệp, trích xuất và chuẩn hóa văn bản, chia đoạn (chunk), tạo vector và thống kê từ, rồi lưu chỉ mục. Khi tệp đạt `ready`, các lượt hỏi sau dùng lại chỉ mục. **Retrieval** diễn ra khi có câu hỏi. Hệ thống so sánh vector câu hỏi với vector đoạn theo độ tương đồng cosine, đồng thời tính BM25 theo từ khóa. RRF gộp thứ hạng, Cohere chấm lại độ liên quan và bước chọn ngữ cảnh giữ tối đa 8 đoạn.

## Kiến trúc và đường đi dữ liệu

React gọi FastAPI. [AccountStore](api/account_store.py) dùng phiên Supabase của người dùng để truy cập dữ liệu. `AccountIndex` kế thừa `SupabaseStore` và gắn các thao tác chỉ mục với Note. `IngestService` điều phối lập chỉ mục nền. Khi có câu hỏi, `GraphService.run()` chạy LangGraph. Các hàm như `route_query`, `vector_search` và `select_context` là hàm bên trong [build_notestudy_graph](graph/builder.py). Mỗi nút đọc [GraphState](graph/state.py) và trả các trường cần cập nhật.

```mermaid
flowchart TD
    A["1 · Tải PDF, DOCX hoặc PPTX"] --> B["Xác thực, kiểm tra tệp và chống trùng"]
    B -->|Tệp mới| C["Storage + ns_files · queued"]
    C --> D["2 · Đọc và chuẩn hóa theo trang, mục hoặc slide"]
    D --> E["3 · Chia đoạn thích ứng"]
    E --> F["4 · Gemini embedding"]
    E --> G["4 · Tách từ và đếm tần suất"]
    F --> H["5 · Ghi từng lô và hoàn tất chỉ mục"]
    G --> H
    H --> I[("Chỉ mục ready")]
    B -->|Đã sẵn sàng và còn dùng được| I
    Q["6 · Câu hỏi + tệp chọn + lịch sử Note"] --> R{"Định tuyến"}
    R -->|Xã giao| T["Trả lời trực tiếp"]
    R -->|Tài liệu| U["Viết lại nếu cần và lọc phạm vi"]
    U --> M{"Chế độ"}
    M -->|Tra cứu| V["7 · Tạo các biến thể truy vấn"]
    V --> VS["Vector cosine"]
    V --> BM["BM25"]
    I -.-> VS
    I -.-> BM
    VS --> W["RRF · tối đa 20 đoạn"]
    BM --> W
    W --> CR["Cohere · lỗi dịch vụ thì giữ thứ tự RRF"]
    CR --> K["Lọc mục lục, lấy tối đa 8 đoạn"]
    M -->|Tổng quan| O["Đọc từng tệp và chia lô"]
    I -.-> O
    K --> X["8 · Sinh ý trả lời kèm mã đoạn"]
    O --> X
    X --> Y["9 · Kiểm tra và dựng trích dẫn"]
    Y --> Z["10 · Thử lưu lịch sử và trả JSON"]
    T --> Z
    Z --> UI["React hiển thị đáp án và nguồn nếu có"]
```

Ví dụ xuyên suốt dùng tệp giả định `Chuong1.pdf`. Trang 3 có câu “Hạn nộp báo cáo là ngày 20/12.” Các mã đoạn bên dưới chỉ dùng để minh họa. Bảng ở mỗi mục ghi đầu vào và đầu ra chính, lược các tham số phụ. Ca kiểm thử mô tả điều cần xác nhận, phần cuối liệt kê những bài đã chạy.

## 1. Nhận tệp và đưa vào xử lý nền · V

| Lớp hoặc hàm | Đầu vào | Đầu ra và tác động |
|---|---|---|
| [sendFile](frontend/src/NoteWorkspace.tsx) → [uploadDocument](frontend/src/api.ts) | Note ID và một đối tượng File | Gửi multipart trường `file` tới `POST /notes/{note_id}/uploads`. Nhận `NoteUpload` |
| [session, require_note, upload](api/account_routes.py) → [read_document_upload](api/app.py) | Bearer token, UUID của Note, UploadFile | Xác minh phiên và quyền truy cập, kiểm tra đuôi tệp và giới hạn mặc định 25 MiB. Trả tên và bytes |
| [IngestService.document_id](ingest/service.py) → [compute_doc_id](ingest/chunker.py) | Bytes, model embedding, Note và định dạng Office nếu có | Mã băm SHA-256 dùng để nhận diện tệp trùng trong phạm vi tương ứng |
| [AccountStore.save_file](api/account_store.py) → `upload` | Note ID, doc ID, bytes | Với tệp mới, lưu Storage, tạo hàng `ns_files`, lên lịch `process_upload`. API trả 202 kèm trạng thái |
| `process_upload` → `AccountStore.read_file` | Tài khoản, Note ID, upload ID | Nhận việc bằng cập nhật có điều kiện từ `queued` sang `indexing`, tạo `attempt`, lấy bytes cho bước 2 |

**202** xác nhận đã tiếp nhận. UI dùng `listUploads()` để theo dõi đến `ready` hoặc `error`. Tệp trùng còn dùng được trả lại hàng cũ. Tệp Office có phiên bản chỉ mục cũ có thể được xếp hàng lại. Tệp lỗi có API `POST /notes/{note_id}/uploads/{upload_id}/retry`.

**Unit test** kiểm tra cùng bytes và phạm vi cho cùng mã, đổi Note làm thay đổi mã. **Integration test** gửi tệp bằng phiên hợp lệ, kiểm tra 202 rồi đọc trạng thái qua GET. Phiên sai phải trả 401, tệp quá lớn trả 413.

## 2. Trích xuất và chuẩn hóa · K

[IngestService.ingest_document](ingest/service.py) nhận bytes, tên tệp, Note ID và tags. Hàm gọi [extract_document](ingest/document_extractor.py) trong luồng riêng rồi tiếp tục qua các bước 3–5. Kết quả trung gian là [PdfExtractionResult](ingest/models.py) dùng chung cho ba định dạng, gồm `pages`, `page_count` và `blank_pages`.

| Đầu vào | Kỹ thuật | Đầu ra dùng để dẫn nguồn |
|---|---|---|
| PDF | [extract_pdf_pages](ingest/pdf_extractor.py) đọc văn bản và thử lấy bố cục để nhận diện bảng | Trang gốc, đánh số từ 1 |
| DOCX | Đọc đoạn, heading, bảng và công thức hỗ trợ. Nhận cấp tiêu đề từ outline và style kế thừa | Mục Word. Nếu thiếu heading, phân theo khối đoạn hoặc bảng |
| PPTX | Đọc chữ, bảng, nhóm hình, dữ liệu biểu đồ, công thức hỗ trợ và ghi chú | Số slide gốc |

Chuẩn hóa Unicode và khoảng trắng, giữ vị trí nguồn. Nếu trang 2 trống thì nội dung trang 3 vẫn mang `page_number=3`. Tệp không có văn bản trích xuất được dẫn đến lỗi lập chỉ mục.

**Unit test** kiểm tra bảng, tiêu đề và ghi chú nằm đúng đơn vị nguồn. **Integration test** đưa DOCX/PPTX qua ingest và hỏi lại để kiểm tra nhãn mục/slide.

## 3. Phân vùng và chia đoạn thích ứng · K

| Hàm trong [adaptive_chunker.py](ingest/adaptive_chunker.py) | Đầu vào | Đầu ra |
|---|---|---|
| `_partition` | Một `ExtractedPage`, kích thước đoạn | Các vùng `Region` gồm văn bản, chiến lược và tiêu đề nếu có |
| `chunk_pages_adaptive` | Các trang, doc ID, tên tệp, kích thước 800, độ chồng 120 ký tự, hàm embedding câu | Danh sách `ChunkInput` giữ nội dung, mã đoạn, vị trí, thứ tự, tiêu đề và chiến lược |

- Mã, log hoặc chuỗi dài dùng cửa sổ cố định (`fixed`).
- Tiêu đề đi cùng nội dung theo cấu trúc (`structural`). Vùng quá dài được chia đệ quy và mang nhãn `recursive`.
- `_split_table` chia theo hàng, có thể lặp tiêu đề bảng. Đoạn được lưu với nhãn `structural`.
- Văn xuôi dài đủ điều kiện dùng embedding câu và `_topic_groups` để tìm điểm chuyển chủ đề. Ngân sách tối đa 80 câu mỗi tài liệu. Nếu chỉ có một nhóm hoặc gặp lỗi được xử lý, dùng `_split_recursive`.

Độ chồng thực tế tùy cách chia. **Unit test** kiểm tra văn xuôi căn đều không bị nhầm thành bảng và khi hết ngân sách vẫn còn câu cuối. **Integration test** kiểm tra đoạn sau khi lưu vẫn trỏ đúng trang gốc.

## 4. Tạo hai loại dữ liệu tìm kiếm · K

[IngestService](ingest/service.py) dùng `asyncio.gather` để chạy hai nhánh song song rồi ghép theo đúng thứ tự chunk.

| Hàm | Đầu vào | Đầu ra |
|---|---|---|
| `_embed_in_batches` → [GeminiEmbeddingClient.embed_texts](retrieval/gemini_clients.py) | Danh sách văn bản, 32 đoạn/lô, tối đa 4 lô đồng thời | Một vector 1.536 chiều mỗi đoạn từ `gemini-embedding-001` |
| [VietnameseTokenizer.tokenize](ingest/tokenizer.py) | Văn bản từng đoạn | `TokenizedText` gồm `tokens`, `term_freqs`, `doc_len` |

Embedding câu ở bước 3 hỗ trợ tìm ranh giới. Embedding đoạn ở đây phục vụ tìm kiếm. Với câu hạn nộp, hệ thống lưu vector và số lần xuất hiện của từng từ. Điểm BM25 chỉ được tính ở bước 7 khi có truy vấn.

**Unit test** kiểm tra tần suất, độ dài và số vector trả về. **Integration test** kiểm tra cả vector và thống kê từ được gắn đúng đoạn trước khi ghi.

## 5. Lưu chỉ mục và công bố tệp sẵn sàng · QM

| Hàm | Đầu vào | Đầu ra và tác động |
|---|---|---|
| [SupabaseStore.upsert_document_with_chunks](retrieval/supabase_store.py) | Metadata tệp, các `ChunkInput` đã gắn vector và thống kê từ | Tuần tự hóa dữ liệu, chia lô 25 đoạn. Trả cặp `DocumentMetadata` và cờ trùng |
| `_stage_batch` → [AccountIndex._rpc](api/account_store.py) → [ns_stage_chunks](sql/006_batched_index.sql) | Note ID, doc ID, model, attempt, lô dữ liệu và cờ lô đầu | Kiểm tra lượt xử lý, ghi đoạn. Tệp vẫn ở `indexing` |
| `ns_finish_index` | Thông tin tệp và lượt xử lý sau khi gửi đủ lô | Đếm đoạn thực lưu, ghi metadata, chuyển `ready`. Ingest trả `IngestResult` |

Ví dụ 51 đoạn cần ba lượt ghi 25 + 25 + 1 và **một lần gọi hoàn tất riêng**. Tìm kiếm chỉ thấy tệp đã `ready`.

- Storage giữ bytes tại `notestudy-documents/{user_id}/{note_id}/{doc_id}`.
- Theo [schema](sql/004_account_notestudy.sql), khóa chính của `ns_files` là `id` kiểu UUID. Bộ `(user_id, note_id, doc_id)` có ràng buộc duy nhất.
- `ns_chunks(user_id, note_id, file_id)` tham chiếu `ns_files(user_id, note_id, id)`. Hai trường `page_number` và `chunk_index` xác định thứ tự trong tệp.

**Unit test** kiểm tra kích thước lô và thứ tự gọi hoàn tất. **Integration test** kiểm tra lỗi giữa chừng không công bố tệp, lượt retry thành công không nhân đôi đoạn. Kiểm tra thực thi khóa ngoại và RLS cần cơ sở dữ liệu thử nghiệm.

## 6. Nhận câu hỏi, định tuyến và xác định phạm vi · QM

Ví dụ người dùng vừa hỏi về báo cáo môn Cơ sở dữ liệu, sau đó hỏi “Vậy hạn nộp là khi nào?”. [send](frontend/src/NoteWorkspace.tsx) gọi [ask](frontend/src/api.ts) để gửi `POST /notes/{note_id}/ask`. Khi chọn tất cả tệp sẵn sàng, UI có thể bỏ `doc_ids`.

```json
{"question":"Vậy hạn nộp là khi nào?","chat_provider":"ollama"}
```

| Hàm | Đầu vào | Đầu ra và quyết định |
|---|---|---|
| [ask và ready_documents](api/account_routes.py) | UUID, phiên, `NoteAskRequest` | Kiểm tra câu hỏi, Note và mã tài liệu. Đọc tài liệu `ready` theo model embedding và tối đa 10 tin nhắn gần nhất trong Note **được dùng chung giữa Gemini và Ollama** |
| [GraphService.run](graph/service.py) | `question`, `history`, `SearchFilters`, danh sách `DocumentMetadata` | Khởi tạo trạng thái, tạo `request_id`, gọi `app.ainvoke()`. Kết quả cuối là từ điển đáp án ở bước 10 |
| [route_query](graph/builder.py) | Câu hỏi, lịch sử và dấu hiệu đã chọn phạm vi | `route`, `retrieval_mode`, ngôn ngữ, truy vấn phụ. Quy tắc nhận diện một số yêu cầu tổng quan rõ ràng, các trường hợp khác dùng router |
| `rewrite_query` | Câu hỏi và lịch sử | `rewritten_question`, `is_rewritten`. Có thể thành “Hạn nộp báo cáo môn Cơ sở dữ liệu là khi nào?”. Giữ nguyên khi thiếu lịch sử hoặc yêu cầu tóm tắt độc lập đã rõ |
| `apply_metadata_filter` → [resolve_document](graph/document_scope.py) | Câu gốc, câu viết lại và tài liệu hợp lệ | Cập nhật `metadata_filter`. Có thể thu hẹp về một tệp khớp tên. Tên ngoài phạm vi do mô hình tự thêm không mở rộng phạm vi |

Trong Note có phạm vi được chọn, chỉ câu xã giao có thể giữ nhánh `direct`. Hàm `generate_direct_answer` nhận câu hỏi và lịch sử, trả văn bản với danh sách nguồn rỗng rồi đi đến bước 10. Nhánh `pdf` dùng chung cho PDF, DOCX và PPTX. Sau rewrite và lọc phạm vi, `search` đi tới bước 7, `overview` đi tới bước 8.

**Unit test** kiểm tra nhận diện xã giao và tên tệp mơ hồ. **Integration test** đổi provider giữa hai lượt và xác nhận câu trước vẫn đến bước rewrite. Câu xã giao theo nhánh trực tiếp không gọi truy xuất.

## 7. Tìm kiếm song song, gộp hạng và chọn ngữ cảnh · QM

Các nút ở [graph/builder.py](graph/builder.py) dùng chung bộ lọc ở bước 6. LangGraph chờ cả hai nhánh tìm kiếm hoàn tất trước khi gộp.

| Hàm | Đầu vào | Đầu ra |
|---|---|---|
| `search_queries` | Câu viết lại, câu gốc, tối đa 3 câu con và bản tiếng Anh nếu có | Danh sách truy vấn đã loại trùng |
| `vector_search` → `embed_queries` → [SupabaseVectorRetriever.search](retrieval/supabase_store.py) | Truy vấn được embedding theo lô, bộ lọc, Top-K | `ns_search_vector` tìm theo cosine. `vector_results` có tối đa 20 đoạn mỗi truy vấn |
| `keyword_search` → `SupabaseBM25Retriever.search` | Chuỗi truy vấn, bộ lọc, thống kê từ đọc qua `ns_list_chunks` | [BM25](retrieval/bm25.py) tính bằng Python với k1 = 1,5 và b = 0,75. `bm25_results` có tối đa 20 đoạn mỗi truy vấn |
| `fuse_candidates` → [ReciprocalRankFusion.fuse](retrieval/fusion.py) | Các danh sách `RetrievedChunk` theo thứ hạng | Gộp theo `chunk_id`, cộng điểm thứ hạng, giữ tối đa 20 ứng viên trong `merged_results` |
| `rerank_candidates` → [CohereReranker.rerank](retrieval/reranker.py) | Câu hỏi độc lập và **văn bản toàn bộ ứng viên** với `top_n=len(fused)` | Cohere `rerank-v3.5` chấm lại độ liên quan. Danh sách `RerankedChunk` giữ cả điểm RRF và điểm rerank |
| `select_context` | `reranked_results` | Lọc đoạn chỉ có tiêu đề, mục lục hoặc danh mục hình. Hiện không đặt ngưỡng điểm. Lấy tối đa 8 đoạn còn lại vào `final_chunks` |

**Ví dụ tính RRF.** Nếu một đoạn đứng thứ 2 ở vector và thứ 5 ở BM25 trong đúng hai danh sách, điểm là `1/(60+2) + 1/(60+5) ≈ 0,03151`. Cohere có thể đổi thứ tự này khi đọc câu hỏi và nội dung. Top 8 được lấy sau khi lọc. Khi kết quả đầu chủ yếu là tiếng Việt, graph có thể loại danh sách từ truy vấn tiếng Anh trước khi gộp.

| Tình huống | Cách xử lý hiện tại |
|---|---|
| Gemini lỗi dịch vụ khi embedding truy vấn | Trả danh sách vector rỗng, tiếp tục với BM25 và thêm `coverage_note` |
| Cohere phát sinh `ExternalServiceError` sau cơ chế thử lại | Ghi log `rerank_skipped`, gọi `NoOpReranker` để giữ thứ tự RRF, vẫn lọc và chọn Top 8 |
| Không còn đoạn hợp lệ | Trả trạng thái thiếu bằng chứng ở bước 9 |

**Unit test** tính điểm RRF bằng tay, kiểm tra khử trùng và giới hạn ứng viên. **Integration test** giả lập từng lỗi dịch vụ ở trên, xác nhận nguồn đầu ra khớp đoạn còn dùng được.

## 8. Dựng prompt và sinh ý trả lời · QM-H

**Tra cứu.** [generate_grounded_answer](graph/builder.py) lấy `final_chunks`. **Tổng quan.** `read_overview` thay thế bước 7, đọc tối đa 400 đoạn mỗi tệp để chọn mẫu, sắp theo vị trí và chia lô riêng từng tệp. Gemini có tối đa 12 lô × 28 đoạn, 26.000 ký tự/lô, 4 lô đồng thời. Ngân sách chuẩn của Ollama là 10 lô × 12 đoạn, 7.600 ký tự/lô, xử lý lần lượt. Số đoạn thực tế còn phụ thuộc độ dài và số tệp.

| Hàm | Đầu vào | Đầu ra |
|---|---|---|
| `_format_pdf_context_xml` | Bảng ánh xạ mã cục bộ `C1`, `C2`… sang đoạn bằng chứng của từng lô | Văn bản đã escape đặt trong khối dữ liệu không tin cậy |
| `answer_batch` → `complete_structured` | [Hướng dẫn trả lời](prompts/rag_answer.md), câu hỏi độc lập, văn bản và mã đoạn, thông tin lô nếu tổng quan | [GroundedAnswerPayload](graph/state.py) gồm các ý và cờ thiếu thông tin |

Cấu hình hiện nạp Gemini `gemini-3.1-flash-lite` hoặc Ollama `qwen3:8b` theo lựa chọn của người dùng. Lịch sử giúp định tuyến và viết lại câu hỏi. Prompt sinh ý dựa trên tài liệu nhận câu hỏi đã xử lý và văn bản bằng chứng. Vector dùng ở bước tìm kiếm, còn câu trả lời trước không được đưa vào làm nguồn.

Ví dụ đầu ra của mô hình khi `C2` trỏ đến đoạn ở trang 3 của tệp minh họa.

```json
{
  "claims": [{"text": "Hạn nộp báo cáo là ngày 20/12.", "chunk_ids": ["C2"]}],
  "insufficient_context": false
}
```

**Unit test** kiểm tra schema và ký tự XML trong đoạn. **Integration test** cho mô hình giả lập trả `C2` trong hai lô khác nhau, kiểm tra mỗi mã được giải theo đúng lô. Khi một lô tổng quan lỗi, giữ kết quả lô thành công và báo phạm vi thiếu. Khi tất cả lô lỗi, trả lỗi dịch vụ.

## 9. Hậu xử lý và kiểm tra trích dẫn · H

| Hàm | Đầu vào | Đầu ra và quy tắc |
|---|---|---|
| `generate_grounded_answer` | Kết quả có cấu trúc của từng lô và bảng mã đoạn | Ánh xạ `C2` về `chunk_id` thật, bỏ mã lạ. Tổng quan loại ý trùng và nhóm theo tệp |
| `reduce_overview_claims` | Các ý đã lấy từ một tệp, câu hỏi, ngôn ngữ | Khi cần, chọn và nhóm tối đa 16 ý/tệp bằng mã ý. Nếu gom ý lỗi, chọn rải đều từ các ý hiện có |
| `translate` | Văn bản hoặc tiêu đề cần dịch khi trả lời tiếng Việt | Dịch phần tiếng Anh được nhận diện, giữ nguồn. Nếu dịch lỗi hoặc không đạt, giữ nguyên văn bản |
| [verify_claims_and_build_citations](graph/citations.py) | Các `ClaimItem`, tập đoạn được phép dẫn, ngôn ngữ và nhãn tệp | Trả bộ ba gồm danh sách `ClaimCitation`, danh sách `SourceCitation` và chuỗi trả lời cuối |

Máy chủ loại ý rỗng hoặc không còn mã hợp lệ, đối chiếu số liệu, ngày tháng, một số địa danh và tham chiếu vị trí. Tên tệp và số trang/mục/slide lấy từ metadata. Danh sách nguồn loại trùng theo tài liệu và vị trí. Các quy tắc này vẫn có thể bỏ sót diễn giải sai về ngữ nghĩa.

Ví dụ kết quả hợp lệ là **Hạn nộp báo cáo là ngày 20/12. [Chuong1.pdf, trang 3]**. Nếu mọi ý đều bị loại, kết quả tiếng Việt có `status=insufficient_context`, `insufficient_context=true`, danh sách ý và nguồn rỗng.

> Tài liệu được chọn không có đủ thông tin để trả lời câu hỏi này.

**Unit test** đổi ngày 20/12 thành 21/12 khi nguồn chỉ có 20/12, hoặc chỉ trích mã lạ, rồi kiểm tra ý bị loại. **Integration test** xác nhận số trang sau ingest, truy xuất và hiển thị nguồn vẫn trùng nhau.

## 10. Lưu lượt hỏi đáp và hiển thị · H

| Hàm hoặc thành phần | Đầu vào | Đầu ra và tác động |
|---|---|---|
| [GraphService.run](graph/service.py) → [AskResponse.model_validate](api/models.py) | Trạng thái cuối của graph và provider đã chọn | Đáp án có `request_id`, `route`, `retrieval_mode`, `standalone_question`, `is_rewritten`, `answer`, `claims`, `sources`, `coverage_note`, `insufficient_context` và `status` |
| [ask](api/account_routes.py) → `AccountStore.write` | Note ID, câu hỏi, provider, thời gian hỏi, đáp án đã kiểm tra | Ghi `ns_exchanges` rồi trả JSON `NoteExchange` gồm `id`, `question`, `asked_at`, `answered_at`, `answer` |
| [NoteWorkspace](frontend/src/NoteWorkspace.tsx) → [AnswerContent](frontend/src/AnswerContent.tsx) | `exchange.answer` là đối tượng đáp án, `exchange.answer.answer` là chuỗi văn bản | Hiển thị các ý theo nhóm hoặc Markdown, công thức khi có, nguồn và ghi chú phạm vi |

Nếu bước ghi lịch sử phát sinh `NoteStudyError`, API vẫn trả HTTP 200 với `id=0`. UI gán ID hiển thị tạm và cảnh báo chưa lưu. Lỗi chạy graph xảy ra trước bước ghi vẫn được trả về cho người dùng. Frontend không gọi thêm mô hình để viết lại đáp án.

**Unit test** kiểm tra cấu trúc JSON lồng nhau. **Integration test** giả lập lưu thành công và lưu lỗi, đối chiếu đáp án trong cả hai trường hợp. Với UI, kiểm tra thêm cảnh báo chưa lưu và mở lại Note để đối chiếu lịch sử.

## Đối chiếu với bộ kiểm thử

Các ca nêu trong từng mục là tiêu chí kiểm tra. Bảng dưới đây chỉ ra mã kiểm thử hiện có và phạm vi đã xác minh.

| Bước | Kiểm thử hiện có | Điểm cần quan sát |
|---|---|---|
| 1–2 | [API tài khoản](tests/test_account_routes.py), [Office](tests/test_office_ingest.py) | Phiên, tải tệp, lập chỉ mục, trích dẫn mục Word và slide |
| 3–4 | [Chia thích ứng](tests/test_adaptive_chunker.py), [mã đoạn](tests/test_chunker.py), [token và BM25](tests/test_tokenizer_bm25.py), [Gemini](tests/test_gemini_clients.py) | Bảng, câu cuối, chiến lược dự phòng, thống kê từ và vector |
| 5 | [Chỉ mục theo lô](tests/test_batched_index.py) | Ghi đúng lô, gửi lại khi mất kết nối, hoàn tất sau cùng |
| 6–8 | [Định tuyến](tests/test_routing.py), [phạm vi](tests/test_document_scopes.py), [Note](tests/test_notes.py), [RRF và Cohere](tests/test_fusion.py) | Câu nối tiếp, tệp đã chọn, hai nhánh dự phòng, tổng quan nhiều lô |
| 9–10 | [Trích dẫn](tests/test_citations.py), [lịch sử](tests/test_ask_history.py), [xuyên suốt backend](tests/test_e2e.py) | Ngày và số liệu, trang nguồn, đổi provider, lỗi lưu vẫn trả đáp án |

**Kết quả kiểm tra** — 158 ca đạt trong 14 tệp Python ở bảng trên. Các bài tích hợp dùng dịch vụ giả lập. Lần kiểm tra này chưa gọi Supabase, Gemini, Cohere hoặc Ollama thật và chưa thao tác trên trình duyệt.

**Kịch bản kiểm tra thủ công từ đầu đến cuối** — Tải PDF có ngày 20/12 ở trang 3, chờ `ready`, chọn riêng tệp đó và hỏi “Hạn nộp báo cáo là ngày nào?”. Đối chiếu ngày và nguồn trên UI. Đổi provider, hỏi tiếp “Hạn đó nằm trong tài liệu nào?”, rồi mở lại Note để kiểm tra cả hai lượt đã lưu.

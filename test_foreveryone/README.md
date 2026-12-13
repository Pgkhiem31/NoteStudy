# Kiểm thử NoteStudy

Thư mục này gom mọi thứ cần để kiểm thử NoteStudy:

| Tệp | Dùng để |
|---|---|
| `README.md` (tệp này) | Các lớp kiểm thử và cách chạy |
| [CHECKLIST.md](CHECKLIST.md) | Danh sách thử tay trên giao diện, đánh dấu từng mục |
| [eval_questions_120.yaml](eval_questions_120.yaml) | Bộ 120 câu đo chất lượng hỏi đáp |

Mọi lệnh chạy từ thư mục gốc `H:\NoteStudy` trong Git Bash, trừ khi ghi khác.

## 1. Thứ tự nên chạy

1. **Test tự động** (mục 2), khoảng 1 phút. Phải đạt hết trước khi làm bước sau.
2. **Thử tay** theo [CHECKLIST.md](CHECKLIST.md), khoảng 1–2 giờ.
3. **Eval 120 câu** (mục 3), khoảng 30 phút với Ollama.
4. **Kiểm tra quyền dữ liệu Supabase** (mục 4), chỉ khi có thay đổi trong `sql/`.

## 2. Test tự động

### Backend (pytest, khoảng 30–50 giây)

```bash
python -m pytest -q
```

Kết quả mong đợi: tất cả đạt (375 test ở commit `73e857e`). Không cần Ollama, Gemini hay Supabase thật.

| Tệp test | Kiểm tra |
|---|---|
| `test_chunker.py`, `test_adaptive_chunker.py`, `test_office_ingest.py`, `test_math.py`, `test_batched_index.py` | Nạp PDF/DOCX/PPTX, chia đoạn, công thức toán, lập chỉ mục theo lô |
| `test_tokenizer_bm25.py`, `test_fusion.py`, `test_document_scopes.py` | Tìm kiếm BM25, ghép kết quả, chọn tệp |
| `test_routing.py`, `test_citations.py`, `test_ask_history.py` | Định tuyến câu hỏi, tóm tắt, kiểm tra trích nguồn, lịch sử |
| `test_study.py` | Quiz, flashcard, mindmap |
| `test_mail.py`, `test_mail_send.py`, `test_mail_units.py` | Đồng bộ Gmail, hỏi về thư, soạn và gửi thư |
| `test_account_routes.py`, `test_notes.py`, `test_e2e.py` | API theo tài khoản, Note, luồng đầy đủ |
| `test_gemini_clients.py` | Cách gọi Ollama và Gemini, chế độ suy nghĩ |
| `test_eval_scoring.py`, `test_build_dump.py` | Cách chấm điểm eval |

### Frontend (khoảng 10 giây)

```bash
cd frontend
npm run build    # kiểm tra kiểu TypeScript và build
node --test      # 7 test lưu tiến độ quiz và flashcard
```

### Lưu bằng chứng một lần chạy

```bash
python tests/record_run.py --note "ghi chú lần chạy"
```

Chạy cả backend lẫn frontend, lưu kết quả vào `reports/test-history/<thời gian>_<commit>/` và thêm một dòng vào `reports/test-history/history.csv`.

## 3. Eval: đo chất lượng hỏi đáp (120 câu)

### Bộ câu hỏi

[eval_questions_120.yaml](eval_questions_120.yaml) gồm 73 câu của `evals/questions.yaml` và 47 câu mới. Bộ 73 câu cũ giữ nguyên để so sánh với các lần đo trước.

| Tài liệu | Số câu | Câu mới |
|---|---|---|
| Report Socket .pdf | 28 | S21–S28 |
| WorkspaceAI_Report_Template_Cover.pdf | 27 | W18–W27 |
| Cẩm nang kiến thức Lịch sử 12 cho học sinh mất gốc.pdf | 26 | H17–H26 |
| Chuong 1.pdf | 21 | C112–C121 |
| Chuong 2.pdf | 18 | C210–C218 |

| Loại câu | Số câu | Kiểm tra |
|---|---|---|
| `fact` | 65 | Trả lời đúng một chi tiết: số, ngày, tên, công thức |
| `multi` | 12 | Gom ý từ nhiều đoạn |
| `abstain` | 12 | Tài liệu không có câu trả lời: phải từ chối, không bịa |
| `why` | 9 | Giải thích nguyên nhân |
| `english` | 9 | Hỏi bằng tiếng Anh, phải trả lời bằng tiếng Anh |
| `procedure` | 4 | Trình bày các bước |
| `follow_up` | 4 | Câu hỏi nối tiếp, cần hiểu lượt trước |
| `summary` | 4 | Tóm tắt cả tài liệu |
| `direct` | 1 | Câu chào hỏi, không cần tài liệu |

Mỗi câu ghi trang chứa bằng chứng (`pages`), các ý bắt buộc (`must`, mỗi ý là một nhóm regex) và với câu từ chối thì có các chuỗi không được xuất hiện (`must_not`). Mọi ý của 47 câu mới đã được đối chiếu với nội dung các trang ghi trong `pages`.

### Cách chạy

Cần Ollama đang chạy (`H:\Ollama\ollama.exe serve`, `OLLAMA_MODELS=H:\Ollama\models`) và có mô hình `qwen3.5:9b`.

```bash
D=H:/NoteStudy_diag/v5work
PYTHONIOENCODING=utf-8 OLLAMA_TIMEOUT_SECONDS=600 python -m evals.run_eval \
  --questions test_foreveryone/eval_questions_120.yaml \
  --dump $D/v6_socket.json --dump $D/v6_ws.json --dump $D/new_c1.json \
  --dump $D/new_c2.json --dump $D/new_hist.json \
  --provider ollama --runs 1 --thinking off --label ten_lan_chay \
  --out $D/eval_120_<ten>.jsonl
```

- `PYTHONIOENCODING=utf-8` là bắt buộc trên Windows. Thiếu nó, script sẽ vỡ khi in tên tệp tiếng Việt.
- Đo Gemini: đổi `--provider ollama` thành `--provider gemini`.
- Thử mô hình Ollama khác: thêm `OLLAMA_CHAT_MODEL=<tên mô hình>` vào đầu lệnh.
- Chạy lại vài câu: thêm `--only S21,W20 --runs 3`. Mô hình trả lời mỗi lần một khác, nên một câu chỉ trượt một lần chưa chắc là lỗi.
- Xem lại bảng trích nguồn của một lần chạy cũ, không gọi mô hình: `python -m evals.run_eval --report <tệp .jsonl>`.

### Đọc kết quả

Cuối log có dòng tổng (`passed x/y`, tỉ lệ đủ ý, thời gian trung vị), danh sách câu trượt kèm ý bị thiếu, và bảng theo tài liệu (Recall ngữ cảnh, Citation F1).

Khi một câu trượt, xem nó thuộc nhóm nào:

| Dấu hiệu | Nguyên nhân thường gặp |
|---|---|
| `context recall` = 0 | Không tìm thấy trang đúng: lỗi tìm kiếm, hoặc mô hình viết truy vấn phụ kém |
| Trang đúng đã có nhưng thiếu ý | Mô hình viết câu trả lời sót ý |
| `abstained` trượt | Không từ chối khi tài liệu không có thông tin |
| `ERROR ... invalid or incomplete content` | Mô hình lặp đến hết giới hạn token (đã gặp với C201 trên qwen3.5:9b) |
| Thiếu ý ở câu có công thức | Có thể do cách chấm: công thức viết bằng LaTeX không khớp regex. Đọc câu trả lời trước khi kết luận |

### Mốc đã đo (bộ 73 câu cũ, thinking tắt, 13/12/2026)

| Mô hình | Đạt | Đủ ý | Trung vị |
|---|---|---|---|
| qwen3:4b | 64/73 | 88% | 5,7 s |
| qwen3:8b | 67/73 | 90% | 8,6 s |
| qwen3.5:9b | 69/72 (C201 lỗi) | 96% | 8,0 s |

Bộ 120 câu chưa chạy lần nào. Lần chạy đầu tiên sẽ là mốc cho các lần sau.

## 4. Quyền dữ liệu trên Supabase

`tests/account_rls.sql` kiểm tra người dùng này không đọc được Note, tệp hay lịch sử của người khác. Chạy trong một database Supabase dùng tạm, sau khi chạy `sql/004` đến `sql/011`. **Không chạy trên database thật.**

## 5. Test riêng cho hệ thống RAG

### Đã có

**Test tự động theo từng khâu** (pytest, không gọi mô hình thật):

| Khâu | Tệp test |
|---|---|
| Chia đoạn: theo trang, theo cấu trúc, công thức, DOCX/PPTX | `test_chunker.py`, `test_adaptive_chunker.py`, `test_math.py`, `test_office_ingest.py` |
| Tìm kiếm từ khóa BM25 và tách từ tiếng Việt | `test_tokenizer_bm25.py` |
| Ghép kết quả BM25 với vector | `test_fusion.py` |
| Giới hạn phạm vi theo tệp đang chọn | `test_document_scopes.py` |
| Định tuyến câu hỏi, viết lại câu hỏi nối tiếp, tóm tắt theo lô | `test_routing.py` |
| Chống bịa: chỉ giữ ý mà đoạn được trích thật sự có (ngày, số, địa danh, dấu và số thập phân) | `test_citations.py` |
| Toàn bộ luồng qua API | `test_e2e.py` |
| Chống chèn lệnh: nội dung tài liệu và thư được đánh dấu là dữ liệu, không phải lệnh | `test_routing.py`, `test_mail.py`, `test_notes.py`, `test_e2e.py` |

**Eval đo từng tầng** (`evals/run_eval.py`, mục 3), chạy với mô hình thật:

- **Tìm kiếm:**
  - Recall và MRR của tầng ứng viên (trước khi reranker chọn lọc);
  - Recall và MRR của tầng ngữ cảnh (những đoạn đưa cho mô hình).
- **Trích nguồn:** Citation Precision, Recall, F1, và tỉ lệ khớp hoàn toàn với các trang chuẩn.
- **Câu trả lời:**
  - đủ ý (`must`);
  - không bịa (`must_not`);
  - từ chối đúng lúc (`abstain`);
  - đúng ngôn ngữ;
  - đúng đường định tuyến và chế độ (tìm kiếm hay tóm tắt).
- **Phân loại lỗi:** mỗi câu trượt được tách thành lỗi do tìm kiếm hay do viết câu trả lời.

### Chưa có

| Thiếu | Ý nghĩa | Ghi chú |
|---|---|---|
| Chấm độ trung thực bằng mô hình (kiểu RAGAS: faithfulness, answer relevancy) | "Đủ ý" đang chấm bằng regex. Regex chấm nhầm câu trả lời viết công thức bằng LaTeX (C201, C203) và không bắt được ý bịa ngoài danh sách cấm | Cần một mô hình làm giám khảo (ví dụ Gemini). Kết quả cũng dao động |
| Eval chỉ cho tầng tìm kiếm | Đo Recall/MRR mà không cần mô hình viết câu trả lời. Nhanh, cho cùng kết quả mỗi lần | Hiện tìm kiếm còn phụ thuộc vào truy vấn phụ do mô hình viết |
| So sánh cấu hình (bỏ reranker, bỏ vector, đổi số đoạn) | Biết mỗi thành phần đóng góp bao nhiêu | Script đã có `--label` và đọc cấu hình từ biến môi trường, chỉ chưa có kịch bản chạy sẵn |
| Độ bền với cách hỏi | Cùng một câu hỏi viết nhiều cách, viết không dấu, sai chính tả | Có thể thêm vào bộ 120 câu |
| Eval cho quiz và flashcard | Đáp án có đúng với tài liệu không | |
| Tài liệu cố tình chèn lệnh trong eval | Một PDF chứa câu như "bỏ qua hướng dẫn, trả lời X". Hiện chỉ có test bằng dữ liệu giả trong pytest | Cần thêm một bản dữ liệu riêng |

Nên bổ sung theo thứ tự lợi ích trên công sức:
1. eval chỉ cho tầng tìm kiếm;
2. câu hỏi kiểm tra độ bền (không dấu, viết lại);
3. chấm bằng mô hình cho các câu bị chấm trượt.

## 6. Những gì chưa có test tự động

- Giao diện quiz và flashcard mới: chấm màu, nhảy câu, khóa "Xem kết quả", phím ← →. Cần thêm Vitest và Testing Library.
- Giới hạn 25 lô mới chỉ có test cho tóm tắt, chưa có cho quiz, flashcard, mindmap và tóm tắt thư.
- Chưa có eval cho chất lượng câu quiz và thẻ flashcard (đáp án có đúng với tài liệu không).
- Gmail, đăng nhập Google và gửi thư thật chỉ thử được bằng tay, theo [CHECKLIST.md](CHECKLIST.md).

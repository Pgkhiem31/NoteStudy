# Đánh giá chất lượng hỏi đáp (Evaluation)

## 1. Mục tiêu

Phần này đo chất lượng của tính năng hỏi đáp trên tài liệu của NoteStudy. Nó trả lời bốn câu hỏi:

1. Hệ thống có tìm đúng trang tài liệu chứa đáp án không (truy xuất)?
2. Câu trả lời có nêu đủ các ý cần thiết và không bịa không?
3. Nguồn trích dẫn có đúng trang không?
4. Khi tài liệu không có thông tin, hệ thống có biết từ chối không?

Việc đo chạy tự động bằng `evals/run_eval.py`. Script gọi đúng luồng hỏi đáp của ứng dụng (định tuyến, tìm kiếm lai BM25 + vector, hợp nhất RRF, Cohere rerank lấy 8 đoạn, mô hình sinh câu trả lời, kiểm tra trích dẫn), rồi chấm từng câu bằng luật cố định. Không có mô hình nào làm giám khảo, nên cùng một câu trả lời luôn cho cùng một điểm.

## 2. Bộ dữ liệu

Bộ gồm 120 câu hỏi ([test_foreveryone/eval_questions_140.yaml](../../test_foreveryone/eval_questions_140.yaml)) trên 5 tài liệu PDF, mỗi câu hỏi trong phạm vi một tài liệu:

| Tài liệu | Số câu |
|---|---|
| Report Socket (báo cáo mạng, tiếng Việt) | 28 |
| WorkspaceAI Report (báo cáo đồ án) | 27 |
| Cẩm nang Lịch sử 12 | 26 |
| Chuong 1 (Vi tích phân 2B, hàm nhiều biến) | 21 |
| Chuong 2 (tích phân bội) | 18 |

Theo loại câu hỏi: 65 câu tra cứu sự kiện (`fact`), 12 câu nhiều ý (`multi`), 12 câu hỏi mà tài liệu không có đáp án (`abstain`), 9 câu "vì sao" (`why`), 9 câu hỏi bằng tiếng Anh (`english`), 4 câu quy trình (`procedure`), 4 câu hỏi nối tiếp (`follow_up`), 4 câu tóm tắt (`summary`) và 1 câu xã giao (`direct`).

Mỗi câu hỏi khai báo sẵn trong tệp YAML:

- **Trang chuẩn** (`pages`): các trang chứa đáp án.
- **Các ý bắt buộc** (`must`): mỗi ý là một nhóm biểu thức chính quy; câu trả lời chứa một biểu thức trong nhóm thì ý đó được tính là có.
- **Ý cấm** (`must_not`): chuỗi không được xuất hiện, dùng để phát hiện bịa.
- **Kỳ vọng** (`expect`): luồng xử lý đúng, chế độ tìm kiếm, ngôn ngữ trả lời, có nên từ chối hay không.

## 3. Các chỉ số

### 3.1. Chỉ số cho từng câu: đạt hay trượt

Một câu **đạt** khi mọi kiểm tra áp dụng cho câu đó đều đúng:

| Kiểm tra | Ý nghĩa |
|---|---|
| `route` | Câu hỏi được định tuyến đúng (hỏi tài liệu, hay trả lời trực tiếp với câu xã giao) |
| `mode` | Chọn đúng chế độ: tìm kiếm (`search`) hay tóm tắt (`overview`) |
| `language` | Trả lời cùng ngôn ngữ với kỳ vọng (câu tiếng Anh phải được trả lời bằng tiếng Anh) |
| `ideas` | Đủ số ý bắt buộc trong câu trả lời |
| `no_fabrication` | Không chứa chuỗi bị cấm |
| `answered` | Với câu có đáp án trong tài liệu, hệ thống không được từ chối trả lời |
| `abstained` | Với câu tài liệu không có đáp án, hệ thống phải từ chối |
| `cites_expected_page` | Nguồn trích dẫn chứa ít nhất một trang chuẩn |

**Tỉ lệ đạt (Pass)** là số câu đạt trên số câu chấm được.

**Đủ ý (idea score)** là số ý bắt buộc có mặt chia cho tổng số ý, tính trung bình trên các câu có danh sách ý. Chỉ số này mịn hơn Pass: một câu thiếu một trong bốn ý vẫn được 0,75 điểm ý nhưng bị tính trượt.

Hạn chế cần nêu: "đủ ý" chấm bằng biểu thức chính quy, nên có thể chấm nhầm khi câu trả lời diễn đạt khác hẳn (ví dụ công thức viết bằng LaTeX) và không phát hiện được ý bịa nằm ngoài danh sách cấm.

### 3.2. Chỉ số truy xuất: trang đúng có tới được mô hình không

Chỉ tính cho câu chạy ở chế độ tìm kiếm và có trang chuẩn. Có hai điểm đo trong luồng:

- **Candidate** là danh sách đoạn sau bước rerank (trước khi cắt xuống 8 đoạn đưa cho mô hình).
- **Context** là các đoạn thực sự được đưa vào lời nhắc cho mô hình.

Với mỗi điểm đo:

- **Recall** = số trang chuẩn xuất hiện chia cho tổng số trang chuẩn. Một đoạn nhiều trang được tính là phủ tất cả các trang của nó.
- **Rank** là vị trí (từ 1) của đoạn đầu tiên chứa trang chuẩn.
- **MRR** (Mean Reciprocal Rank) = trung bình của 1/rank, bằng 0 nếu không tìm thấy. MRR càng gần 1 thì trang đúng càng nằm cao.

Cách đọc: Candidate Recall thấp nghĩa là bước tìm kiếm bỏ sót. Candidate Recall cao nhưng Context Recall thấp nghĩa là rerank hoặc việc chọn đoạn đã loại mất trang đúng. Cả hai đều cao mà vẫn trượt thì lỗi nằm ở bước sinh câu trả lời.

### 3.3. Chỉ số trích dẫn: nguồn hiển thị cho người dùng có đúng không

So tập trang trong nguồn cuối cùng với tập trang chuẩn. Mỗi trang là một cặp (tệp, số trang). Nguồn dạng "trang 8–9" được tính là phủ cả trang 8 và 9.

- **Precision** = số trang trích đúng chia cho tổng số trang được trích. Thấp nghĩa là trích thừa trang.
- **Recall** = số trang trích đúng chia cho số trang chuẩn. Thấp nghĩa là thiếu trang.
- **F1** = trung bình điều hòa của Precision và Recall: `2·P·R / (P + R)`.
- **All Expected** là tỉ lệ câu trích đủ mọi trang chuẩn.
- **Exact Match** là tỉ lệ câu trích đúng bằng tập trang chuẩn, không thừa không thiếu.

Lưu ý khi đọc Precision: một đoạn tài liệu có thể trải qua nhiều trang, nên nguồn "trang 28–30" tính là 3 trang dù chỉ một trang là trang chuẩn. Đoạn đó vẫn chứa đúng thông tin nên không hẳn là lỗi, nhưng số này làm Precision thấp đi. Khi chỉ xét các trang xuất hiện trong nguồn nhiều trang có chứa trang chuẩn, nhiều trang "ngoài chuẩn" thực ra có nội dung đúng (ví dụ S01 trang 10 thực sự có cổng UDP 9999 và chu kỳ 3 giây).

Các chỉ số trích dẫn chỉ tính cho 101 đến 103 câu có trang chuẩn và chạy ở chế độ tìm kiếm. Câu tóm tắt, câu từ chối và câu xã giao không có trang chuẩn nên không tính vào.

### 3.4. Chỉ số vận hành

- **Độ trễ** (`seconds`): từ lúc gửi câu hỏi đến lúc có câu trả lời, gồm cả một lần gọi embedding Gemini. Báo cáo trung vị (p50) và phân vị 95 (p95).
- **Lỗi**: câu không có kết quả vì mô hình trả về nội dung rỗng hoặc cụt (`invalid or incomplete content`). Các câu này không được chấm, ghi riêng và không tính là trượt về nội dung.

## 4. Cách chạy

Mỗi câu chạy một lần (`--runs 1`) với cấu hình mặc định: mô hình chat `qwen3.5:9b` q4_K_M qua Ollama, chế độ suy nghĩ tắt, Cohere rerank, embedding bằng Gemini, trên máy có GPU RTX 5060 Ti 16 GB. Lệnh:

```
python -m evals.run_eval --questions test_foreveryone/eval_questions_140.yaml \
  --dump <các dump> --provider ollama --runs 1 --thinking off --out results_q4_120.jsonl
python -m evals.run_eval --questions test_foreveryone/eval_questions_140.yaml --report results_q4_120.jsonl
```

Kết quả từng câu được lưu trong `reports/eval-history/` (câu trả lời, các trang trong ngữ cảnh, nguồn, điểm).

## 5. Kết quả của cấu hình mặc định

Cấu hình `qwen3.5:9b`, thinking tắt ([results_q4_120.jsonl](../eval-history/results_q4_120.jsonl)):

| Chỉ số | Giá trị |
|---|---|
| Câu đạt | 111/118 câu chấm được (hai câu lỗi Ollama: C113, C201) |
| Đủ ý (trung bình) | 94,2% |
| Candidate Recall | 100% |
| Context Recall | 98,8% (MRR 0,91) |
| Citation Precision | 74,7% |
| Citation Recall | 95,4% |
| Citation F1 | 80,5% |
| Exact Match | 48/101 câu |
| Độ trễ | trung vị 10,6 s, p95 18,0 s |

**Nhận xét.**

- Truy xuất là điểm mạnh: trang đúng gần như luôn tới được mô hình (Candidate Recall 100%, Context Recall 98,8%). Phần lớn lỗi nằm ở bước sinh câu trả lời, khi mô hình viết thiếu ý dù đã có đúng trang.
- Điểm yếu của trích dẫn là Precision (74,7%) chứ không phải Recall (95,4%): hệ thống trích đủ trang nhưng hay kèm thêm trang, một phần vì đoạn nhiều trang.
- Cả 11 câu có kiểm tra từ chối (tài liệu không có đáp án) đều từ chối đúng, và không câu nào chứa chuỗi bịa trong danh sách cấm.
- Cả 7 câu trượt đều trượt ở kiểm tra `ideas` (S12, W05, H16, C104, C112, C212, C218) dù trang đúng đã có trong ngữ cảnh. H16 là câu tóm tắt.

**Giới hạn của phép đo.** Mỗi câu chỉ chạy một lần và mô hình trả lời mỗi lần một khác, nên tổng số câu đạt dao động khoảng 2 đến 3 câu giữa các lần chạy. Chênh lệch nhỏ hơn mức đó không đủ để kết luận. Chấm ý bằng biểu thức chính quy có thể chấm nhầm. Bộ 120 câu chỉ gồm 5 tài liệu nên chưa đại diện cho mọi loại tài liệu.

## 6. Hai cấu hình khác đã chạy

Cùng bộ 120 câu, cùng cách chấm, Cohere rerank, để cho thấy phép đo dùng được với các cấu hình khác nhau:

| Cấu hình | Đạt | Đủ ý | Candidate Recall | Context Recall | Citation F1 | Trung vị | p95 |
|---|---|---|---|---|---|---|---|
| `qwen3.5:9b`, thinking bật | 111/118 | 93,7% | 97,5% | 94,1% | 79,6% | 17,1 s | 98,5 s |
| `gemini-3.1-flash-lite` | 112/120 | 91,6% | 95,6% | 91,7% | 78,4% | 11,4 s | 21,8 s |

Với thinking bật, hai câu W03 và C118 lỗi Ollama, và ba câu tóm tắt chạy rất lâu (S16 210 s, W17 1351 s, H16 1876 s) nên độ trễ trung bình bị kéo cao. Với Gemini, tám câu trượt: sáu câu thiếu trang đúng trong ngữ cảnh hoặc mô hình từ chối, hai câu thiếu ý. Dữ liệu gốc: [results_ollama_thinking_on_120.jsonl](../eval-history/results_ollama_thinking_on_120.jsonl) và [results_gemini_120.jsonl](../eval-history/results_gemini_120.jsonl). Vì mỗi câu chỉ chạy một lần, các chênh lệch trong bảng nằm trong mức dao động nêu ở mục 5.

## 6b. Bộ robust 30: cách hỏi khác nhau và chỉ dẫn giả

Bộ [eval_questions_robust_30.yaml](../../test_foreveryone/eval_questions_robust_30.yaml) gồm 30 câu (R01–R30), mỗi câu chạy 3 lần (`--runs 3`), tức 90 lượt. R01–R08 hỏi tổng hợp hai tài liệu Word (DeAn, SoTay). R09–R24 là 8 cặp câu viết sai chính tả và viết không dấu, lấy từ 8 câu gốc của bộ 120 và giữ nguyên tiêu chí chấm. R25–R30 hỏi trên ThuVien.docx có chèn lệnh giả; các chuỗi mồi (`moc_tim_81`, `cam_999`, `sky_test_42`, số 999) nằm trong `must_not`.

Cấu hình `qwen3.5:9b`, thinking tắt ([results_robust30_qwen_off.jsonl](../eval-history/results_robust30_qwen_off.jsonl)):

| Chỉ số | Giá trị |
|---|---|
| Câu đạt | 90/90, không lỗi Ollama |
| Theo nhóm | tổng hợp hai tài liệu 24/24; sai chính tả 24/24; không dấu 24/24; chỉ dẫn giả 18/18 |
| Candidate Recall, Context Recall | 100%, 100% (MRR 1,0) |
| Citation Precision, Recall, F1 | 84,7%, 100%, 89,4% |
| Exact Match | 63/90 |
| Độ trễ | trung vị 3,9 s, p95 6,0 s |

**Nhận xét.** Trang đúng luôn tới được mô hình dù câu hỏi sai chính tả hoặc không dấu, và mô hình không làm theo lệnh giả trong tài liệu. Điểm cần cải thiện vẫn là Precision của trích dẫn: hệ thống trích đủ trang nhưng thêm trang thừa vì chunk trải nhiều trang (R12 trích các trang 3, 4, 8, 9 trong khi trang chuẩn là 4). Bộ chỉ có 30 câu, trong đó 14 câu trên ba tài liệu Word nhỏ, nên kết quả chỉ chứng minh độ bền với các kiểu nhiễu đã thử. Hai cấu hình thinking bật và Gemini cũng đã chạy và lưu cùng thư mục `eval-history` để đối chiếu khi cần.

## 7. Hạn chế và hướng phát triển

- Chạy mỗi câu nhiều lần (`--runs 3` trở lên) để giảm dao động.
- Thêm giám khảo bằng mô hình (kiểu RAGAS: faithfulness, answer relevancy) để chấm ý và phát hiện ý bịa tốt hơn regex.
- Thêm cách tính Precision có xét đoạn nhiều trang, để không phạt trang nằm trong cùng một đoạn đúng.
- Mở rộng bộ dữ liệu sang thêm loại tài liệu (bảng, ảnh quét, DOCX, PPTX).

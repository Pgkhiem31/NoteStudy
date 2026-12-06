# Prompt sửa lỗi định tuyến và luồng tóm tắt NoteStudy

Giao lần lượt từng prompt cho Claude CLI. Chỉ chuyển sang prompt sau khi prompt trước báo pytest đạt và đã ghi tiến độ vào `BLUEPRINT.md`.

---

## Prompt 0: Đo hiện trạng (không sửa mã)

```
Đọc AGENTS.md và BLUEPRINT.md. Tạo một mục tiến độ mới trong BLUEPRINT.md tên "Sửa định tuyến và luồng tóm tắt".

Không sửa mã. Hãy:
1. Chạy `pytest -q` và ghi kết quả thật (số đạt/lỗi) vào mục tiến độ.
2. Đọc graph/builder.py (route_query, read_overview, generate_grounded_answer), graph/state.py, prompts/router.md, prompts/rag_answer.md, retrieval/reranker.py, config/settings.py.
3. Xác nhận hoặc bác bỏ từng điểm sau, kèm file:dòng:
   - LLM router có thể trả retrieval_mode="overview" cho câu hỏi cụ thể mà không có lớp kiểm tra nào.
   - Luồng overview gọi LLM theo từng lô, chỉ lọc câu trùng y hệt, không có bước gộp.
   - rag_answer.md không cấm một lô kết luận "tài liệu không mô tả X".
   - RERANK_TOP_N mặc định 5 và reranker mặc định là NoOp khi thiếu khóa Cohere.
4. Ghi kết luận vào BLUEPRINT.md. Dừng lại và báo cáo.
```

## Prompt 1: Chặn router tự chọn overview

```
Đọc AGENTS.md, BLUEPRINT.md (mục "Sửa định tuyến và luồng tóm tắt"). Dùng skill ponytail.

Vấn đề: trong graph/builder.py, route_query nhận retrieval_mode từ LLM mà không kiểm tra. Mô hình nhỏ (qwen3:4b) hay gán "overview" cho câu hỏi cụ thể, làm câu trả lời thành danh sách ý trùng lặp theo trang.

Việc cần làm:
1. Sau khi LLM trả RouteDecision, chỉ giữ retrieval_mode="overview" nếu câu hỏi (đã chuẩn hóa, bỏ dấu nếu mã hiện có hàm chuẩn hóa thì tái dùng) chứa dấu hiệu toàn cục: tóm tắt, tổng quan, toàn bộ ý chính, các ý chính, dàn ý, đề cương, nội dung chính, summarize, summary, overview, outline, main ideas, key points. Nếu không, ép về "search". Ghi log khi ép (reason hoặc extra trong log_stage_event).
2. Sửa prompts/router.md: câu hỏi nêu chủ đề, sự kiện, khái niệm, số liệu cụ thể luôn là "search", kể cả khi hỏi hai chủ đề cùng lúc hoặc có chữ "toàn bộ". Thêm 2 ví dụ phản ví dụ.
3. Thêm test trong tests/: câu cụ thể mà LLM giả lập trả overview thì bị ép về search; câu "tóm tắt chương 2" vẫn giữ overview; regex fullmatch hiện có không bị ảnh hưởng.
4. Chạy `pytest -q`. Cập nhật BLUEPRINT.md: đã làm, kết quả test, việc tiếp theo.
```

## Prompt 2: Siết prompt của từng lô overview

```
Đọc AGENTS.md, BLUEPRINT.md. Dùng skill ponytail.

Vấn đề: khi có <overview_batch>true</overview_batch>, mỗi lô chỉ thấy một phần tài liệu nhưng vẫn viết được câu kiểu "tài liệu không mô tả X trong các phần hiện có".

Việc cần làm:
1. Sửa quy tắc 8 trong prompts/rag_answer.md: lô chỉ là một phần tài liệu; chỉ rút ý có trong lô và liên quan câu hỏi; tuyệt đối không nhận xét điều tài liệu thiếu hoặc không đề cập; nếu lô không có ý nào liên quan thì trả về danh sách rỗng (hoặc cơ chế insufficient_context hiện có, kiểm tra schema trong graph/state.py trước).
2. Trong builder.py, bỏ qua kết quả lô rỗng khi ghép câu trả lời (nếu chưa có).
3. Thêm test cho việc bỏ lô rỗng.
4. Chạy `pytest -q`. Cập nhật BLUEPRINT.md.
```

## Prompt 3: Thêm ngữ cảnh cho luồng tìm kiếm

```
Đọc AGENTS.md, BLUEPRINT.md. Dùng skill ponytail.

Vấn đề: RERANK_TOP_N=5 cùng NoOpReranker làm câu hỏi hai chủ đề thiếu đoạn trích.

Việc cần làm:
1. Đổi mặc định RERANK_TOP_N thành 8 trong config/settings.py và .env.example. Không sửa .env thật; báo cho tôi giá trị nên đặt.
2. Kiểm tra ngân sách context của Ollama (num_ctx 4096 trong BLUEPRINT) có chứa đủ 8 đoạn trích không. Nếu không đủ, đề xuất con số và dừng để hỏi tôi.
3. Cập nhật README nếu có bảng biến môi trường.
4. Chạy `pytest -q`. Cập nhật BLUEPRINT.md.
```

## Prompt 4: Bước gộp (reduce) cho luồng tóm tắt

```
Đọc AGENTS.md, BLUEPRINT.md. Dùng skill ponytail.

Vấn đề: luồng overview ghép kết quả các lô theo thứ tự trang, chỉ lọc câu trùng y hệt, nên ra 15-20 ý lặp và lạc đề.

Việc cần làm:
1. Sau khi có kết quả các lô, thêm một lần gọi LLM gộp: nhận danh sách ý kèm chunk_ids, gộp ý trùng nghĩa, nhóm theo chủ đề, tối đa 10 ý, mỗi ý giữ hợp các chunk_ids của các ý gốc. Dùng complete_structured với schema hiện có hoặc schema mới tối thiểu.
2. Prompt gộp đặt trong prompts/ (ví dụ overview_reduce.md), tải bằng load_prompt. Giữ đúng answer_language.
3. Nếu chỉ có một lô thì bỏ qua bước gộp.
4. Nếu bước gộp lỗi (JSON hỏng), rơi về kết quả ghép hiện tại và ghi log, không làm hỏng câu trả lời.
5. Test: nhiều lô có ý trùng nghĩa được gộp; trích dẫn vẫn ánh xạ đúng chunk thật; lỗi gộp thì fallback.
6. Chạy `pytest -q`. Cập nhật BLUEPRINT.md.
```

## Prompt 5: Tách mô hình theo vai trò (tùy chọn)

```
Đọc AGENTS.md, BLUEPRINT.md. Dùng skill ponytail.

Mục tiêu: cho phép router/rewrite dùng mô hình khác với bước sinh câu trả lời, và thử mô hình lớn hơn qwen3:4b.

Việc cần làm:
1. Thêm biến tùy chọn OLLAMA_ROUTER_MODEL (mặc định bằng OLLAMA_CHAT_MODEL) trong config/settings.py và .env.example. Router và rewrite dùng biến này, câu trả lời dùng OLLAMA_CHAT_MODEL. Không thêm gì nếu provider là Gemini.
2. Kiểm tra chế độ thinking của Qwen3 có lọt vào đầu ra JSON của complete_structured không; nếu có, tắt thinking cho các lời gọi có cấu trúc.
3. Không tự tải mô hình mới. Liệt kê lệnh `ollama pull` cho tôi chạy (ví dụ qwen3:8b) và yêu cầu VRAM.
4. Chạy `pytest -q`. Cập nhật BLUEPRINT.md.
```

## Prompt 6: Bộ câu hỏi đánh giá cố định

```
Đọc AGENTS.md, BLUEPRINT.md. Dùng skill ponytail.

Tạo bộ đánh giá nhỏ để so sánh trước/sau mỗi thay đổi:
1. Tạo tests/eval/questions.yaml với 20-30 câu chia nhóm: tra số liệu, câu hỏi nhiều đoạn, câu hỏi hai chủ đề, câu ngoài phạm vi, câu tóm tắt, câu theo sau (follow-up). Để trống phần đáp án mong đợi cho tôi điền theo tài liệu thật.
2. Viết một script nhỏ (ví dụ scripts/run_eval.py) gọi POST /ask cho từng câu với chat_provider gemini và ollama, lưu route, retrieval_mode, số trích dẫn và câu trả lời ra JSON để tôi so sánh. Không chấm điểm tự động bằng LLM.
3. Không đưa script này vào pytest mặc định.
4. Cập nhật BLUEPRINT.md, kèm hướng dẫn chạy.
```

## Ghi chú: embedding cục bộ (để sau, cần quyết định riêng)

Bước tạo embedding vẫn gọi Gemini và chỉ mục nằm trên Supabase, nên chọn Ollama chưa giữ tài liệu ở trên máy. Chuyển sang embedding cục bộ (như bge-m3) đổi số chiều vector, nên phải sửa schema SQL và lập chỉ mục lại toàn bộ. Chỉ giao việc này khi quyền riêng tư là mục tiêu.

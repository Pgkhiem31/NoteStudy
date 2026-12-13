# Danh sách thử tay

Đánh dấu `[x]` khi mục đạt. Mục nào không đạt thì ghi lại: bước đã làm, kết quả thấy được, mô hình đang dùng, ảnh chụp nếu có.

**Chuẩn bị:** backend (`python -m api.main`), Ollama với `qwen3.5:9b`, frontend (`cd frontend && npm run dev`), một tài khoản Google để thử. Nên có sẵn các tệp mẫu: một PDF nhiều trang (ví dụ Cẩm nang Lịch sử 12), một PDF có công thức (Chương 1 hoặc Chương 2), một DOCX và một PPTX.

## 1. Đăng nhập và Note

- [ ] Đăng nhập bằng Google, vào được trang danh sách Note.
- [ ] Tạo Note mới, đổi tên, xóa Note.
- [ ] Đăng xuất rồi đăng nhập lại: các Note vẫn còn.
- [ ] Dùng hai tài khoản khác nhau: tài khoản này không thấy Note của tài khoản kia.

## 2. Tải tài liệu

- [ ] Tải lên PDF, DOCX, PPTX: mỗi tệp có đúng logo PDF, Word, PowerPoint cạnh tên.
- [ ] Khi đang tải lên và đang lập chỉ mục: có thanh chạy qua lại và chữ trạng thái có hiệu ứng, không còn vòng xoay.
- [ ] Tệp đang chờ: thanh xám mờ dần rồi rõ lại.
- [ ] Mở Note có nhiều tệp: lúc đang tải danh sách hiện các dòng khung xám thay vì vòng xoay.
- [ ] Tệp lỗi: hiện chữ đỏ và các nút Thử lại, Xóa. Thử lại hoạt động.
- [ ] Bỏ chọn một tệp: câu hỏi sau đó không lấy nội dung từ tệp đó.
- [ ] Bật chế độ giảm chuyển động của hệ điều hành: các hiệu ứng đứng yên.

## 3. Hỏi đáp

- [ ] Ô chọn mô hình: bấm thì danh sách sổ lên, Ollama đứng đầu và được chọn sẵn. Chọn bằng phím mũi tên và Enter được, Escape đóng.
- [ ] Hỏi một câu có trong tài liệu: câu trả lời có trích nguồn, bấm vào nguồn thấy đúng đoạn văn và đúng trang.
- [ ] Hỏi một câu tài liệu không có (ví dụ "Thủ đô nước Pháp là gì?"): NoteStudy từ chối, không bịa.
- [ ] Hỏi câu nối tiếp ("Còn cái đó thì sao?"): hiểu đúng ngữ cảnh lượt trước.
- [ ] Hỏi bằng tiếng Anh: trả lời bằng tiếng Anh.
- [ ] Bấm nút gửi trong lúc đang trả lời: câu trả lời dừng và hiện "Bạn đã dừng câu trả lời này."
- [ ] Trạng thái "AI đang làm" là chữ có dải sáng chạy qua, không phải vòng xoay.
- [ ] Bật nút bộ não (suy nghĩ kỹ): câu trả lời chậm hơn nhưng vẫn đúng định dạng.
- [ ] Hỏi câu có công thức (ví dụ "Công thức đổi biến tích phân kép sang tọa độ cực là gì?"): công thức hiển thị đúng, không có chữ đỏ như `\bigint`.
- [ ] Tắt Ollama rồi hỏi: báo lỗi rõ ràng và có nút đổi sang Gemini.
- [ ] Đổi sang Gemini và hỏi lại: trả lời bình thường.
- [ ] Yêu cầu tóm tắt một tài liệu lớn (Cẩm nang Lịch sử 12): tóm tắt có ý từ cả phần cuối tài liệu.
- [ ] Tải lại trang: lịch sử hỏi đáp vẫn còn. Xóa lịch sử được.

## 4. Quiz

- [ ] Nhập số câu 1, 5, 10: tạo đúng số câu. Nếu mô hình tạo thiếu thì hiện "Đã tạo x/y".
- [ ] Nhập 0, 11 hoặc để trống: báo lỗi và khóa nút tạo.
- [ ] Chọn 2–3 tệp: câu hỏi phủ đủ các tệp, nguồn ghi đúng tệp và trang.
- [ ] Hiện từng câu một. Hàng số câu tròn ở trên.
- [ ] Chọn đáp án đúng: ô xanh có ✓, giải thích "Chính xác!" có nguồn. Số câu ở hàng trên chuyển xanh.
- [ ] Chọn đáp án sai: ô đỏ có ✕, đáp án đúng có ✓ xanh, giải thích "Chưa đúng.". Số câu chuyển đỏ.
- [ ] Bấm số câu ở hàng trên: nhảy đúng câu.
- [ ] "Bỏ qua" một câu: đến câu cuối thì nút "Xem kết quả" bị khóa cho đến khi làm hết.
- [ ] Màn kết quả: vòng điểm đúng số câu đúng. "Xem lại từ đầu" và "Làm lại" hoạt động.
- [ ] Làm dở rồi tải lại trang: mở lại nhảy tới câu chưa làm đầu tiên, các câu đã làm giữ màu.
- [ ] Làm bằng bàn phím (Tab, Enter): dùng được hết, trình đọc màn hình đọc câu hỏi mới khi chuyển câu.
- [ ] Bấm "Tạo quiz mới": câu hỏi khác lần trước.
- [ ] Quiz từ Chương 1 hoặc Chương 2: công thức hiển thị đúng.

## 5. Flashcard

- [ ] Nhập số thẻ 1, 10, 20 được. Nhập 0, 21 thì báo lỗi.
- [ ] Bấm thẻ: lật sang mặt sau có nhãn "Đáp án" và nguồn.
- [ ] Đang ở mặt sau mà sang thẻ khác: thẻ lật về mặt trước trước, không lộ đáp án thẻ mới.
- [ ] "Đánh dấu đã nhớ": thẻ có huy hiệu "Đã nhớ", thanh xanh dài thêm, nút chuyển xanh lá.
- [ ] Phím ← → chuyển thẻ khi đang ở khu thẻ.
- [ ] "Học lại": về thẻ đầu, bỏ hết dấu đã nhớ.
- [ ] Tải lại trang: vị trí thẻ và các thẻ đã nhớ vẫn còn.

## 6. Mindmap

- [ ] Tạo mindmap từ một tài liệu: các nhánh là chủ đề chính, đọc được.
- [ ] Bấm vào một nhánh: xem được nguồn.
- [ ] Tài liệu lớn (Lịch sử 12): có nhánh từ phần cuối tài liệu.
- [ ] Chọn nhiều tệp: có nhánh của từng tệp.

## 7. Bài ôn tập đã tạo

- [ ] Quiz, flashcard, mindmap đã tạo vẫn còn sau khi tải lại trang.
- [ ] Xóa một bài: hộp xác nhận hiện ra, xóa xong không còn trong danh sách.
- [ ] Tạo bằng Ollama và bằng Gemini đều được. Khi Ollama tắt thì báo lỗi rõ.

## 8. Gmail

Cần tài khoản Gmail thật và một người gửi thử.

- [ ] Kết nối Gmail: màn hình cấp quyền của Google hiện ra, cấp xong NoteStudy báo đã kết nối.
- [ ] Chọn người gửi cần theo dõi. Người gửi thử gửi một thư mới: NoteStudy tự đồng bộ và thông báo có thư mới.
- [ ] Thư từ người gửi không được chọn: không bị lấy về.
- [ ] Hỏi "Hạn nộp bài là khi nào?": trả lời đúng và trích đúng thư. Câu hỏi nối tiếp hiểu được ngữ cảnh.
- [ ] Thư có tệp PDF đính kèm: nội dung tệp đọc được khi hỏi.
- [ ] Soạn thư trả lời: bản nháp có chữ ký và các chỗ trống cần điền. Ngày không có trong thư gốc được đánh dấu cần kiểm tra.
- [ ] Gửi khi còn chỗ trống chưa điền: bị chặn.
- [ ] Duyệt rồi sửa bản nháp: phải duyệt lại mới gửi được.
- [ ] Gửi thư: người nhận nhận được đúng một thư, nằm đúng chuỗi trả lời trong Gmail.
- [ ] Gửi thư kèm tệp: người nhận nhận được tệp.
- [ ] Thu hồi quyền NoteStudy trong tài khoản Google rồi đồng bộ: NoteStudy báo cần kết nối lại, không lặp lỗi mãi.
- [ ] Mất mạng hoặc Ollama tắt trong lúc đồng bộ: báo lỗi rõ, các thư đã có không mất.

## 9. Giao diện chung

- [ ] Thu nhỏ cửa sổ cỡ điện thoại: thư viện tài liệu mở thành ngăn kéo, nút đủ lớn để bấm, không bị tràn ngang.
- [ ] Chỉ dùng bàn phím: đi được hết các nút, ô chọn mô hình, quiz, flashcard.
- [ ] Dòng nhắc "NoteStudy có thể mắc sai sót" hiện dưới mỗi câu trả lời.

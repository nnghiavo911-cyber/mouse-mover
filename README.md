# Mouse Mover (macOS)

App giao diện (Tkinter) tự động di chuyển chuột, cuộn trang, chuyển ứng dụng / cửa sổ / tab theo thời gian đặt sẵn.

## Tính năng
- Đặt khoảng thời gian, độ lệch ngẫu nhiên, thời gian tự dừng
- Kiểu chạy: theo chu kỳ hoặc ngẫu nhiên
- Di chuyển chuột trong cửa sổ app đang bật, cuộn trang
- Danh sách app: tick = KHÔNG chuyển qua app đó; chỉ chuyển qua app đang mở và có cửa sổ
- Bấm Bắt đầu là mở ngay 1 app được phép; tự quay lại app nếu lỡ rơi về desktop/Finder
- Chuyển cửa sổ/tab cả 2 chiều; app chỉ có 1 cửa sổ/tab thì giữ nguyên, không về desktop
- Bỏ qua tab/cửa sổ theo từ khoá tiêu đề
- Quy tắc riêng cho CapCut: tự chọn ngẫu nhiên project có sẵn (hoặc vị trí tự ghi), Space phát/dừng, quay lại đoạn trước/chạy ngược, xong mỗi lượt thì luân phiên đổi project ↔ sang app khác đang mở (hoặc chỉ một trong hai)
- Cuộn cửa sổ cài đặt bằng touchpad hoặc con lăn chuột
- Tự cập nhật từ GitHub

## Cài trên máy mới
Cần Python 3.10+ (cài từ python.org, khuyên dùng 3.13). Mở Terminal:
```bash
cd ~/Documents
git clone https://github.com/TEN_GITHUB/mouse-mover.git
cd mouse-mover
bash install.sh
```
Repo đã Public nên không cần đăng nhập GitHub để clone hay cập nhật.

Sau đó mở app bằng **Desktop → Mouse Mover.command**.
Cấp quyền: System Settings → Privacy & Security → Accessibility → bật cho Terminal.

## Cập nhật
- Mỗi lần mở bằng `Mouse Mover.command`, app tự kéo bản mới nhất từ GitHub.
- Hoặc bấm nút **⟳ Cập nhật** trong app.

## Phát hành bản mới (trên máy đang sửa code)
Tăng `VERSION` trong `mouse_mover_app.py`, rồi:
```bash
git add .
git commit -m "Mô tả thay đổi"
git push
```

## Khác
- `mouse_mover.py` là bản dòng lệnh đơn giản (`python3 mouse_mover.py -h`).
- Cài đặt được lưu ở `~/.mouse_mover.json` (không đưa lên GitHub).

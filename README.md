# Mouse Mover (macOS)

App giao diện (Tkinter) tự động di chuyển chuột, cuộn trang, chuyển ứng dụng / cửa sổ / tab theo thời gian đặt sẵn.

## Tính năng
- Đặt khoảng thời gian, độ lệch ngẫu nhiên, thời gian tự dừng
- Kiểu chạy: theo chu kỳ hoặc ngẫu nhiên
- Di chuyển chuột trong cửa sổ app đang bật, cuộn trang
- Chọn app được phép chuyển qua (hoặc loại trừ), chỉ chuyển qua app đang mở
- Bỏ qua tab/cửa sổ theo từ khoá tiêu đề
- Quy tắc riêng cho CapCut: mở project đã ghi vị trí, Space phát/dừng, đổi project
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
Repo private: khi được hỏi, nhập tên GitHub và dán **token** làm mật khẩu (macOS lưu lại trong Keychain, lần sau không hỏi nữa).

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

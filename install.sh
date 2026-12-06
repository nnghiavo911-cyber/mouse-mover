#!/bin/bash
# Cài Mouse Mover và tạo "Mouse Mover.command" trên Desktop.
# Mỗi lần mở bằng file đó, app tự kéo bản mới nhất từ GitHub rồi mới chạy.
set -e

DIR="$(cd "$(dirname "$0")" && pwd)"

# Tìm Python mới (bỏ qua Python 3.9 có sẵn của Apple vì không cài được pyobjc)
PY=""
for v in 3.13 3.12 3.14 3.15 3.11 3.10; do
    if command -v "python$v" >/dev/null 2>&1; then PY="$(command -v "python$v")"; break; fi
done
if [ -z "$PY" ]; then
    PY="$(command -v python3 || true)"
    if [ -z "$PY" ] || [ "$PY" = "/usr/bin/python3" ]; then
        echo "Chưa có Python mới. Hãy cài Python 3.13 từ python.org rồi chạy lại: bash install.sh"
        exit 1
    fi
fi
echo "Dùng Python: $PY"

echo "Cài thư viện…"
"$PY" -m pip install -q --upgrade -r "$DIR/requirements.txt"

LAUNCHER="$HOME/Desktop/Mouse Mover.command"
cat > "$LAUNCHER" <<EOF
#!/bin/bash
cd "$DIR"
echo "Đang kiểm tra bản mới…"
if GIT_TERMINAL_PROMPT=0 git pull --ff-only -q 2>/dev/null; then
    "$PY" -m pip install -q -r requirements.txt >/dev/null 2>&1
    echo "Đã là bản mới nhất."
else
    echo "Không tự cập nhật được (mất mạng, hoặc repo Private chưa đăng nhập git). Chạy bản hiện có."
fi
"$PY" "$DIR/mouse_mover_app.py"
EOF
chmod +x "$LAUNCHER"

echo ""
echo "Xong! Mở app bằng: Desktop > Mouse Mover.command"
echo "Nhớ bật quyền: System Settings > Privacy & Security > Accessibility > Terminal"

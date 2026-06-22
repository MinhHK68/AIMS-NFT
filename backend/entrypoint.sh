#!/bin/sh

# 1. Đợi file deployment.json được tạo ra từ blockchain container
echo "⏳ Đang chờ thông tin deploy từ blockchain container..."
while [ ! -f /shared/deployment.json ]; do
  sleep 1.5
done
echo "🟢 Đã tìm thấy file deployment.json!"

# 2. Đọc địa chỉ contract từ file json bằng Python
export CONTRACT_ADDRESS=$(python -c "import json; print(json.load(open('/shared/deployment.json'))['contractAddress'])")
echo "📝 Cấu hình CONTRACT_ADDRESS thành công: $CONTRACT_ADDRESS"

# 3. Khởi động Flask Server
echo "🚀 Đang chạy Flask Server..."
# Chạy trực tiếp python app.py (thích hợp cho môi trường local phát triển)
python app.py

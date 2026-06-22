FROM python:3.10-slim

# Cài đặt git (cần để pip cài đặt thư viện CLIP) và curl để kiểm tra kết nối mạng
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 1. Cài đặt PyTorch CPU trước để tận dụng Docker cache (dung lượng tải lớn)
RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu

# 2. Cài đặt CLIP trực tiếp từ kho lưu trữ GitHub của OpenAI
RUN pip install --no-cache-dir git+https://github.com/openai/CLIP.git

# 3. Tải và cache sẵn mô hình CLIP ViT-B/32 ở bước build container để tối ưu tốc độ runtime
RUN python -c "import clip; clip.load('ViT-B/32', device='cpu')"

# 4. Sao chép và cài đặt các thư viện Python khác
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Sao chép toàn bộ mã nguồn backend
COPY . .

# Phân quyền chạy cho script khởi động
RUN chmod +x entrypoint.sh

# Mở cổng API/Frontend Flask
EXPOSE 5000

ENTRYPOINT ["./entrypoint.sh"]

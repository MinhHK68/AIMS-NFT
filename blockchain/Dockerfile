FROM node:18-slim

# Cài đặt các công cụ mạng cơ bản để kiểm tra cổng kết nối
RUN apt-get update && apt-get install -y curl netcat-openbsd && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Sao chép package.json và cài đặt dependencies trước để tối ưu hóa Docker layer cache
COPY package*.json ./
RUN npm install

# Sao chép toàn bộ mã nguồn blockchain
COPY . .

# Phân quyền chạy cho script khởi động
RUN chmod +x entrypoint.sh

# Cổng mặc định của Hardhat Node
EXPOSE 8545

ENTRYPOINT ["./entrypoint.sh"]

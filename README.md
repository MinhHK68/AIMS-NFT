# AIMS-NFT — AI-powered Minting & Verification Studio

**AIMS-NFT** là một nền tảng **Đúc (Mint) và Xác thực NFT ERC-721** tiên tiến chạy trên môi trường Dockerized. Điểm đặc biệt của hệ thống là việc ứng dụng **Trí tuệ nhân tạo (AI)** và các giải pháp **Khử trùng lặp dữ liệu (Deduplication)** nhằm ngăn chặn tuyệt đối việc đúc các NFT trùng lặp về mặt nội dung hoặc có sự tương đồng cao về mặt thị giác (đã qua chỉnh sửa màu sắc, cắt cúp, chèn logo...).

Dự án được thiết kế dưới dạng **Docker Compose hoàn chỉnh**, giúp triển khai nhanh chóng trên môi trường local (sử dụng mạng Blockchain Ganache có lưu trữ trạng thái) và dễ dàng cấu hình chuyển đổi lên mạng Ethereum Testnet Sepolia thật.

---

## 🌟 Tính năng Nổi bật & Công nghệ cốt lõi

### 1. Hệ thống Chống đúc trùng lặp bằng AI (Semantic Deduplication)
Để đảm bảo tính độc nhất của mỗi tác phẩm nghệ thuật số trước khi đúc thành NFT, hệ thống áp dụng **3 lớp bảo vệ chống trùng lặp** trước khi cho phép giao dịch ghi lên Blockchain:

* 🛡️ **Lớp 1: Mã băm nhị phân (SHA-256)**
  - Phát hiện các tệp ảnh giống nhau tuyệt đối 100% về mặt dữ liệu nhị phân (khớp chính xác từng byte).
* 🛡️ **Lớp 2: Perceptual Hashing (pHash, dHash, aHash)**
  - Co nhỏ ảnh về kích thước $8 \times 8$, chuyển ảnh sang hệ xám (grayscale) và tính toán tần số ảnh.
  - Sử dụng khoảng cách Hamming (Hamming Distance) để so sánh. Phát hiện ảnh tương tự dù có thay đổi nhẹ định dạng (JPEG sang PNG), độ phân giải hoặc kích thước file.
* 🛡️ **Lớp 3: Trí tuệ nhân tạo (AI CLIP Semantic Embedding)**
  - Tích hợp mô hình học sâu **CLIP (Contrastive Language-Image Pre-training - Kiến trúc ViT-B/32)** phát triển bởi OpenAI.
  - Trích xuất một vector đặc trưng ngữ nghĩa gồm 512 chiều mô tả nội dung bức ảnh.
  - Sử dụng **Độ tương đồng Cosine (Cosine Similarity)** để đo lường độ giống nhau về mặt ngữ nghĩa hình ảnh. Phát hiện chính xác ảnh đã bị chỉnh sửa cố ý: **thay đổi tông màu, lật ngược ảnh, cắt cúp góc, chèn chữ/logo đè lên, hoặc vẽ thêm chi tiết**.

### 2. Đóng gói Docker hoàn chỉnh & Tối ưu hóa hiệu năng
* Toàn bộ các dịch vụ được đóng gói độc lập trong container, giúp hệ thống hoạt động không phụ thuộc vào hệ điều hành hay các thư viện cài đặt cục bộ trên máy chủ.
* **Tối ưu hóa AI trên CPU**: Mạng nơ-ron CLIP được cấu hình chạy mượt mà trên CPU mà không cần GPU chuyên dụng.
* **Layer Caching thông minh**: Mô hình AI CLIP được tải sẵn trực tiếp vào Docker Image trong quá trình build giúp giảm thời gian khởi động container xuống chỉ còn **vài giây** ở các lần chạy sau.

### 3. Đúc NFT ERC-721 & Lưu trữ IPFS Cloud
* **IPFS Pinning (Pinata)**: Ảnh hợp lệ và Metadata JSON tiêu chuẩn của NFT (bao gồm tên, mô tả, hash SHA-256 gốc và các thuộc tính) được đẩy lên mạng lưới lưu trữ phi tập trung toàn cầu IPFS thông qua Pinata Cloud.
* **Offline Transaction Signing**: Server backend sử dụng khóa bí mật cấu hình sẵn để ký giao dịch offline và gửi lên blockchain, giúp người dùng không cần trực tiếp trả phí gas từ ví của họ khi đúc (Gasless Minting cho người dùng cuối).

### 4. Local Block Explorer & Bộ sưu tập trực quan
* **Custom Explorer (`/tx/<tx_hash>`)**: Giao diện Dark Mode đẹp mắt để tra cứu trực tiếp các thông số giao dịch thực tế từ blockchain Ganache cục bộ (Gas đã dùng, block number, địa chỉ ví gửi nhận, trạng thái giao dịch).
* **Quản lý Bộ sưu tập**: Tab Gallery hiển thị toàn bộ các tác phẩm đã đúc kèm pop-up xem chi tiết thuộc tính metadata và ảnh gốc từ cổng IPFS Gateway.

---

## 🏗️ Kiến trúc Hệ thống & Luồng hoạt động

```
                  ┌──────────────────────────────────────────┐
                  │          Giao diện AIMS-NFT              │
                  │        http://localhost:5000             │
                  └────────────────────┬─────────────────────┘
                                       │ (HTTP API Requests)
                                       ▼
        ┌──────────────────────────────────────────────────────────────┐
        │                     BACKEND (Flask App)                      │
        │  - Phục vụ Giao diện (index.html) & Xử lý API                │
        │  - Kiểm tra trùng lặp AI (CLIP Cosine Sim + pHash)           │
        │  - Đẩy dữ liệu ảnh & metadata JSON lên IPFS Pinata           │
        └──────────────┬──────────────────────────────┬────────────────┘
                       │                              │
                       │ (Đọc ABI & Contract Address) │ (Ký & gửi Transaction)
                       ▼                              ▼
        ┌──────────────────────────────┐   ┌───────────────────────────┐
        │        THƯ MỤC CHIA SẺ       │   │   BLOCKCHAIN (Ganache)    │
        │           /shared            │   │  - Node EVM Local (8545)  │
        │  - deployment.json           │   │  - Persistent State (lưu  │
        │  - ImageNFT.abi.json         │   │    dữ liệu blockchain vào │
        │  - minted_hashes.json (DB)   │   │    shared/ganache_db)     │
        └──────────────────────────────┘   └───────────────────────────┘
```

1. **Dịch vụ Blockchain (`aims-nft-blockchain-node`)**:
   - Sử dụng **Ganache CLI v7** khởi tạo một mạng EVM cục bộ.
   - Thư mục cơ sở dữ liệu blockchain được mount vào `shared/ganache_db` giúp giữ nguyên toàn bộ lịch sử giao dịch và các NFT đã đúc kể cả khi tắt máy hay restart Docker.
   - Biên dịch và deploy Smart Contract `ImageNFT.sol` ở lần chạy đầu tiên.

2. **Dịch vụ Backend (`aims-nft-backend-server`)**:
   - Chạy ứng dụng Flask kết hợp thư viện Web3.py.
   - Đồng bộ hóa trạng thái contract thông qua các tệp tin ABI và cấu hình chia sẻ trong thư mục `/shared`.
   - Lưu trữ danh sách NFT đã đúc vào file DB gọn nhẹ TinyDB (`minted_hashes.json`).

---

## 🚀 Hướng dẫn Cài đặt & Khởi động Step-by-Step

### Yêu cầu hệ thống
* Máy tính đã cài đặt **[Docker Desktop](https://www.docker.com/products/docker-desktop/)** (Windows / macOS / Linux).
* Docker Desktop phải ở trạng thái đang hoạt động (Engine running).

---

### Bước 1: Chuẩn bị mã nguồn và Môi trường
1. Tải thư mục dự án về máy tính của bạn.
2. Tạo tệp cấu hình **`.env`** tại thư mục gốc của dự án bằng cách sao chép từ tệp mẫu:
   ```powershell
   cp .env.example .env
   ```
3. Mở tệp **`.env`** vừa tạo và điền mã JWT Pinata của bạn:
   ```env
   # Đăng nhập vào https://app.pinata.cloud/ -> API Keys -> Tạo khóa và lấy JWT
   PINATA_JWT=eyJhbGciOiJIUzI1NiIsInR5cCI6...
   ```
   *(Các thông số khác như Private Key thử nghiệm đã được điền sẵn mặc định để chạy thử local)*.

---

### Bước 2: Khởi động hệ thống bằng Docker Compose
1. Mở Terminal (PowerShell / Command Prompt) tại thư mục dự án.
2. Chạy lệnh khởi động duy nhất:
   ```powershell
   docker compose up --build -d
   ```
3. Hệ thống sẽ tiến hành tải các Layer, cài đặt thư viện và khởi chạy hai container:
   - `aims-nft-blockchain-node` (Cổng 8545)
   - `aims-nft-backend-server` (Cổng 5000)
   *Lưu ý: Lần đầu chạy có thể mất 2-3 phút để tải mô hình AI CLIP từ OpenAI. Các lần khởi động tiếp theo chỉ mất **3-5 giây**.*

4. Xác nhận các dịch vụ đã hoạt động bằng lệnh:
   ```powershell
   docker ps
   ```

---

### Bước 3: Trải nghiệm và Sử dụng Hệ thống
1. Mở trình duyệt web và truy cập địa chỉ: **[http://localhost:5000](http://localhost:5000)**.
2. **Nhập địa chỉ ví Ethereum nhận NFT**: Bạn có thể dùng địa chỉ ví cá nhân (Metamask) hoặc địa chỉ ví thử nghiệm có sẵn của hệ thống (ví dụ: `0x70997970C51812dc3A010C7d01b50e0d17dc79C8`).
3. **Chọn ảnh**:
   - **Tải ảnh lên**: Kéo thả hoặc nhấp vào khung nét đứt để chọn tệp ảnh (`.png`, `.jpg`, `.webp`...).
   - **Dán link ảnh**: Chuyển sang tab dán link, nhập liên kết ảnh công khai (hoặc link chia sẻ Google Drive bất kỳ ở chế độ Public) và bấm "Tải ảnh".
4. Bấm **✦ Mint NFT**: Giao diện hiển thị tiến trình xác thực AI chống trùng lặp, đẩy dữ liệu lên IPFS và gửi giao dịch đúc lên Blockchain.
5. **Duyệt Bộ sưu tập**: Chuyển sang tab **Bộ sưu tập** để xem toàn bộ NFT đã được đúc thành công và bấm vào từng thẻ ảnh để xem chi tiết Metadata của chúng.

---

## ⚙️ Cấu hình Nâng cao (Chuyển sang Testnet Sepolia thật)

Nếu bạn muốn đúc NFT trên mạng blockchain Ethereum Sepolia thật:
1. Mở file `.env` và cập nhật khóa bí mật ví cá nhân của bạn (ví chứa ETH Sepolia testnet):
   ```env
   PRIVATE_KEY=your_private_key_here
   ```
2. Cập nhật RPC URL mạng Sepolia (từ Infura / Alchemy):
   ```env
   SEPOLIA_RPC_URL=https://eth-sepolia.g.alchemy.com/v2/your-api-key
   ```
3. Deploy hợp đồng lên Sepolia và điền địa chỉ hợp đồng đó vào file `.env`:
   ```env
   CONTRACT_ADDRESS=0x...
   ```
4. Đổi link Explorer sang Etherscan Sepolia để kiểm tra giao dịch thật:
   ```env
   EXPLORER_URL_TEMPLATE=https://sepolia.etherscan.io/tx/{tx_hash}
   ```
5. Khởi động lại hệ thống:
   ```powershell
   docker compose down
   docker compose up -d
   ```

#!/bin/sh

# 1. Khởi chạy Ganache Node dưới nền với cơ sở dữ liệu lưu trữ tại /shared/ganache_db
echo "🚀 Khởi động Ganache Local Node với lưu trữ state..."
npx ganache --host 0.0.0.0 --port 8545 --database.dbPath /shared/ganache_db --wallet.mnemonic "test test test test test test test test test test test junk" &
NODE_PID=$!

# 2. Chờ cho đến khi Node khởi động xong (cổng 8545 sẵn sàng)
echo "⏳ Đang chờ local blockchain sẵn sàng..."
while ! nc -z localhost 8545; do
  sleep 1
done
echo "🟢 Local blockchain đã hoạt động!"

# 3. Biên dịch Smart Contract
echo "📦 Đang biên dịch Smart Contract..."
npx hardhat compile

# 4. Deploy Smart Contract (chỉ chạy nếu chưa được deploy trước đó)
if [ ! -f "/shared/deployment.json" ]; then
  echo "🚀 Đang deploy Smart Contract lên localhost..."
  npx hardhat run scripts/deploy.js --network localhost
else
  CONTRACT_ADDR=$(node -e "try { console.log(JSON.parse(require('fs').readFileSync('/shared/deployment.json')).contractAddress); } catch(e) { console.log('Unknown'); }")
  echo "📝 Contract đã được deploy từ trước tại địa chỉ: $CONTRACT_ADDR. Bỏ qua bước deploy để giữ trạng thái cũ."
fi

# 5. Sao chép và trích xuất ABI sang thư mục chia sẻ (/shared)
if [ -d "/shared" ]; then
  echo "📤 Đang xuất ABI sang thư mục chia sẻ (/shared/ImageNFT.abi.json)..."
  node -e "
    const fs = require('fs');
    if (fs.existsSync('artifacts/contracts/ImageNFT.sol/ImageNFT.json')) {
      const contract = JSON.parse(fs.readFileSync('artifacts/contracts/ImageNFT.sol/ImageNFT.json'));
      fs.writeFileSync('/shared/ImageNFT.abi.json', JSON.stringify(contract.abi, null, 2));
      console.log('✅ Xuất ABI thành công!');
    } else {
      console.error('❌ Không tìm thấy file build artifact của Hardhat!');
    }
  "
else
  echo "⚠️ Không tìm thấy thư mục chia sẻ /shared để lưu ABI."
fi

# 6. Giữ container chạy và hiển thị logs của Ganache Node
echo "📄 Đang stream logs của blockchain..."
wait $NODE_PID

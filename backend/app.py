"""
app.py  –  Flask backend for AIMS-NFT.
"""

import base64
import datetime
import json
import logging
import os
import re
import sys
from functools import wraps

import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory, redirect
from flask_cors import CORS
from tinydb import TinyDB
from web3 import Web3
try:
    from web3.middleware import ExtraDataToPOAMiddleware
except ImportError:
    from web3.middleware import geth_poa_middleware as ExtraDataToPOAMiddleware

from core import (
    MAX_FILE_SIZE_BYTES,
    build_metadata,
    compute_all_hashes,
    compute_image_embedding,
    compute_sha256,
    cosine_similarity,
    phash_distance,
    phash_to_bytes32,
    upload_image_to_pinata,
    upload_metadata_to_pinata,
    validate_image_bytes,
)

# ── Bootstrap ─────────────────────────────────────────────────────────────────
load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s – %(message)s",
)
logger = logging.getLogger(__name__)

# ── Env vars ──────────────────────────────────────────────────────────────────
def _require_env(key):
    val = os.environ.get(key)
    if not val:
        logger.critical("Missing required env var: %s", key)
        sys.exit(1)
    return val

PRIVATE_KEY       = _require_env("PRIVATE_KEY")
SEPOLIA_RPC_URL   = _require_env("SEPOLIA_RPC_URL")
CONTRACT_ADDRESS  = _require_env("CONTRACT_ADDRESS")
CONTRACT_ABI_PATH = os.environ.get("CONTRACT_ABI_PATH", "ImageNFT.abi.json")
ALLOWED_ORIGIN    = os.environ.get("ALLOWED_ORIGIN", "http://localhost:5000")
_require_env("PINATA_JWT")

# ── Database ──────────────────────────────────────────────────────────────────
# Lưu trữ database tại thư mục chia sẻ để tránh mất dữ liệu khi container khởi động lại
DB_PATH = os.environ.get("DB_PATH", "/shared/minted_hashes.json" if os.path.exists("/shared") else "minted_hashes.json")
db           = TinyDB(DB_PATH)
HashTable    = db.table("hashes")
GalleryTable = db.table("gallery")

SIMILARITY_THRESHOLD = 0.80
PHASH_THRESHOLD      = 10

# ── Block Explorer Configuration ──────────────────────────────────────────────
EXPLORER_URL_TEMPLATE = os.environ.get(
    "EXPLORER_URL_TEMPLATE", "https://sepolia.etherscan.io/tx/{tx_hash}"
)

def get_explorer_url(tx_hash: str) -> str:
    return EXPLORER_URL_TEMPLATE.format(tx_hash=tx_hash)

# ── Web3 ──────────────────────────────────────────────────────────────────────
w3 = Web3(Web3.HTTPProvider(SEPOLIA_RPC_URL))
w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)

if not w3.is_connected():
    logger.critical("Cannot connect to Ethereum node at %s", SEPOLIA_RPC_URL)
    sys.exit(1)

account       = w3.eth.account.from_key(f"0x{PRIVATE_KEY}")
OWNER_ADDRESS = account.address
logger.info("Backend wallet: %s", OWNER_ADDRESS)

try:
    with open(CONTRACT_ABI_PATH) as f:
        contract_abi = json.load(f)
except FileNotFoundError:
    logger.critical("ABI file not found: %s", CONTRACT_ABI_PATH)
    sys.exit(1)

contract = w3.eth.contract(
    address=Web3.to_checksum_address(CONTRACT_ADDRESS),
    abi=contract_abi,
)
logger.info("Contract loaded at %s", CONTRACT_ADDRESS)

# ── Flask app ─────────────────────────────────────────────────────────────────
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_FILE_SIZE_BYTES
CORS(app, origins=[ALLOWED_ORIGIN])

# ── Serve frontend ────────────────────────────────────────────
FRONTEND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)))

@app.route("/")
def index():
    return send_from_directory(FRONTEND_DIR, "index.html")

# ── Helpers ───────────────────────────────────────────────────────────────────
def is_similar_image_minted(new_hashes: dict, new_embedding: list):
    for record in HashTable.all():
        # Layer 1: perceptual hash
        matches = 0
        for ht in ["phash", "dhash", "ahash"]:
            if ht in record and ht in new_hashes:
                if phash_distance(new_hashes[ht], record[ht]) < PHASH_THRESHOLD:
                    matches += 1
        if matches >= 2:
            return record
        # Layer 2: CLIP embedding
        if "embedding" in record:
            try:
                stored = record["embedding"]
                if len(stored) != len(new_embedding):
                    continue
                if cosine_similarity(new_embedding, stored) > SIMILARITY_THRESHOLD:
                    return record
            except Exception:
                continue
    return None

def _mint_on_chain(recipient: str, phash_hex: str, token_uri: str) -> str:
    image_hash_bytes32 = phash_to_bytes32(phash_hex)
    recipient_cs       = Web3.to_checksum_address(recipient)

    try:
        est_gas   = contract.functions.mintNFT(
            recipient_cs, image_hash_bytes32, token_uri
        ).estimate_gas({"from": OWNER_ADDRESS})
        gas_limit = int(est_gas * 1.25)
    except Exception as e:
        raise RuntimeError(f"Gas estimation failed: {e}") from e

    nonce        = w3.eth.get_transaction_count(OWNER_ADDRESS)
    
    # Một số mạng local (như Hardhat) có thể không hỗ trợ baseFeePerGas nếu dùng cấu hình cũ.
    # Ta xử lý fallback nếu không lấy được baseFee.
    try:
        latest_block = w3.eth.get_block("latest")
        base_fee     = latest_block.get("baseFeePerGas", w3.to_wei(2, "gwei"))
    except Exception:
        base_fee     = w3.to_wei(2, "gwei")

    priority_fee = w3.to_wei(2, "gwei")
    max_fee      = base_fee * 2 + priority_fee

    # Lấy chainId động từ node blockchain (Local = 31337, Sepolia = 11155111,...)
    chain_id = w3.eth.chain_id

    txn = contract.functions.mintNFT(
        recipient_cs, image_hash_bytes32, token_uri
    ).build_transaction({
        "chainId":              chain_id,
        "gas":                  gas_limit,
        "maxFeePerGas":         max_fee,
        "maxPriorityFeePerGas": priority_fee,
        "nonce":                nonce,
        "from":                 OWNER_ADDRESS,
    })

    signed  = w3.eth.account.sign_transaction(txn, private_key=f"0x{PRIVATE_KEY}")
    raw_tx  = getattr(signed, "raw_transaction", None) or getattr(signed, "rawTransaction", None)
    tx_hash = w3.eth.send_raw_transaction(raw_tx)
    tx_hex  = tx_hash.hex()
    logger.info("Transaction broadcast: %s", tx_hex)

    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=180)
    if receipt["status"] != 1:
        raise RuntimeError(f"Transaction reverted: {tx_hex}")

    logger.info("NFT minted ✓  txHash=%s  block=%d", tx_hex, receipt["blockNumber"])
    return tx_hex

# ── Decorator: validate uploaded image ───────────────────────────────────────
def require_valid_image(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "image" not in request.files:
            return jsonify({"error": "No 'image' field in the request."}), 400

        uploaded = request.files["image"]
        filename = uploaded.filename or ""
        ext      = os.path.splitext(filename)[1].lower()

        if ext not in {".jpg", ".jpeg", ".png", ".gif", ".webp"}:
            return jsonify({"error": f"File extension '{ext}' is not allowed."}), 415

        file_bytes = uploaded.read()

        if not file_bytes:
            return jsonify({"error": "Uploaded file is empty."}), 400
        if len(file_bytes) > MAX_FILE_SIZE_BYTES:
            return jsonify({"error": "File too large (max 5 MB)."}), 413

        try:
            detected_mime = validate_image_bytes(file_bytes)
        except ValueError as e:
            return jsonify({"error": str(e)}), 415

        logger.info("File accepted: %s  %d bytes  %s", filename, len(file_bytes), detected_mime)
        request.validated_image_bytes    = file_bytes
        request.validated_image_filename = filename
        request.validated_mime_type      = detected_mime
        return f(*args, **kwargs)
    return wrapper

# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/health")
def health():
    return jsonify({
        "status": "ok", 
        "wallet": OWNER_ADDRESS,
        "connected": w3.is_connected(),
        "chain_id": w3.eth.chain_id if w3.is_connected() else None
    })


@app.route("/gallery")
def get_gallery():
    items = GalleryTable.all()
    items.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    return jsonify({"success": True, "items": items})


@app.route("/tx/<tx_hash>")
def view_transaction(tx_hash):
    if not w3.is_connected():
        return "Not connected to blockchain", 500
    try:
        chain_id = w3.eth.chain_id
        if chain_id == 11155111: # Sepolia
            return redirect(f"https://sepolia.etherscan.io/tx/{tx_hash}")
        elif chain_id == 1: # Mainnet
            return redirect(f"https://etherscan.io/tx/{tx_hash}")
            
        # Với local blockchain (Hardhat Node), ta tự hiển thị trang thông tin giao dịch
        tx = w3.eth.get_transaction(tx_hash)
        receipt = w3.eth.get_transaction_receipt(tx_hash)
        
        tx_data = {
            "hash": tx_hash,
            "block_number": receipt["blockNumber"],
            "from_addr": tx["from"],
            "to_addr": tx["to"] or receipt["contractAddress"] or "Khởi tạo Contract",
            "gas_used": receipt["gasUsed"],
            "gas_price": f"{w3.from_wei(tx['gasPrice'], 'gwei')} Gwei",
            "status": "Thành công" if receipt["status"] == 1 else "Thất bại",
            "value": f"{w3.from_wei(tx['value'], 'ether')} ETH",
            "nonce": tx["nonce"],
        }
        
        html_content = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <title>Local Block Explorer</title>
            <style>
                body {{
                    background: #080810;
                    color: #eeeef5;
                    font-family: 'Space Grotesk', sans-serif;
                    padding: 40px;
                    margin: 0;
                }}
                .container {{
                    max-width: 800px;
                    margin: 0 auto;
                    background: #0f0f1a;
                    border: 1px solid #ffffff12;
                    border-radius: 12px;
                    padding: 30px;
                    box-shadow: 0 4px 20px rgba(0,0,0,0.5);
                }}
                h1 {{
                    font-size: 24px;
                    margin-bottom: 20px;
                    color: #6c5ce7;
                    border-bottom: 1px solid #ffffff12;
                    padding-bottom: 10px;
                }}
                .row {{
                    display: flex;
                    padding: 12px 0;
                    border-bottom: 1px solid #ffffff05;
                }}
                .label {{
                    width: 200px;
                    color: #6b6b8a;
                    font-weight: bold;
                    font-size: 14px;
                }}
                .value {{
                    flex: 1;
                    font-family: 'JetBrains Mono', monospace;
                    word-break: break-all;
                    font-size: 14px;
                }}
                .status-Thành_công {{
                    color: #00b894;
                }}
                .status-Thất_bại {{
                    color: #d63031;
                }}
                .back-btn {{
                    display: inline-block;
                    margin-top: 20px;
                    padding: 10px 20px;
                    background: #16162a;
                    color: #eeeef5;
                    text-decoration: none;
                    border-radius: 6px;
                    border: 1px solid #ffffff12;
                    font-size: 14px;
                }}
                .back-btn:hover {{
                    background: #6c5ce7;
                    border-color: #6c5ce7;
                }}
            </style>
        </head>
        <body>
            <div class="container">
                <h1>Local Block Explorer — Chi tiết Giao dịch</h1>
                <div class="row">
                    <div class="label">Transaction Hash</div>
                    <div class="value">{tx_data['hash']}</div>
                </div>
                <div class="row">
                    <div class="label">Trạng thái</div>
                    <div class="value status-Thành_công">{tx_data['status']}</div>
                </div>
                <div class="row">
                    <div class="label">Block Number</div>
                    <div class="value">{tx_data['block_number']}</div>
                </div>
                <div class="row">
                    <div class="label">Người gửi (From)</div>
                    <div class="value">{tx_data['from_addr']}</div>
                </div>
                <div class="row">
                    <div class="label">Người nhận (To)</div>
                    <div class="value">{tx_data['to_addr']}</div>
                </div>
                <div class="row">
                    <div class="label">Giá trị (Value)</div>
                    <div class="value">{tx_data['value']}</div>
                </div>
                <div class="row">
                    <div class="label">Gas đã dùng</div>
                    <div class="value">{tx_data['gas_used']}</div>
                </div>
                <div class="row">
                    <div class="label">Gas Price</div>
                    <div class="value">{tx_data['gas_price']}</div>
                </div>
                <div class="row">
                    <div class="label">Nonce</div>
                    <div class="value">{tx_data['nonce']}</div>
                </div>
                <a href="/" class="back-btn">← Quay lại trang chủ</a>
            </div>
        </body>
        </html>
        """
        return html_content
    except Exception as e:
        return f"Không tìm thấy thông tin giao dịch hoặc lỗi: {str(e)}", 404



@app.route("/fetch-image", methods=["POST"])
def fetch_image():
    data = request.get_json()
    if not data or not data.get("url"):
        return jsonify({"error": "Thiếu trường 'url'."}), 400

    url = data["url"].strip()

    # Convert Google Drive links
    gd1 = re.search(r"drive\.google\.com/file/d/([a-zA-Z0-9_-]+)", url)
    gd2 = re.search(r"drive\.google\.com/open\?id=([a-zA-Z0-9_-]+)", url)
    if gd1:
        url = f"https://drive.google.com/uc?export=download&id={gd1.group(1)}"
    elif gd2:
        url = f"https://drive.google.com/uc?export=download&id={gd2.group(1)}"

    if not url.startswith(("http://", "https://")):
        return jsonify({"error": "URL không hợp lệ."}), 400

    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0",
            "Accept":     "image/*,*/*;q=0.8",
        }
        resp = requests.get(url, headers=headers, timeout=15,
                            stream=True, allow_redirects=True)
        resp.raise_for_status()

        content_type = resp.headers.get("Content-Type", "")
        if not content_type.startswith("image/"):
            return jsonify({"error": "URL không trỏ đến ảnh hợp lệ."}), 415

        chunks, total = [], 0
        for chunk in resp.iter_content(8192):
            total += len(chunk)
            if total > MAX_FILE_SIZE_BYTES:
                return jsonify({"error": "Ảnh quá lớn (tối đa 5MB)."}), 413
            chunks.append(chunk)
        file_bytes = b"".join(chunks)

        validate_image_bytes(file_bytes)

        # Determine filename
        mime_clean = content_type.split(";")[0].strip()
        ext_map    = {"image/jpeg":".jpg","image/png":".png","image/gif":".gif","image/webp":".webp"}
        ext        = ext_map.get(mime_clean, ".jpg")

        cd       = resp.headers.get("Content-Disposition", "")
        cd_match = re.search(r'filename[^;=\n]*=([\'"]?)([^\'";\n]+)\1', cd)
        if cd_match:
            filename = cd_match.group(2).strip()
            if not any(filename.lower().endswith(e) for e in ext_map.values()):
                filename += ext
        else:
            raw = url.split("/")[-1].split("?")[0]
            filename = raw if any(raw.lower().endswith(e) for e in ext_map.values()) else f"image{ext}"

        return jsonify({
            "success":  True,
            "b64":      base64.b64encode(file_bytes).decode(),
            "mime":     mime_clean,
            "filename": filename,
            "size":     len(file_bytes),
        })

    except requests.exceptions.RequestException as e:
        return jsonify({"error": f"Không tải được ảnh: {e}"}), 502
    except Exception as e:
        logger.error("fetch_image error: %s", e, exc_info=True)
        return jsonify({"error": str(e)}), 500


@app.route("/mint", methods=["POST"])
@require_valid_image
def mint():
    recipient = request.form.get("recipient", "").strip()
    if not recipient:
        return jsonify({"error": "Missing 'recipient' address field."}), 400
    if not Web3.is_address(recipient):
        return jsonify({"error": f"Invalid Ethereum address: {recipient}"}), 400

    file_bytes = request.validated_image_bytes
    filename   = request.validated_image_filename

    # Step 1: hashing
    try:
        image_hash_sha256 = compute_sha256(file_bytes)
        all_hashes        = compute_all_hashes(file_bytes)
        image_hash_phash  = all_hashes["phash"]
        image_embedding   = compute_image_embedding(file_bytes)
    except Exception as e:
        return jsonify({"error": str(e)}), 400

    # Step 2: duplicate check
    similar = is_similar_image_minted(all_hashes, image_embedding)
    if similar:
        return jsonify({
            "error":        "Ảnh này (hoặc ảnh tương tự) đã được mint trước đó.",
            "detail":       f"Trùng với NFT: tx={similar['tx_hash']}, file='{similar['filename']}'",
            "existing_tx":  similar["tx_hash"],
            "etherscan_url": get_explorer_url(similar['tx_hash']),
        }), 409

    # Step 3: upload to IPFS
    try:
        ipfs_image_uri = upload_image_to_pinata(file_bytes, filename, image_hash_sha256)
    except RuntimeError as e:
        return jsonify({"error": "Failed to upload image to IPFS.", "detail": str(e)}), 502

    metadata = build_metadata(image_hash_sha256, ipfs_image_uri, filename)
    try:
        token_uri = upload_metadata_to_pinata(metadata, filename)
    except RuntimeError as e:
        return jsonify({"error": "Failed to upload metadata to IPFS.", "detail": str(e)}), 502

    # Step 4: mint on chain
    try:
        tx_hash = _mint_on_chain(recipient, image_hash_phash, token_uri)
    except RuntimeError as e:
        return jsonify({"error": "Minting failed.", "detail": str(e)}), 500

    # Step 5: save to DB
    ts = datetime.datetime.utcnow().isoformat()
    HashTable.insert({
        "phash":     all_hashes["phash"],
        "dhash":     all_hashes["dhash"],
        "ahash":     all_hashes["ahash"],
        "sha256":    image_hash_sha256,
        "embedding": image_embedding,
        "tx_hash":   tx_hash,
        "filename":  filename,
        "recipient": recipient,
        "timestamp": ts,
    })
    GalleryTable.insert({
        "tx_hash":   tx_hash,
        "etherscan": get_explorer_url(tx_hash),
        "sha256":    image_hash_sha256,
        "ipfs_image": ipfs_image_uri,
        "token_uri": token_uri,
        "recipient": recipient,
        "filename":  filename,
        "timestamp": ts,
    })

    return jsonify({
        "success":           True,
        "tx_hash":           tx_hash,
        "etherscan_url":     get_explorer_url(tx_hash),
        "image_hash_sha256": image_hash_sha256,
        "image_hash_phash":  image_hash_phash,
        "ipfs_image":        ipfs_image_uri,
        "token_uri":         token_uri,
        "recipient":         recipient,
    }), 200


@app.errorhandler(413)
def too_large(_):
    return jsonify({"error": "File too large (max 5 MB)."}), 413

@app.errorhandler(405)
def method_not_allowed(_):
    return jsonify({"error": "Method not allowed."}), 405


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)

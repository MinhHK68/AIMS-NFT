"""
core.py  –  Core logic: hashing, IPFS upload, image validation, AI embedding.
"""

import hashlib
import io
import json
import logging
import os
from typing import Optional

import imagehash
import numpy as np
import requests
from PIL import Image
from requests.exceptions import RequestException

logger = logging.getLogger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────
PINATA_API_URL_FILE = "https://api.pinata.cloud/pinning/pinFileToIPFS"
PINATA_API_URL_JSON = "https://api.pinata.cloud/pinning/pinJSONToIPFS"
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB

_EXT_MIME_MAP = {
    ".jpg":  "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png":  "image/png",
    ".gif":  "image/gif",
    ".webp": "image/webp",
}

IMAGE_MAGIC_BYTES = {
    b"\xff\xd8\xff":        "image/jpeg",
    b"\x89PNG\r\n\x1a\n":  "image/png",
    b"GIF87a":              "image/gif",
    b"GIF89a":              "image/gif",
    b"RIFF":                "image/webp",
}

# ── CLIP model (lazy load) ────────────────────────────────────────────────────
_clip_model      = None
_clip_preprocess = None

def _get_clip_model():
    global _clip_model, _clip_preprocess
    if _clip_model is None:
        import clip, torch
        device = "cuda" if torch.cuda.is_available() else "cpu"
        _clip_model, _clip_preprocess = clip.load("ViT-B/32", device=device)
        _clip_model.eval()
        logger.info("CLIP model loaded on %s", device)
    return _clip_model, _clip_preprocess

# ── SHA-256 ───────────────────────────────────────────────────────────────────
def compute_sha256(file_bytes: bytes) -> str:
    if not file_bytes:
        raise ValueError("Cannot hash an empty file")
    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        raise ValueError(f"File too large (max {MAX_FILE_SIZE_BYTES} bytes)")
    digest = hashlib.sha256(file_bytes).hexdigest()
    logger.info("SHA-256 computed: %s", digest)
    return digest

# ── Perceptual hashes ─────────────────────────────────────────────────────────
def compute_all_hashes(file_bytes: bytes) -> dict:
    image = Image.open(io.BytesIO(file_bytes)).convert("RGB")
    return {
        "phash": str(imagehash.phash(image, hash_size=16)),
        "dhash": str(imagehash.dhash(image, hash_size=16)),
        "ahash": str(imagehash.average_hash(image, hash_size=16)),
    }

def phash_distance(h1: str, h2: str) -> int:
    return imagehash.hex_to_hash(h1) - imagehash.hex_to_hash(h2)

def phash_to_bytes32(phash_hex: str) -> bytes:
    padded = phash_hex.ljust(64, '0')
    return bytes.fromhex(padded)

# ── CLIP embedding ────────────────────────────────────────────────────────────
def compute_image_embedding(file_bytes: bytes) -> list:
    import torch
    model, preprocess = _get_clip_model()
    device = next(model.parameters()).device
    image  = Image.open(io.BytesIO(file_bytes)).convert("RGB")
    tensor = preprocess(image).unsqueeze(0).to(device)
    with torch.no_grad():
        emb = model.encode_image(tensor)
    vec = emb.squeeze().cpu().numpy().astype(float)
    vec = vec / np.linalg.norm(vec)
    return vec.tolist()

def cosine_similarity(v1: list, v2: list) -> float:
    a, b = np.array(v1), np.array(v2)
    return float(np.dot(a, b))

# ── Validation ────────────────────────────────────────────────────────────────
def validate_image_bytes(file_bytes: bytes) -> str:
    for magic, mime in IMAGE_MAGIC_BYTES.items():
        if file_bytes.startswith(magic):
            if mime == "image/webp" and file_bytes[8:12] != b"WEBP":
                continue
            return mime
    raise ValueError("File content does not match any allowed image format.")

def _validate_filename(filename: str) -> None:
    basename = os.path.basename(filename)
    if basename != filename:
        raise ValueError("Filename must not contain directory separators.")
    ext = os.path.splitext(basename)[1].lower()
    if ext not in _EXT_MIME_MAP:
        raise ValueError(f"File extension '{ext}' is not allowed.")

def _mime_from_filename(filename: str) -> str:
    return _EXT_MIME_MAP.get(os.path.splitext(filename)[1].lower(), "application/octet-stream")

# ── Pinata helpers ────────────────────────────────────────────────────────────
def _pinata_headers(json_mode=False) -> dict:
    jwt = os.environ.get("PINATA_JWT")
    if not jwt:
        raise RuntimeError("PINATA_JWT environment variable is not set.")
    h = {"Authorization": f"Bearer {jwt}"}
    if json_mode:
        h["Content-Type"] = "application/json"
    return h

def upload_image_to_pinata(file_bytes: bytes, filename: str, image_hash: str) -> str:
    _validate_filename(filename)
    meta = json.dumps({"name": f"NFT Image – {filename}", "keyvalues": {"sha256": image_hash}})
    opts = json.dumps({"cidVersion": 1})
    files = {
        "file":            (filename, file_bytes, _mime_from_filename(filename)),
        "pinataMetadata":  (None, meta),
        "pinataOptions":   (None, opts),
    }
    try:
        r = requests.post(PINATA_API_URL_FILE, files=files,
                          headers=_pinata_headers(False), timeout=30)
        r.raise_for_status()
    except RequestException as e:
        raise RuntimeError(f"Pinata image upload failed: {e}") from e
    cid = r.json().get("IpfsHash")
    if not cid:
        raise RuntimeError("Pinata response did not contain IpfsHash")
    uri = f"ipfs://{cid}"
    logger.info("Image pinned to IPFS: %s", uri)
    return uri

def build_metadata(image_hash: str, ipfs_image_uri: str, filename: str,
                   description: Optional[str] = None) -> dict:
    return {
        "name":        f"Image NFT – {filename}",
        "description": description or f"On-chain NFT for image '{filename}'.",
        "image":       ipfs_image_uri,
        "attributes":  [
            {"trait_type": "SHA-256 Hash", "value": image_hash},
            {"trait_type": "Source File",  "value": filename},
        ],
    }

def upload_metadata_to_pinata(metadata: dict, token_name: str) -> str:
    payload = {
        "pinataContent":  metadata,
        "pinataMetadata": {"name": f"NFT Metadata – {token_name}"},
        "pinataOptions":  {"cidVersion": 1},
    }
    try:
        r = requests.post(PINATA_API_URL_JSON, json=payload,
                          headers=_pinata_headers(True), timeout=30)
        r.raise_for_status()
    except RequestException as e:
        raise RuntimeError(f"Pinata metadata upload failed: {e}") from e
    cid = r.json().get("IpfsHash")
    if not cid:
        raise RuntimeError("Pinata metadata response did not contain IpfsHash")
    uri = f"ipfs://{cid}"
    logger.info("Metadata pinned to IPFS: %s", uri)
    return uri

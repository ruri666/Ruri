"""Audio attachments over the iLink CDN media protocol."""

import base64
import hashlib
import secrets
from urllib.parse import urlencode, urlsplit
from urllib.request import Request

from .speech import transcode


CDN = "https://novac2c.cdn.weixin.qq.com/c2c"


def cdn_request(opener, url, data=None):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.port not in (443, None) or parsed.username or parsed.password
            or not (parsed.hostname or "").endswith(".cdn.weixin.qq.com")):
        raise ValueError("Unexpected WeChat media server")
    headers = {"Content-Type": "application/octet-stream"} if data is not None else {}
    return opener.open(Request(url, data=data, headers=headers), timeout=20)


def crypt(data, key, *, encrypt):
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    cipher = Cipher(algorithms.AES(key), modes.ECB())
    if encrypt:
        padder = padding.PKCS7(128).padder()
        transform = cipher.encryptor()
        return transform.update(padder.update(data) + padder.finalize()) + transform.finalize()
    transform = cipher.decryptor()
    unpadder = padding.PKCS7(128).unpadder()
    return unpadder.update(transform.update(data) + transform.finalize()) + unpadder.finalize()


def upload_audio(opener, api, account, wav):
    audio = transcode(wav, "-ac", "1", "-codec:a", "libmp3lame", "-b:a", "64k", "-f", "mp3")
    key = secrets.token_bytes(16)
    filekey = secrets.token_hex(16)
    encrypted = crypt(audio, key, encrypt=True)
    upload = api("getuploadurl", account=account, data={
        "base_info": {"channel_version": "0.4.0"},
        "filekey": filekey, "media_type": 3, "to_user_id": account["peer"],
        "rawsize": len(audio), "rawfilemd5": hashlib.md5(audio, usedforsecurity=False).hexdigest(),
        "filesize": len(encrypted), "no_need_thumb": True, "aeskey": key.hex(),
    })
    url = upload.get("upload_full_url") or f"{CDN}/upload?" + urlencode({
        "encrypted_query_param": upload["upload_param"], "filekey": filekey})
    with cdn_request(opener, url, encrypted) as response:
        download_param = response.headers.get("x-encrypted-param")
    if not download_param:
        raise OSError("WeChat CDN did not confirm upload")
    return {"type": 4, "file_item": {"file_name": "语音回复.mp3", "len": str(len(audio)), "media": {
        "encrypt_query_param": download_param, "aes_key": base64.b64encode(key.hex().encode()).decode(),
        "encrypt_type": 1,
    }}}

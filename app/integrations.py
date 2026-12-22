"""Optional external integrations. Provider failures fall back to human review."""
import base64, hashlib, json, re
import httpx
from app.config import settings

async def check_url_reputation(url: str) -> dict:
    if not settings.virustotal_api_key:
        return {"configured": False, "verdict": "unknown", "reason": "provider_not_configured"}
    encoded = base64.urlsafe_b64encode(url.encode()).decode().strip("=")
    async with httpx.AsyncClient(timeout=12) as client:
        response = await client.get("https://www.virustotal.com/api/v3/urls/" + encoded, headers={"x-apikey": settings.virustotal_api_key})
        if response.status_code == 404:
            return {"configured": True, "verdict": "unknown", "reason": "not_yet_scanned"}
        response.raise_for_status()
        stats = response.json().get("data", {}).get("attributes", {}).get("last_analysis_stats", {})
    flagged = int(stats.get("malicious", 0)) + int(stats.get("suspicious", 0))
    return {"configured": True, "verdict": "flagged" if flagged else "no_detection", "stats": stats}

async def inspect_image_bytes(content: bytes, mime_type: str = "image/jpeg") -> dict:
    if not (settings.vision_api_key and settings.vision_base_url and settings.vision_model):
        return {"configured": False, "verdict": "review", "reason": "vision_provider_not_configured"}
    encoded = base64.b64encode(content).decode()
    payload = {"model": settings.vision_model, "temperature": 0, "max_tokens": 180, "messages": [
      {"role": "system", "content": "Classify clear group-safety risks only. Do not identify people. Return JSON: verdict allow, review, harmful and a short neutral reason. Uncertainty means review."},
      {"role": "user", "content": [{"type": "text", "text": "Assess this image for clearly harmful or scam-related content."}, {"type": "image_url", "image_url": {"url": "data:" + mime_type + ";base64," + encoded}}]}]}
    async with httpx.AsyncClient(timeout=25) as client:
        response = await client.post(settings.vision_base_url.rstrip("/") + "/chat/completions", headers={"Authorization": "Bearer " + settings.vision_api_key}, json=payload)
        response.raise_for_status()
        raw = response.json()["choices"][0]["message"]["content"]
    match = re.search(r"\\{.*\\}", raw, re.S)
    if not match: return {"configured": True, "verdict": "review", "reason": "invalid_provider_response"}
    data = json.loads(match.group(0)); verdict = str(data.get("verdict", "review")).lower()
    if verdict not in {"allow", "review", "harmful"}: verdict = "review"
    return {"configured": True, "verdict": verdict, "reason": str(data.get("reason", ""))[:240]}

async def cache_client():
    if not settings.redis_url: return None
    try:
        from redis.asyncio import Redis
        client = Redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2)
        await client.ping(); return client
    except Exception: return None

async def send_outage_alert(message: str) -> bool:
    if not settings.monitor_alert_webhook: return False
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.post(settings.monitor_alert_webhook, json={"text": message, "content": message})
            response.raise_for_status()
        return True
    except Exception: return False

async def inspect_telegram_photo(file_id: str) -> dict:
    if not (settings.vision_api_key and settings.vision_base_url and settings.vision_model):
        return {"configured": False, "verdict": "review", "reason": "vision_provider_not_configured"}
    if not settings.telegram_bot_token:
        return {"configured": True, "verdict": "review", "reason": "telegram_not_configured"}
    async with httpx.AsyncClient(timeout=20) as client:
        meta = await client.get("https://api.telegram.org/bot" + settings.telegram_bot_token + "/getFile", params={"file_id": file_id})
        meta.raise_for_status()
        path = meta.json()["result"]["file_path"]
        image_response = await client.get("https://api.telegram.org/file/bot" + settings.telegram_bot_token + "/" + path)
        image_response.raise_for_status()
        mime = image_response.headers.get("content-type", "image/jpeg").split(";")[0]
        return await inspect_image_bytes(image_response.content, mime)

async def shared_duplicate_seen(chat_id: int, digest: str, ttl_seconds: int = 900) -> bool | None:
    client = await cache_client()
    if client is None:
        return None
    try:
        key = "guardian:duplicate:" + str(chat_id) + ":" + digest
        inserted = await client.set(key, "1", ex=ttl_seconds, nx=True)
        return not bool(inserted)
    except Exception:
        return None
    finally:
        await client.aclose()

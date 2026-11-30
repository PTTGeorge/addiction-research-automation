"""
Typefully API v2 integration.

Flow per paper:
  1. GET /v2/social-sets/ to find the account's social_set_id (cached per run)
  2. POST /v2/social-sets/{id}/media/upload to get a presigned S3 URL
  3. PUT the image bytes to S3
  4. POST /v2/social-sets/{id}/drafts with text + media_id
  5. Return private_url for the email button

Falls back to the intent URL (text only) if the API key is absent or any step fails.
"""

from __future__ import annotations

import os
import time
import logging
import requests

logger = logging.getLogger(__name__)

BASE = "https://api.typefully.com"

_social_set_id_cache: str | None = None

# Circuit breaker: once the account is rate-limited, stop hammering the API for
# the rest of the run and fall back to intent URLs. Reset per process.
_rate_limited = False


def reset_rate_limit():
    """Clear the circuit breaker (e.g. after waiting out a 429 window)."""
    global _rate_limited
    _rate_limited = False

MIME_TO_EXT = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
}

PLATFORMS = ["x", "linkedin", "bluesky"]


def _auth(api_key: str) -> dict:
    return {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}


def _get_social_set_id(api_key: str) -> str:
    global _social_set_id_cache
    if _social_set_id_cache:
        return _social_set_id_cache
    r = requests.get(f"{BASE}/v2/social-sets", headers=_auth(api_key), timeout=10)
    r.raise_for_status()
    data = r.json()
    sets = data.get("results", data) if isinstance(data, dict) else data
    if not sets:
        raise ValueError("No social sets found in Typefully account")
    _social_set_id_cache = sets[0]["id"]
    logger.info(f"Typefully social_set_id: {_social_set_id_cache}")
    return _social_set_id_cache


def _upload_image(social_set_id: str, image_url: str, api_key: str) -> str:
    """Download figure from CDN, upload to Typefully S3. Returns media_id."""
    img_r = requests.get(image_url, timeout=20,
                         headers={"User-Agent": "Mozilla/5.0"})
    img_r.raise_for_status()

    content_type = img_r.headers.get("Content-Type", "image/jpeg").split(";")[0].strip()
    ext = MIME_TO_EXT.get(content_type, ".jpg")
    file_name = f"figure{ext}"

    # Get presigned S3 upload URL
    up_r = requests.post(
        f"{BASE}/v2/social-sets/{social_set_id}/media/upload",
        json={"file_name": file_name},
        headers=_auth(api_key),
        timeout=10,
    )
    up_r.raise_for_status()
    data = up_r.json()
    media_id: str = data["media_id"]
    upload_url: str = data["upload_url"]

    # Upload bytes to S3 (presigned URL is self-authenticating; no extra headers)
    s3_r = requests.put(
        upload_url,
        data=img_r.content,
        timeout=30,
    )
    s3_r.raise_for_status()
    logger.info(f"Typefully image uploaded: {media_id}")
    return media_id


def _build_platforms_payload(text: str, media_ids: list[str]) -> dict:
    """Build the platforms object for the draft API call."""
    post = {"text": text}
    if media_ids:
        post["media_ids"] = media_ids

    return {p: {"enabled": True, "posts": [post]} for p in PLATFORMS}


def create_draft(text: str, image_url: str | None = None, api_key: str | None = None) -> str | None:
    """
    Create a Typefully draft with text and optional image.
    Returns private_url (direct edit link) or None on failure.
    """
    global _rate_limited
    api_key = api_key or os.getenv("TYPEFULLY_API_KEY")
    if not api_key:
        return None
    if _rate_limited:
        return None  # circuit breaker tripped earlier this run

    try:
        social_set_id = _get_social_set_id(api_key)

        media_ids: list[str] = []
        if image_url:
            try:
                media_ids.append(_upload_image(social_set_id, image_url, api_key))
            except Exception as e:
                logger.warning(f"Typefully image upload failed (draft will be text-only): {e}")

        payload = {
            "platforms": _build_platforms_payload(text, media_ids),
        }

        draft_r = requests.post(
            f"{BASE}/v2/social-sets/{social_set_id}/drafts",
            json=payload,
            headers=_auth(api_key),
            timeout=15,
        )
        # Retry only for "media still processing" (a few seconds after S3 upload).
        # For rate limits, trip the circuit breaker — one backoff, then give up for
        # the whole run so we don't waste minutes retrying a depleted quota.
        for attempt in range(3):
            if draft_r.ok:
                break
            logger.warning(f"Typefully draft error {draft_r.status_code}: {draft_r.text[:300]}")
            if draft_r.status_code == 400 and "still processing" in draft_r.text:
                wait = (attempt + 1) * 5
                logger.info(f"Media still processing, retrying in {wait}s...")
                time.sleep(wait)
            elif draft_r.status_code == 429:
                _rate_limited = True
                logger.warning(
                    "Typefully rate limit hit. Disabling Typefully for the rest of "
                    "this run; remaining papers fall back to intent URLs."
                )
                return None
            else:
                break  # non-retryable error
            draft_r = requests.post(
                f"{BASE}/v2/social-sets/{social_set_id}/drafts",
                json=payload,
                headers=_auth(api_key),
                timeout=15,
            )
        draft_r.raise_for_status()
        private_url = draft_r.json().get("private_url")
        logger.info(f"Typefully draft created: {private_url}")
        return private_url

    except Exception as e:
        logger.warning(f"Typefully draft creation failed: {e}")
        return None

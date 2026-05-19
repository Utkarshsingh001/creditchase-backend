"""Upload credit report PDFs to AWS S3 (optional — skips if bucket not configured)."""
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv


def _reload_env():
    load_dotenv(Path(__file__).parent / ".env", override=True)

try:
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError
except ImportError:
    boto3 = None
    BotoCoreError = ClientError = Exception


def is_s3_enabled() -> bool:
    _reload_env()
    return bool(os.getenv("S3_BUCKET_NAME") and boto3)


def _client():
    if not boto3:
        raise RuntimeError("boto3 not installed. Run: pip install boto3")
    kwargs = {}
    region = os.getenv("AWS_REGION", "ap-south-1")
    kwargs["region_name"] = region
    endpoint = os.getenv("S3_ENDPOINT_URL")
    if endpoint:
        kwargs["endpoint_url"] = endpoint
    return boto3.client("s3", **kwargs)


def _safe_filename(name: str) -> str:
    base = re.sub(r"[^\w.\-]", "_", name or "report.pdf")[:120]
    return base if base.lower().endswith(".pdf") else f"{base}.pdf"


def build_s3_key(phone: str, original_filename: str) -> str:
    prefix = (os.getenv("S3_REPORTS_PREFIX") or "reports/").strip("/")
    now = datetime.now(timezone.utc)
    phone_digits = re.sub(r"\D", "", phone)[-10:] or "unknown"
    unique = uuid.uuid4().hex[:12]
    safe = _safe_filename(original_filename)
    return f"{prefix}/{now:%Y/%m}/{phone_digits}_{unique}_{safe}"


def upload_report_pdf(content: bytes, phone: str, original_filename: str) -> dict:
    """
    Upload PDF bytes to S3.
    Returns {"s3_key": "...", "bucket": "..."} or raises on failure.
    """
    bucket = os.getenv("S3_BUCKET_NAME")
    if not bucket:
        return {"s3_key": None, "bucket": None}

    if not boto3:
        raise RuntimeError("boto3 required for S3 uploads")

    key = build_s3_key(phone, original_filename)
    client = _client()

    try:
        client.put_object(
            Bucket=bucket,
            Key=key,
            Body=content,
            ContentType="application/pdf",
            ServerSideEncryption="AES256",
            Metadata={
                "phone": re.sub(r"\D", "", phone)[-10:],
                "original_filename": _safe_filename(original_filename),
            },
        )
    except (ClientError, BotoCoreError) as e:
        raise RuntimeError(f"S3 upload failed: {e}") from e

    return {"s3_key": key, "bucket": bucket}


def get_presigned_url(s3_key: str, expires_in: int = 3600) -> str | None:
    """Generate a temporary download URL (for admin/support use later)."""
    bucket = os.getenv("S3_BUCKET_NAME")
    if not bucket or not s3_key or not boto3:
        return None
    try:
        return _client().generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": s3_key},
            ExpiresIn=expires_in,
        )
    except (ClientError, BotoCoreError):
        return None

"""Object storage clients and browser URLs for cloud and local deployments."""

from urllib.parse import quote

import boto3
from botocore.config import Config

from app.config import settings


def s3_client(*, browser=False):
    endpoint = settings.S3_ENDPOINT_URL
    if not endpoint:
        return boto3.client("s3", region_name=settings.AWS_REGION)

    return boto3.client(
        "s3",
        region_name=settings.AWS_REGION,
        endpoint_url=settings.S3_BROWSER_ENDPOINT_URL if browser else endpoint,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


def presign(client, operation, **kwargs):
    if settings.S3_ENDPOINT_URL:
        client = s3_client(browser=True)
    return client.generate_presigned_url(operation, **kwargs)


def asset_url(key: str) -> str:
    if settings.S3_ENDPOINT_URL:
        endpoint = settings.S3_BROWSER_ENDPOINT_URL.rstrip("/")
        return f"{endpoint}/{settings.S3_BUCKET_NAME}/{quote(key, safe='/{}')}"
    return f"https://{settings.AWS_CLOUDFRONT_DOMAIN}/{key}"

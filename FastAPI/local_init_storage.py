"""Initialize the local Compose storage buckets before the API starts."""

import json
import time

from botocore.exceptions import EndpointConnectionError

from app.config import settings
from app.storage import s3_client


def main():
    client = s3_client()
    for attempt in range(30):
        try:
            buckets = {bucket["Name"] for bucket in client.list_buckets()["Buckets"]}
            break
        except EndpointConnectionError:
            if attempt == 29:
                raise
            time.sleep(2)

    for bucket in (settings.S3_BUCKET_RAW, settings.S3_BUCKET_NAME):
        if bucket not in buckets:
            client.create_bucket(Bucket=bucket)
        client.put_bucket_cors(
            Bucket=bucket,
            CORSConfiguration={"CORSRules": [{
                "AllowedOrigins": [settings.FRONTEND_URL],
                "AllowedMethods": ["GET", "HEAD", "PUT"],
                "AllowedHeaders": ["*"],
                "ExposeHeaders": ["ETag"],
            }]},
        )

    # Only the prefixes previously served by CloudFront need direct public reads.
    assets = settings.S3_BUCKET_NAME
    policy = {
        "Version": "2012-10-17",
        "Statement": [{
            "Effect": "Allow",
            "Principal": "*",
            "Action": "s3:GetObject",
            "Resource": [
                f"arn:aws:s3:::{assets}/tiles/*",
                f"arn:aws:s3:::{assets}/profile-pictures/*",
            ],
        }],
    }
    client.put_bucket_policy(Bucket=assets, Policy=json.dumps(policy))


if __name__ == "__main__":
    main()

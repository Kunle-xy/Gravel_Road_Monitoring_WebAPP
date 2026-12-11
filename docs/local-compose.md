# Run GravelRoad Iowa on localhost

## Start without the model weights

Run these commands from the repository root with Docker and Docker Compose v2. This starts the dashboard, uploads, and map tile generation with the analysis worker disabled.

```bash
docker compose up --build -d --wait --scale analysis-worker=0
docker compose ps -a
```

Open [http://localhost:3000](http://localhost:3000). The first build downloads container images, Python and Node packages, and the frontend fonts. The running stack uses local PostgreSQL, Redis, and SeaweedFS. It uses the same API and Celery workflows as the hosted app. The published ports bind to loopback. The API is also available at [http://localhost:18000/docs](http://localhost:18000/docs). Set `LOCAL_API_PORT` and rebuild if that port is occupied.

## Sign in

Register at [http://localhost:3000](http://localhost:3000) with any valid email address, then sign in with the same address and password. Local Compose activates the account immediately. The PostgreSQL volume keeps your account and password hash across rebuilds and container recreation.

## Start the full stack with analysis

The shared analysis worker runs dust and road distress jobs. Download both weights before starting it. The container mounts the model files read-only.

| Model | AWS S3 location | Local path from repository root | Override |
| --- | --- | --- | --- |
| YOLO detector | `s3://dust-models/yolo26l.pt` | `FastAPI/yolo26l.pt` | `LOCAL_YOLO_WEIGHTS` |
| Dust classifier | `s3://dust-models/best_model_final.pt` | `FastAPI/app/workers/dust/best_model_final.pt` | `LOCAL_DUST_WEIGHTS` |

Use AWS credentials with read access to the private [`dust-models` bucket in US East (Ohio)](https://us-east-2.console.aws.amazon.com/s3/buckets/dust-models?region=us-east-2&tab=objects). Ask the project maintainer for the expected SHA-256 checksums.

```bash
aws s3 cp s3://dust-models/yolo26l.pt FastAPI/yolo26l.pt --region us-east-2
aws s3 cp s3://dust-models/best_model_final.pt FastAPI/app/workers/dust/best_model_final.pt --region us-east-2
sha256sum FastAPI/yolo26l.pt FastAPI/app/workers/dust/best_model_final.pt
```

After verifying both checksums, run the full startup command. It also enables analysis on a stack you already started with the worker disabled.

```bash
docker compose up --build -d --wait --scale analysis-worker=1
docker compose ps -a
```

If you keep the weights elsewhere, set the override variables in the table before starting the worker.

## Data and lifecycle

- The `postgres-data` volume holds users, folders, file metadata and analysis records.
- The `storage-data` volume holds original TIFFs and videos, generated map tiles, COGs, profile pictures, and analysis artifacts.
- The `redis-data` volume holds the Redis append-only file for queued jobs and results. Celery results still follow the application's expiration policy.

```bash
docker compose logs -f api tile-worker analysis-worker
docker compose down
```

Ordinary `docker compose down` keeps the volumes. To restart, use the startup command for your setup above and keep the same Compose project name. `docker compose down --volumes` deletes the local data.

The local database starts empty. Signing up or uploading here uses the local services. Temporary signed links have the application's existing expiration times, while the objects persist in the volume.

The dashboard uses OpenStreetMap and Esri basemaps by default. These tiles need internet access. Set `LOCAL_OFFLINE_BASEMAP=1` and rebuild the frontend for offline use. Uploaded map layers still come from local storage.

## Docker credential helper on WSL

If Docker reports that it cannot find `docker-credential-desktop.exe`, use an empty client configuration for the public image pulls on the default Docker daemon.

```bash
docker --config "$(mktemp -d)" compose up --build -d --wait --scale analysis-worker=0
```

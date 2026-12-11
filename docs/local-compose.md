# Run GravelRoad Iowa on localhost

Run these commands from the repository root with Docker and Docker Compose v2.

```bash
docker compose up --build -d --wait
docker compose ps -a
```

Open [http://localhost:3000](http://localhost:3000). The first build downloads container images, Python and Node packages, and the frontend fonts. The running stack uses local PostgreSQL, Redis, and SeaweedFS. It uses the same API and Celery workflows as the hosted app. The published ports bind to loopback. The API is also available at [http://localhost:18000/docs](http://localhost:18000/docs). Set `LOCAL_API_PORT` and rebuild if that port is occupied.

## Sign in

Register at [http://localhost:3000](http://localhost:3000) with any valid email address, then sign in with the same address and password. Local Compose activates the account immediately. The PostgreSQL volume keeps your account and password hash across rebuilds and container recreation.

## Dust analysis weights

The CPU analysis worker mounts the existing model files read-only. Make sure the files exist and are readable by the container user before starting the stack. A fresh checkout needs copies of the weights from your existing installation.

| Model | AWS S3 location template | Default path | Override |
| --- | --- | --- | --- |
| YOLO detector | `s3://dust-models/MODEL_FOLDER/DETECTOR_FILENAME` | `FastAPI/yolo26l.pt` | `LOCAL_YOLO_WEIGHTS` |
| Dust classifier | `s3://dust-models/MODEL_FOLDER/CLASSIFIER_FILENAME` | `FastAPI/app/workers/dust/best_model_final.pt` | `LOCAL_DUST_WEIGHTS` |

The weights are in the private S3 bucket [`dust-models` in US East (Ohio)](https://us-east-2.console.aws.amazon.com/s3/buckets/dust-models?region=us-east-2&tab=objects). Ask the project maintainer for the object keys, read access, and expected SHA-256 checksums. See [Download and verify dust models](ADMIN_HANDOFF.md#5-install-dependencies-and-dust-models).

Set the overrides as environment variables when the files live elsewhere. For example, `export LOCAL_DUST_WEIGHTS=/absolute/path/to/best_model_final.pt`.

## Data and lifecycle

- The `postgres-data` volume holds users, folders, file metadata and analysis records.
- The `storage-data` volume holds original TIFFs and videos, generated map tiles, COGs, profile pictures, and analysis artifacts.
- The `redis-data` volume holds the Redis append-only file for queued jobs and results. Celery results still follow the application's expiration policy.

```bash
docker compose logs -f api tile-worker analysis-worker
docker compose down
docker compose up -d --wait
```

Ordinary `docker compose down` keeps the volumes. `docker compose down --volumes` deletes the local data. Keep the same Compose project name when restarting an existing installation.

The local database starts empty. Signing up or uploading here uses the local services. Temporary signed links have the application's existing expiration times, while the objects persist in the volume.

The dashboard uses OpenStreetMap and Esri basemaps by default. These tiles need internet access. Set `LOCAL_OFFLINE_BASEMAP=1` and rebuild the frontend for offline use. Uploaded map layers still come from local storage.

## Docker credential helper on WSL

If Docker reports that it cannot find `docker-credential-desktop.exe`, use an empty client configuration for the public image pulls on the default Docker daemon.

```bash
docker --config "$(mktemp -d)" compose up --build -d --wait
```

"""
Celery task for corrugation distress analysis.

Orchestrates: extract polygon extent → detect corrugations along transects →
generate HTML report → upload to S3 → update database.
"""

import json
import os
import tempfile
import logging
from datetime import datetime
from typing import Optional

from app.celery_app import celery_app
from app.database import SessionLocal
from app.models import CorrugationAnalysisJob, TiffFile
from app.config import settings
from app.storage import s3_client as create_s3_client, presign

from app.workers.rut.geo import extract_polygon_extent
from app.workers.corrugation.detection import analyze_corrugation_in_polygon
from app.workers.corrugation.report import generate_html_report

logger = logging.getLogger(__name__)

s3_client = create_s3_client()


@celery_app.task(bind=True, name="app.workers.corrugation.task.analyze_corrugation_task")
def analyze_corrugation_task(self, job_id: str, screenshot_base64: Optional[str] = None):
    """
    Celery task to analyze corrugation distress in a polygon.

    Pipeline:
        1. Load job + TIFF metadata from DB
        2. Extract polygon extent from S3-hosted GeoTIFF
        3. Run corrugation detection along horizontal transect lines
        4. Generate interactive HTML report
        5. Upload report to S3
        6. Update job record in DB
    """
    db = SessionLocal()

    try:
        logger.info(f"Starting corrugation analysis job {job_id}")

        job = db.query(CorrugationAnalysisJob).filter(CorrugationAnalysisJob.id == job_id).first()
        if not job:
            raise ValueError(f"Job {job_id} not found")

        job.status = "processing"
        job.progress = 5
        db.commit()

        tiff_file = db.query(TiffFile).filter(TiffFile.id == job.tiff_file_id).first()
        if not tiff_file:
            raise ValueError(f"TIFF file {job.tiff_file_id} not found")

        s3_key = tiff_file.s3_key if tiff_file.file_type == "DEM" else (tiff_file.cog_s3_key or tiff_file.s3_key)
        s3_url = f"s3://{tiff_file.s3_bucket}/{s3_key}"
        logger.info(f"Job {job_id}: Reading from {s3_url}")

        # Step 1: Extract polygon extent
        job.progress = 10
        db.commit()

        elevation_data, metadata, polygon = extract_polygon_extent(
            s3_url, job.polygon_geojson, False, 1.0  # No smoothing at extraction level
        )
        logger.info(f"Job {job_id}: Extracted polygon, shape={elevation_data.shape}")

        # Step 2: Analyze corrugation
        job.progress = 25
        db.commit()

        results = analyze_corrugation_in_polygon(
            elevation_data, metadata, polygon,
            job.line_interval, job.dy_freq, job_id,
            sigma_samples=job.sigma_samples,
            min_drop_in=job.min_drop_in,
            min_wavelength_m=job.min_wavelength_m,
            max_wavelength_m=job.max_wavelength_m,
        )

        # Step 3: Generate HTML report
        job.progress = 80
        db.commit()

        html_content = generate_html_report(results, job_id)

        # Step 4: Upload to S3
        job.progress = 90
        db.commit()

        html_s3_key = f"corrugation_analysis/{job.user_id}/{job_id}/report.html"
        with tempfile.NamedTemporaryFile(mode='w', suffix='.html', delete=False) as tmp:
            tmp.write(html_content)
            tmp_path = tmp.name

        try:
            s3_client.upload_file(tmp_path, settings.S3_BUCKET_RAW, html_s3_key,
                                  ExtraArgs={'ContentType': 'text/html'})
            html_url = presign(
                s3_client,
                'get_object',
                Params={'Bucket': settings.S3_BUCKET_RAW, 'Key': html_s3_key},
                ExpiresIn=604800
            )
        finally:
            os.unlink(tmp_path)

        # Step 4b: Build + upload GeoJSON overlay of detected segments. Frontend
        # toggles this as a Leaflet layer; primary-frequency segments only.
        geojson_s3_key = None
        geojson_url = None
        overlay_error: Optional[str] = None
        try:
            features = []
            segs_total = 0
            segs_missing_ring = 0
            for seg in results.get("all_segments") or []:
                segs_total += 1
                ring = seg.get("rect_coords")
                if not ring or len(ring) < 4:
                    segs_missing_ring += 1
                    continue
                features.append({
                    "type": "Feature",
                    "geometry": {"type": "Polygon", "coordinates": [ring]},
                    "properties": {
                        "severity": seg.get("severity"),
                        "depth_in": seg.get("depth_in"),
                        "area_sqft": seg.get("area_ft2"),
                        "transect_y": seg.get("transect_y"),
                        "frequency": seg.get("frequency"),
                    },
                })
            if segs_total > 0 and not features:
                # All segments lacked rect_coords — pixel→WGS84 transform never
                # ran (typically a compound/unsupported CRS in the source DEM).
                # Surface this so the UI can explain why the overlay is missing.
                overlay_error = (
                    f"None of the {segs_total} detected segments had geographic "
                    f"coordinates — the source DEM's CRS could not be transformed "
                    f"to WGS84. Re-upload with a standard CRS (e.g. EPSG:26915)."
                )
            feature_collection = {"type": "FeatureCollection", "features": features}

            geojson_s3_key = f"corrugation_analysis/{job.user_id}/{job_id}/features.geojson"
            with tempfile.NamedTemporaryFile(mode="w", suffix=".geojson", delete=False) as tmp_gj:
                json.dump(feature_collection, tmp_gj)
                tmp_gj_path = tmp_gj.name
            try:
                s3_client.upload_file(tmp_gj_path, settings.S3_BUCKET_RAW, geojson_s3_key,
                                      ExtraArgs={"ContentType": "application/geo+json"})
                geojson_url = presign(
                    s3_client,
                    "get_object",
                    Params={"Bucket": settings.S3_BUCKET_RAW, "Key": geojson_s3_key},
                    ExpiresIn=604800,
                )
                logger.info(
                    f"Job {job_id}: Corrugation GeoJSON uploaded "
                    f"({len(features)} features, {segs_missing_ring} skipped)",
                )
            finally:
                os.unlink(tmp_gj_path)
        except Exception as gj_err:
            logger.error(f"Job {job_id}: GeoJSON upload failed, continuing: {gj_err}")
            overlay_error = f"{type(gj_err).__name__}: {gj_err}"
            geojson_url = None

        # Step 5: Update job
        totals = results["totals_ft2"]
        counts = results["counts"]

        job.results_json = results
        job.html_report_s3_key = html_s3_key
        job.html_report_url = html_url
        job.features_geojson_s3_key = geojson_s3_key
        job.features_geojson_url = geojson_url
        job.overlay_error = overlay_error
        job.low_area_ft2 = totals.get("LOW", 0.0)
        job.medium_area_ft2 = totals.get("MEDIUM", 0.0)
        job.high_area_ft2 = totals.get("HIGH", 0.0)
        job.total_area_ft2 = results.get("total_area_ft2", 0.0)
        job.low_count = counts.get("LOW", 0)
        job.medium_count = counts.get("MEDIUM", 0)
        job.high_count = counts.get("HIGH", 0)
        job.status = "completed"
        job.progress = 100
        job.completed_at = datetime.utcnow()
        db.commit()

        logger.info(f"Job {job_id} completed: Low={totals.get('LOW', 0):.1f}ft2, "
                    f"Med={totals.get('MEDIUM', 0):.1f}ft2, High={totals.get('HIGH', 0):.1f}ft2")

        return {'job_id': str(job_id), 'status': 'completed', 'totals_ft2': totals}

    except Exception as e:
        logger.error(f"Job {job_id} failed: {str(e)}", exc_info=True)
        if job:
            job.status = "failed"
            job.error_message = str(e)
            db.commit()
        raise

    finally:
        db.close()

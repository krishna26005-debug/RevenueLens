"""Obtain and validate the raw UCI Online Retail II workbook.

The raw file is never committed (size). It is downloaded from the UCI archive,
validated (zip signature + SHA-256), extracted, and each worksheet is cached as a
Parquet file keyed by the workbook checksum so reruns skip the slow Excel parse.
"""
from __future__ import annotations

import logging
import zipfile
from pathlib import Path

import pandas as pd

from revenuelens.config import DATASET, INTERIM_DIR, RAW_DIR
from revenuelens.utils.io import sha256_file

log = logging.getLogger(__name__)

RAW_DTYPES = {"Invoice": str, "StockCode": str, "Description": str, "Country": str}


class DataAcquisitionError(RuntimeError):
    """Raised when the raw dataset cannot be obtained or fails validation."""


def download_zip(dest: Path, url: str = DATASET.download_url, timeout: int = 120) -> Path:
    import requests  # dev-only dependency; the app never downloads

    dest.parent.mkdir(parents=True, exist_ok=True)
    log.info("Downloading %s", url)
    try:
        with requests.get(url, stream=True, timeout=timeout) as r:
            r.raise_for_status()
            tmp = dest.with_suffix(".part")
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
        tmp.replace(dest)
    except Exception as exc:  # noqa: BLE001 - re-raised with guidance
        raise DataAcquisitionError(
            f"Could not download the dataset from {url}: {exc}. "
            f"Download it manually from {DATASET.page_url} and place "
            f"'{DATASET.zip_name}' or '{DATASET.xlsx_name}' in {RAW_DIR}."
        ) from exc
    return dest


def validate_zip(path: Path, strict_checksum: bool = True) -> None:
    with open(path, "rb") as f:
        if f.read(4) != b"PK\x03\x04":
            raise DataAcquisitionError(
                f"{path} is not a zip archive (an HTML error page may have been saved instead)."
            )
    digest = sha256_file(path)
    if digest != DATASET.zip_sha256:
        msg = f"Checksum mismatch for {path.name}: {digest} (expected {DATASET.zip_sha256})."
        if strict_checksum:
            raise DataAcquisitionError(msg + " Use --allow-checksum-mismatch to proceed anyway.")
        log.warning(msg)


def locate_or_download_xlsx(raw_dir: Path = RAW_DIR, download: bool = True,
                            strict_checksum: bool = True) -> Path:
    """Return the path to the workbook, downloading/extracting if necessary."""
    xlsx = raw_dir / DATASET.xlsx_name
    if xlsx.exists():
        return xlsx
    zpath = raw_dir / DATASET.zip_name
    if not zpath.exists():
        if not download:
            raise DataAcquisitionError(f"Raw data not found in {raw_dir} and download disabled.")
        download_zip(zpath)
    validate_zip(zpath, strict_checksum=strict_checksum)
    with zipfile.ZipFile(zpath) as zf:
        if DATASET.xlsx_name not in zf.namelist():
            raise DataAcquisitionError(f"{DATASET.xlsx_name} not found inside {zpath.name}: {zf.namelist()}")
        zf.extract(DATASET.xlsx_name, raw_dir)
    return xlsx


def load_workbook(xlsx: Path, cache_dir: Path = INTERIM_DIR) -> tuple[dict[str, pd.DataFrame], str]:
    """Load every worksheet. Returns ({sheet_name: frame}, workbook_sha256)."""
    digest = sha256_file(xlsx)
    cache_dir.mkdir(parents=True, exist_ok=True)
    manifest = cache_dir / f"sheets_{digest[:12]}.txt"
    if manifest.exists():
        names = manifest.read_text(encoding="utf-8").splitlines()
        frames = {n: pd.read_parquet(cache_dir / f"sheet_{digest[:12]}_{i}.parquet") for i, n in enumerate(names)}
        log.info("Loaded %d worksheets from cache", len(frames))
        return frames, digest
    log.info("Parsing workbook %s (this takes ~2 minutes the first time)", xlsx.name)
    frames = pd.read_excel(xlsx, sheet_name=None, dtype=RAW_DTYPES)
    for i, (name, df) in enumerate(frames.items()):
        df.to_parquet(cache_dir / f"sheet_{digest[:12]}_{i}.parquet", index=False)
    manifest.write_text("\n".join(frames.keys()), encoding="utf-8")
    return frames, digest

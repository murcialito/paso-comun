"""Almacén de avisos en R2 por la API S3, con firma SigV4 propia (historia #426, ADR 0097)."""

from parcel_intel.adapters.notice_store_r2.config import MissingR2Settings, R2Config
from parcel_intel.adapters.notice_store_r2.sigv4 import sign_request
from parcel_intel.adapters.notice_store_r2.store import R2NoticeStore

__all__ = ["MissingR2Settings", "R2Config", "R2NoticeStore", "sign_request"]

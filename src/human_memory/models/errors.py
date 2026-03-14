"""Error response models matching v2 §6.7."""

from pydantic import BaseModel


class ErrorResponse(BaseModel):
    error: str
    detail: str | None = None


class RevisionMismatchError(BaseModel):
    error: str = "revision_mismatch"
    expected: int
    actual: int


class QuotaExceededError(BaseModel):
    error: str = "quota_exceeded"
    used_bytes: int
    limit_bytes: int


class DocumentTooLargeError(BaseModel):
    error: str = "document_too_large"
    size_bytes: int
    limit_bytes: int


class DocumentCountExceededError(BaseModel):
    error: str = "document_count_exceeded"
    count: int
    limit: int


class MetadataTooLargeError(BaseModel):
    error: str = "metadata_too_large"
    size_bytes: int
    limit_bytes: int

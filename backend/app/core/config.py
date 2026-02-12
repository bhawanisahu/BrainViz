from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field_validator, model_validator
import os


class Settings(BaseSettings):
    # Look for env files in both project root and backend folder to be robust
    model_config = SettingsConfigDict(env_file=[".env", "backend/.env", "./backend/.env"], env_file_encoding="utf-8")

    # Raw values from env (or safe defaults)
    STORAGE_ROOT: str = "storage"
    MODEL_PATH: str = ""
    ALLOWED_INGEST_ROOT: str = "."
    # Max upload size in GB (configurable via env), used by /upload endpoint
    MAX_UPLOAD_GB: int = 20
    # Optional reference assets for QA
    REFERENCE_BRAIN_OBJ: str = ""
    REFERENCE_BRAIN_NII: str = ""

    @staticmethod
    def _normalize_path(path: str) -> str:
        # Expand ~ and env vars, then make absolute
        return os.path.abspath(os.path.expandvars(os.path.expanduser(path)))

    @field_validator("STORAGE_ROOT", mode="before")
    @classmethod
    def _preprocess_storage_root(cls, v):
        if not v or str(v).strip() == "":
            return "storage"
        return v

    @model_validator(mode="after")
    def _finalize(self):
        # Normalize paths after env loading
        self.STORAGE_ROOT = self._normalize_path(self.STORAGE_ROOT)
        self.ALLOWED_INGEST_ROOT = self._normalize_path(self.ALLOWED_INGEST_ROOT)
        self.MODEL_PATH = self._normalize_path(self.MODEL_PATH) if self.MODEL_PATH else ""
        return self


settings = Settings()

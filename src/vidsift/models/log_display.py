from typing import Literal

from pydantic import BaseModel, Field


class LogDisplayOpts(BaseModel):
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
    contains: str
    last: int = Field(ge=1)
    format: list[str] = []
    colors: bool
    all_files: bool

from typing import Optional

from pydantic import BaseModel


class PackageInfo(BaseModel):
    ecosystem: str
    name: str
    version: str
    description: Optional[str] = None
    repository: Optional[str] = None
    homepage: Optional[str] = None

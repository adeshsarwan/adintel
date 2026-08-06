from dataclasses import dataclass
from typing import Optional

@dataclass(frozen=True)
class Asset:
    advertiser_id: str
    asset_key: str
    asset_type: str
    source_url: Optional[str] = None
    local_path: Optional[str] = None
    sha256: Optional[str] = None

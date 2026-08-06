from dataclasses import dataclass
from datetime import datetime
from typing import Optional

@dataclass(frozen=True)
class Creative:
    advertiser_id: str
    creative_id: str
    first_seen_at: datetime
    last_seen_at: datetime
    format: Optional[str] = None
    detail_url: Optional[str] = None

@dataclass(frozen=True)
class LandingPage:
    advertiser_id: str
    landing_key: str
    normalized_url: str
    original_url: str
    first_seen_at: datetime
    last_seen_at: datetime

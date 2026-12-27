from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class Song:
    video_id: str = ""
    title: str = ""
    artists: List[str] = field(default_factory=list)
    # This song's own album artist; None means it's linked to the album's.
    album_artist: Optional[str] = None
    duration: Optional[int] = None
    year: Optional[int] = None
    genres: List[str] = field(default_factory=list)
    track_number: int = 1
    thumbnail_url: Optional[str] = None
    # Trim points in seconds; None means the start / end of the video.
    start_time: Optional[int] = None
    end_time: Optional[int] = None
    selected: bool = True
    unavailable_reason: Optional[str] = None

    @property
    def available(self) -> bool:
        return self.unavailable_reason is None

    @property
    def is_trimmed(self) -> bool:
        return self.start_time is not None or self.end_time is not None

    @property
    def length(self) -> Optional[int]:
        """Length after trimming, in seconds."""
        if self.duration is None and self.end_time is None:
            return None
        end = self.end_time if self.end_time is not None else self.duration
        return max(0, end - (self.start_time or 0))

class VideoUnavailableError(Exception):
    """Raised when a video's metadata can't be fetched (private, blocked, removed, ...)."""

    def __init__(self, video_id: str, reason: str):
        self.video_id = video_id
        self.reason = reason
        super().__init__(f"Video '{video_id}' is unavailable: {reason}")

class SongDownloadError(Exception):
    """Raised when downloading or converting a song fails."""

    def __init__(self, title: str, reason: str):
        self.title = title
        self.reason = reason
        super().__init__(f"Failed to download '{title}': {reason}")

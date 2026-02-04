from pydantic import BaseModel


class TrackSummary(BaseModel):
    id: str
    name: str
    artists: list[str]
    album: str
    album_art: str | None = None
    preview_url: str | None = None


class AudioFeatures(BaseModel):
    tempo: float
    key: int
    mode: int
    time_signature: int
    danceability: float
    energy: float
    valence: float
    acousticness: float
    instrumentalness: float
    liveness: float
    speechiness: float
    loudness: float


class SongStructure(BaseModel):
    num_sections: int
    avg_section_duration: float
    tempo_changes: list[float]
    loudness_curve: list[float]
    key_changes: list[int]
    mode_changes: list[int]
    section_confidence_avg: float


class TrackProfile(BaseModel):
    track: TrackSummary
    features: AudioFeatures
    structure: SongStructure | None = None
    genres: list[str] = []


class RecommendationReason(BaseModel):
    category: str
    detail: str
    score: float


class Recommendation(BaseModel):
    track: TrackSummary
    similarity_score: float
    reasons: list[RecommendationReason]


class RecommendationRequest(BaseModel):
    track_ids: list[str]
    num_results: int = 20

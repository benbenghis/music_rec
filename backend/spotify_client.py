import time
import httpx
from backend.config import (
    SPOTIFY_CLIENT_ID,
    SPOTIFY_CLIENT_SECRET,
    SPOTIFY_AUTH_URL,
    SPOTIFY_API_BASE,
)
from backend.models import (
    TrackSummary,
    AudioFeatures,
    SongStructure,
    TrackProfile,
)


class SpotifyClient:
    def __init__(self):
        self._token: str | None = None
        self._token_expiry: float = 0
        self._client = httpx.AsyncClient(timeout=15)

    async def _ensure_token(self) -> None:
        if self._token and time.time() < self._token_expiry:
            return
        resp = await self._client.post(
            SPOTIFY_AUTH_URL,
            data={"grant_type": "client_credentials"},
            auth=(SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET),
        )
        resp.raise_for_status()
        data = resp.json()
        self._token = data["access_token"]
        self._token_expiry = time.time() + data["expires_in"] - 60

    async def _get(self, path: str, params: dict | None = None) -> dict:
        await self._ensure_token()
        resp = await self._client.get(
            f"{SPOTIFY_API_BASE}{path}",
            headers={"Authorization": f"Bearer {self._token}"},
            params=params,
        )
        resp.raise_for_status()
        return resp.json()

    # ── search ──────────────────────────────────────────────────────

    async def search_tracks(self, query: str, limit: int = 10) -> list[TrackSummary]:
        data = await self._get("/search", {"q": query, "type": "track", "limit": limit})
        tracks = []
        for item in data.get("tracks", {}).get("items", []):
            tracks.append(_parse_track(item))
        return tracks

    # ── track details ───────────────────────────────────────────────

    async def get_track(self, track_id: str) -> TrackSummary:
        data = await self._get(f"/tracks/{track_id}")
        return _parse_track(data)

    async def get_tracks(self, track_ids: list[str]) -> list[TrackSummary]:
        chunks = [track_ids[i : i + 50] for i in range(0, len(track_ids), 50)]
        tracks = []
        for chunk in chunks:
            data = await self._get("/tracks", {"ids": ",".join(chunk)})
            for item in data.get("tracks", []):
                if item:
                    tracks.append(_parse_track(item))
        return tracks

    # ── audio features ──────────────────────────────────────────────

    async def get_audio_features(self, track_id: str) -> AudioFeatures:
        data = await self._get(f"/audio-features/{track_id}")
        return _parse_features(data)

    async def get_audio_features_batch(
        self, track_ids: list[str]
    ) -> dict[str, AudioFeatures]:
        result: dict[str, AudioFeatures] = {}
        chunks = [track_ids[i : i + 100] for i in range(0, len(track_ids), 100)]
        for chunk in chunks:
            data = await self._get("/audio-features", {"ids": ",".join(chunk)})
            for item in data.get("audio_features", []):
                if item:
                    result[item["id"]] = _parse_features(item)
        return result

    # ── audio analysis (song structure) ─────────────────────────────

    async def get_audio_analysis(self, track_id: str) -> SongStructure:
        data = await self._get(f"/audio-analysis/{track_id}")
        return _parse_structure(data)

    # ── artist genres ───────────────────────────────────────────────

    async def get_artist_genres(self, artist_ids: list[str]) -> dict[str, list[str]]:
        result: dict[str, list[str]] = {}
        chunks = [artist_ids[i : i + 50] for i in range(0, len(artist_ids), 50)]
        for chunk in chunks:
            data = await self._get("/artists", {"ids": ",".join(chunk)})
            for artist in data.get("artists", []):
                if artist:
                    result[artist["id"]] = artist.get("genres", [])
        return result

    # ── spotify recommendations (seed) ──────────────────────────────

    async def get_seed_recommendations(
        self,
        seed_track_ids: list[str],
        target_features: dict[str, float] | None = None,
        limit: int = 50,
    ) -> list[str]:
        """Get candidate track IDs from Spotify's recommendation endpoint."""
        params: dict = {
            "seed_tracks": ",".join(seed_track_ids[:5]),
            "limit": limit,
        }
        if target_features:
            for key, val in target_features.items():
                params[f"target_{key}"] = val
        data = await self._get("/recommendations", params)
        return [t["id"] for t in data.get("tracks", [])]

    # ── full profile ────────────────────────────────────────────────

    async def build_track_profile(self, track_id: str) -> TrackProfile:
        track = await self.get_track(track_id)
        features = await self.get_audio_features(track_id)

        structure = None
        try:
            structure = await self.get_audio_analysis(track_id)
        except Exception:
            pass

        artist_ids = []
        # re-fetch to get artist IDs (search result may already have them)
        raw = await self._get(f"/tracks/{track_id}")
        for a in raw.get("artists", []):
            artist_ids.append(a["id"])

        genres: list[str] = []
        if artist_ids:
            genre_map = await self.get_artist_genres(artist_ids)
            for glist in genre_map.values():
                genres.extend(glist)
            genres = list(dict.fromkeys(genres))

        return TrackProfile(
            track=track,
            features=features,
            structure=structure,
            genres=genres,
        )

    async def close(self):
        await self._client.aclose()


# ── helpers ─────────────────────────────────────────────────────────


def _parse_track(item: dict) -> TrackSummary:
    images = item.get("album", {}).get("images", [])
    return TrackSummary(
        id=item["id"],
        name=item["name"],
        artists=[a["name"] for a in item.get("artists", [])],
        album=item.get("album", {}).get("name", ""),
        album_art=images[0]["url"] if images else None,
        preview_url=item.get("preview_url"),
    )


def _parse_features(data: dict) -> AudioFeatures:
    return AudioFeatures(
        tempo=data["tempo"],
        key=data["key"],
        mode=data["mode"],
        time_signature=data["time_signature"],
        danceability=data["danceability"],
        energy=data["energy"],
        valence=data["valence"],
        acousticness=data["acousticness"],
        instrumentalness=data["instrumentalness"],
        liveness=data["liveness"],
        speechiness=data["speechiness"],
        loudness=data["loudness"],
    )


def _parse_structure(data: dict) -> SongStructure:
    sections = data.get("sections", [])
    return SongStructure(
        num_sections=len(sections),
        avg_section_duration=(
            sum(s["duration"] for s in sections) / len(sections) if sections else 0
        ),
        tempo_changes=[s.get("tempo", 0) for s in sections],
        loudness_curve=[s.get("loudness", 0) for s in sections],
        key_changes=[s.get("key", -1) for s in sections],
        mode_changes=[s.get("mode", -1) for s in sections],
        section_confidence_avg=(
            sum(s.get("confidence", 0) for s in sections) / len(sections)
            if sections
            else 0
        ),
    )

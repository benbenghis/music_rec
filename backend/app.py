import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from backend.spotify_client import SpotifyClient
from backend.recommendation import compute_similarity, aggregate_seed_features
from backend.models import (
    RecommendationRequest,
    Recommendation,
    TrackSummary,
    TrackProfile,
)

spotify: SpotifyClient


@asynccontextmanager
async def lifespan(app: FastAPI):
    global spotify
    spotify = SpotifyClient()
    yield
    await spotify.close()


app = FastAPI(
    title="Music Recommendation Service",
    description="Personalized music recommendations based on detailed song analysis",
    lifespan=lifespan,
)


# ── API routes ──────────────────────────────────────────────────────


@app.get("/api/search", response_model=list[TrackSummary])
async def search_tracks(q: str = Query(..., min_length=1), limit: int = Query(10, ge=1, le=50)):
    """Search for tracks by name, artist, or any keyword."""
    try:
        return await spotify.search_tracks(q, limit)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Spotify API error: {e}")


@app.get("/api/track/{track_id}", response_model=TrackProfile)
async def get_track_profile(track_id: str):
    """Get full analysis profile for a track."""
    try:
        return await spotify.build_track_profile(track_id)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Spotify API error: {e}")


@app.post("/api/recommend", response_model=list[Recommendation])
async def get_recommendations(req: RecommendationRequest):
    """Generate personalized recommendations from a set of favorite tracks.

    The engine:
      1. Builds full profiles (audio features + song structure + genres) for each seed
      2. Fetches candidates from Spotify seeded with target audio features
      3. Profiles each candidate
      4. Scores candidates across 5 musical dimensions
      5. Returns top results with detailed explanations
    """
    if not req.track_ids:
        raise HTTPException(status_code=400, detail="Provide at least one track ID")
    if len(req.track_ids) > 10:
        raise HTTPException(status_code=400, detail="Maximum 10 seed tracks")

    try:
        # 1. build seed profiles in parallel
        seed_profiles: list[TrackProfile] = await asyncio.gather(
            *[spotify.build_track_profile(tid) for tid in req.track_ids]
        )

        # 2. get candidate IDs from Spotify (use up to 5 seeds)
        target_features = aggregate_seed_features(seed_profiles)
        seed_ids = req.track_ids[:5]
        candidate_ids = await spotify.get_seed_recommendations(
            seed_ids, target_features, limit=50
        )

        # remove seeds from candidates
        seed_set = set(req.track_ids)
        candidate_ids = [cid for cid in candidate_ids if cid not in seed_set]

        if not candidate_ids:
            return []

        # 3. build candidate profiles in parallel (batch features, individual structure)
        candidate_tracks = await spotify.get_tracks(candidate_ids)
        candidate_features = await spotify.get_audio_features_batch(candidate_ids)

        # fetch structures concurrently (with graceful failure)
        async def safe_analysis(tid: str):
            try:
                return tid, await spotify.get_audio_analysis(tid)
            except Exception:
                return tid, None

        structure_results = await asyncio.gather(
            *[safe_analysis(tid) for tid in candidate_ids]
        )
        structure_map = {tid: s for tid, s in structure_results}

        # collect all artist IDs for genre lookup
        all_artist_ids: list[str] = []
        track_artist_map: dict[str, list[str]] = {}
        for t in candidate_tracks:
            # need raw artist IDs — re-fetch
            raw = await spotify._get(f"/tracks/{t.id}")
            aids = [a["id"] for a in raw.get("artists", [])]
            track_artist_map[t.id] = aids
            all_artist_ids.extend(aids)

        unique_artist_ids = list(dict.fromkeys(all_artist_ids))
        genre_map = await spotify.get_artist_genres(unique_artist_ids) if unique_artist_ids else {}

        # assemble candidate profiles
        candidate_profiles: list[TrackProfile] = []
        track_lookup = {t.id: t for t in candidate_tracks}
        for cid in candidate_ids:
            if cid not in track_lookup or cid not in candidate_features:
                continue
            genres: list[str] = []
            for aid in track_artist_map.get(cid, []):
                genres.extend(genre_map.get(aid, []))
            genres = list(dict.fromkeys(genres))

            candidate_profiles.append(
                TrackProfile(
                    track=track_lookup[cid],
                    features=candidate_features[cid],
                    structure=structure_map.get(cid),
                    genres=genres,
                )
            )

        # 4. score every candidate
        recommendations = [
            compute_similarity(seed_profiles, cp) for cp in candidate_profiles
        ]

        # 5. sort by score, return top N
        recommendations.sort(key=lambda r: r.similarity_score, reverse=True)
        return recommendations[: req.num_results]

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Recommendation error: {e}")


# ── serve frontend ──────────────────────────────────────────────────

app.mount("/css", StaticFiles(directory="frontend/css"), name="css")
app.mount("/js", StaticFiles(directory="frontend/js"), name="js")


@app.get("/")
async def serve_index():
    return FileResponse("frontend/index.html")

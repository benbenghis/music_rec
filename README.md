# SoundPrint — Music Recommendation Service

Personalized music recommendations that go deeper than "similar artists."
SoundPrint analyzes the actual musical DNA of your favorite songs — structure,
harmony, rhythm, energy, and more — to find tracks that truly match your taste.

## How it works

1. **Search** for songs you love and add them as favorites
2. **Analyze** — the engine builds a detailed profile of each song:
   - **Audio features**: energy, danceability, valence (mood), acousticness, instrumentalness
   - **Song structure**: number of sections, section durations, loudness arc, tempo variation
   - **Harmony**: key, mode, circle-of-fifths relationships
   - **Rhythm**: tempo, time signature, half/double-tempo matching
   - **Genre**: artist genre overlap (Jaccard similarity)
3. **Recommend** — candidates are scored across all 5 dimensions against your favorites, with the best-matching dimension highlighted. Every recommendation comes with human-readable reasons explaining *why* it was picked.

## Setup

### 1. Spotify API credentials

You need a free Spotify developer account:

1. Go to https://developer.spotify.com/dashboard
2. Create an app (any name, any description)
3. Copy the **Client ID** and **Client Secret**

### 2. Configure

```bash
cp .env.example .env
# Edit .env and paste your credentials
```

### 3. Run

```bash
chmod +x run.sh
./run.sh
```

This creates a virtualenv, installs dependencies, and starts the server at
**http://localhost:8000**.

## Tech stack

| Layer | Technology |
|-------|-----------|
| Backend | Python, FastAPI, httpx |
| Frontend | Vanilla HTML/CSS/JS |
| Music data | Spotify Web API (audio features, audio analysis, recommendations) |
| Recommendation | Custom multi-dimensional scoring engine |

## Project structure

```
music_rec/
├── backend/
│   ├── app.py               # FastAPI routes & server
│   ├── config.py             # Environment config
│   ├── models.py             # Pydantic data models
│   ├── recommendation.py     # Multi-dimensional scoring engine
│   ├── spotify_client.py     # Spotify API client
│   └── requirements.txt
├── frontend/
│   ├── index.html
│   ├── css/styles.css
│   └── js/app.js
├── .env.example
├── run.sh
└── README.md
```

## API endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/search?q=...&limit=10` | Search tracks |
| GET | `/api/track/{id}` | Full track profile (features + structure + genres) |
| POST | `/api/recommend` | Generate recommendations from seed track IDs |
| GET | `/` | Serve frontend |

"""
Recommendation engine that goes beyond simple artist/genre matching.

Compares tracks across multiple musical dimensions:
  1. Audio features (tempo, energy, danceability, valence, etc.)
  2. Song structure (section count, section durations, tempo/loudness curves)
  3. Harmonic compatibility (key & mode relationships)
  4. Genre overlap
  5. Rhythmic profile (time signature, tempo range)

Each dimension produces a 0-1 similarity score and a human-readable
explanation. The final score is a weighted combination.
"""

from __future__ import annotations

import math
from backend.models import (
    AudioFeatures,
    SongStructure,
    TrackProfile,
    Recommendation,
    RecommendationReason,
)

# ── weights for each dimension ──────────────────────────────────────

WEIGHTS = {
    "audio_features": 0.30,
    "structure": 0.25,
    "harmony": 0.15,
    "genre": 0.15,
    "rhythm": 0.15,
}

# ── key names for display ──────────────────────────────────────────

KEY_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# ── Circle of Fifths distances (semitone difference → distance) ────

CIRCLE_OF_FIFTHS = {0: 0, 7: 1, 2: 2, 5: 2, 9: 3, 4: 3, 11: 4, 6: 5, 1: 5, 10: 4, 3: 3, 8: 3}


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    mag_a = math.sqrt(sum(x * x for x in a))
    mag_b = math.sqrt(sum(x * x for x in b))
    if mag_a == 0 or mag_b == 0:
        return 0.0
    return dot / (mag_a * mag_b)


def _normalize_loudness(loudness: float) -> float:
    """Map loudness (typically -60 to 0 dB) to 0-1 range."""
    return max(0.0, min(1.0, (loudness + 60) / 60))


def _normalize_tempo(tempo: float) -> float:
    """Map tempo (typically 40-220 BPM) to 0-1 range."""
    return max(0.0, min(1.0, (tempo - 40) / 180))


# ── dimension scorers ──────────────────────────────────────────────


def score_audio_features(
    seed: AudioFeatures, candidate: AudioFeatures
) -> tuple[float, list[RecommendationReason]]:
    """Compare core Spotify audio features using cosine similarity."""
    reasons: list[RecommendationReason] = []

    seed_vec = [
        seed.danceability,
        seed.energy,
        seed.valence,
        seed.acousticness,
        seed.instrumentalness,
        seed.liveness,
        seed.speechiness,
        _normalize_loudness(seed.loudness),
    ]
    cand_vec = [
        candidate.danceability,
        candidate.energy,
        candidate.valence,
        candidate.acousticness,
        candidate.instrumentalness,
        candidate.liveness,
        candidate.speechiness,
        _normalize_loudness(candidate.loudness),
    ]

    sim = _cosine_similarity(seed_vec, cand_vec)
    sim = max(0.0, sim)  # clamp negatives

    # per-feature deltas for explanations
    feature_pairs = [
        ("energy", seed.energy, candidate.energy),
        ("danceability", seed.danceability, candidate.danceability),
        ("valence (mood)", seed.valence, candidate.valence),
        ("acousticness", seed.acousticness, candidate.acousticness),
    ]
    for name, s, c in feature_pairs:
        delta = abs(s - c)
        if delta < 0.10:
            reasons.append(
                RecommendationReason(
                    category="Audio Features",
                    detail=f"Very similar {name} ({c:.0%} vs {s:.0%})",
                    score=1.0 - delta,
                )
            )
        elif delta < 0.25:
            reasons.append(
                RecommendationReason(
                    category="Audio Features",
                    detail=f"Comparable {name} ({c:.0%} vs {s:.0%})",
                    score=1.0 - delta,
                )
            )

    return sim, reasons


def score_structure(
    seed: SongStructure | None, candidate: SongStructure | None
) -> tuple[float, list[RecommendationReason]]:
    """Compare song structure: section layout, tempo/loudness curves."""
    if seed is None or candidate is None:
        return 0.5, []  # neutral when data is missing

    reasons: list[RecommendationReason] = []
    scores: list[float] = []

    # section count similarity
    max_sec = max(seed.num_sections, candidate.num_sections, 1)
    sec_sim = 1.0 - abs(seed.num_sections - candidate.num_sections) / max_sec
    scores.append(sec_sim)
    if sec_sim > 0.8:
        reasons.append(
            RecommendationReason(
                category="Song Structure",
                detail=f"Similar arrangement complexity ({candidate.num_sections} vs {seed.num_sections} sections)",
                score=sec_sim,
            )
        )

    # average section duration similarity
    max_dur = max(seed.avg_section_duration, candidate.avg_section_duration, 1)
    dur_sim = 1.0 - abs(seed.avg_section_duration - candidate.avg_section_duration) / max_dur
    scores.append(dur_sim)
    if dur_sim > 0.8:
        reasons.append(
            RecommendationReason(
                category="Song Structure",
                detail=f"Similar section lengths (~{candidate.avg_section_duration:.0f}s vs ~{seed.avg_section_duration:.0f}s avg)",
                score=dur_sim,
            )
        )

    # loudness curve shape
    if seed.loudness_curve and candidate.loudness_curve:
        # normalize curves to same length via simple resampling
        norm_seed = _resample(seed.loudness_curve, 8)
        norm_cand = _resample(candidate.loudness_curve, 8)
        curve_sim = _cosine_similarity(
            [x + 60 for x in norm_seed],  # shift to positive
            [x + 60 for x in norm_cand],
        )
        curve_sim = max(0.0, curve_sim)
        scores.append(curve_sim)
        if curve_sim > 0.85:
            reasons.append(
                RecommendationReason(
                    category="Song Structure",
                    detail="Similar dynamic arc (loudness builds and drops)",
                    score=curve_sim,
                )
            )

    # tempo variation within the song
    if seed.tempo_changes and candidate.tempo_changes:
        seed_var = _variance(seed.tempo_changes)
        cand_var = _variance(candidate.tempo_changes)
        max_var = max(seed_var, cand_var, 0.01)
        var_sim = 1.0 - abs(seed_var - cand_var) / max_var
        scores.append(max(0.0, var_sim))
        if var_sim > 0.8:
            if seed_var < 2:
                reasons.append(
                    RecommendationReason(
                        category="Song Structure",
                        detail="Both maintain steady tempo throughout",
                        score=var_sim,
                    )
                )
            else:
                reasons.append(
                    RecommendationReason(
                        category="Song Structure",
                        detail="Both have tempo variation across sections",
                        score=var_sim,
                    )
                )

    return (sum(scores) / len(scores)) if scores else 0.5, reasons


def score_harmony(
    seed: AudioFeatures, candidate: AudioFeatures
) -> tuple[float, list[RecommendationReason]]:
    """Compare harmonic compatibility using circle-of-fifths distance."""
    reasons: list[RecommendationReason] = []

    if seed.key == -1 or candidate.key == -1:
        return 0.5, []

    semitone_diff = (candidate.key - seed.key) % 12
    cof_distance = CIRCLE_OF_FIFTHS.get(semitone_diff, 6)
    key_sim = 1.0 - (cof_distance / 6.0)

    seed_key_name = KEY_NAMES[seed.key] + (" major" if seed.mode == 1 else " minor")
    cand_key_name = KEY_NAMES[candidate.key] + (" major" if candidate.mode == 1 else " minor")

    if cof_distance == 0 and seed.mode == candidate.mode:
        reasons.append(
            RecommendationReason(
                category="Harmony",
                detail=f"Same key: {cand_key_name}",
                score=1.0,
            )
        )
    elif cof_distance == 0:
        reasons.append(
            RecommendationReason(
                category="Harmony",
                detail=f"Parallel keys: {cand_key_name} / {seed_key_name}",
                score=0.9,
            )
        )
    elif cof_distance <= 2:
        reasons.append(
            RecommendationReason(
                category="Harmony",
                detail=f"Closely related keys: {cand_key_name} ↔ {seed_key_name}",
                score=key_sim,
            )
        )

    # mode match bonus
    mode_sim = 1.0 if seed.mode == candidate.mode else 0.6
    combined = key_sim * 0.7 + mode_sim * 0.3

    if seed.mode == candidate.mode:
        mode_label = "major" if seed.mode == 1 else "minor"
        reasons.append(
            RecommendationReason(
                category="Harmony",
                detail=f"Both in {mode_label} mode",
                score=mode_sim,
            )
        )

    return combined, reasons


def score_genre(
    seed_genres: list[str], candidate_genres: list[str]
) -> tuple[float, list[RecommendationReason]]:
    """Jaccard-like genre overlap."""
    reasons: list[RecommendationReason] = []

    if not seed_genres or not candidate_genres:
        return 0.5, []

    seed_set = set(seed_genres)
    cand_set = set(candidate_genres)
    overlap = seed_set & cand_set
    union = seed_set | cand_set

    sim = len(overlap) / len(union) if union else 0.0

    if overlap:
        shared = ", ".join(sorted(overlap)[:3])
        reasons.append(
            RecommendationReason(
                category="Genre",
                detail=f"Shared genres: {shared}",
                score=sim,
            )
        )

    return sim, reasons


def score_rhythm(
    seed: AudioFeatures, candidate: AudioFeatures
) -> tuple[float, list[RecommendationReason]]:
    """Compare tempo and time signature."""
    reasons: list[RecommendationReason] = []

    # tempo similarity (allow half/double tempo matches)
    tempo_ratio = candidate.tempo / seed.tempo if seed.tempo > 0 else 1.0
    best_ratio_dist = min(
        abs(tempo_ratio - 1.0),
        abs(tempo_ratio - 0.5),
        abs(tempo_ratio - 2.0),
    )
    tempo_sim = max(0.0, 1.0 - best_ratio_dist * 4)

    if best_ratio_dist < 0.05:
        if abs(tempo_ratio - 1.0) < 0.05:
            reasons.append(
                RecommendationReason(
                    category="Rhythm",
                    detail=f"Nearly identical tempo ({candidate.tempo:.0f} vs {seed.tempo:.0f} BPM)",
                    score=tempo_sim,
                )
            )
        else:
            reasons.append(
                RecommendationReason(
                    category="Rhythm",
                    detail=f"Harmonically related tempo ({candidate.tempo:.0f} vs {seed.tempo:.0f} BPM)",
                    score=tempo_sim,
                )
            )

    # time signature match
    ts_sim = 1.0 if seed.time_signature == candidate.time_signature else 0.3
    if seed.time_signature == candidate.time_signature:
        reasons.append(
            RecommendationReason(
                category="Rhythm",
                detail=f"Same time signature ({candidate.time_signature}/4)",
                score=ts_sim,
            )
        )

    return tempo_sim * 0.7 + ts_sim * 0.3, reasons


# ── main scoring ───────────────────────────────────────────────────


def compute_similarity(
    seed_profiles: list[TrackProfile],
    candidate: TrackProfile,
) -> Recommendation:
    """Score a candidate track against a list of seed (favorite) tracks.

    Takes the *best* match among seeds for each dimension so that a
    candidate only needs to resemble one of the user's favorites.
    """
    best_total = 0.0
    best_reasons: list[RecommendationReason] = []

    for seed in seed_profiles:
        dim_scores: dict[str, float] = {}
        all_reasons: list[RecommendationReason] = []

        s, r = score_audio_features(seed.features, candidate.features)
        dim_scores["audio_features"] = s
        all_reasons.extend(r)

        s, r = score_structure(seed.structure, candidate.structure)
        dim_scores["structure"] = s
        all_reasons.extend(r)

        s, r = score_harmony(seed.features, candidate.features)
        dim_scores["harmony"] = s
        all_reasons.extend(r)

        s, r = score_genre(seed.genres, candidate.genres)
        dim_scores["genre"] = s
        all_reasons.extend(r)

        s, r = score_rhythm(seed.features, candidate.features)
        dim_scores["rhythm"] = s
        all_reasons.extend(r)

        total = sum(WEIGHTS[k] * dim_scores[k] for k in WEIGHTS)
        if total > best_total:
            best_total = total
            best_reasons = all_reasons

    # keep top reasons sorted by score
    best_reasons.sort(key=lambda r: r.score, reverse=True)
    top_reasons = best_reasons[:6]

    return Recommendation(
        track=candidate.track,
        similarity_score=round(best_total, 4),
        reasons=top_reasons,
    )


def aggregate_seed_features(
    profiles: list[TrackProfile],
) -> dict[str, float]:
    """Average audio features across seeds for Spotify target parameters."""
    if not profiles:
        return {}
    keys = [
        "tempo",
        "danceability",
        "energy",
        "valence",
        "acousticness",
        "instrumentalness",
    ]
    result: dict[str, float] = {}
    for key in keys:
        vals = [getattr(p.features, key) for p in profiles]
        result[key] = sum(vals) / len(vals)
    return result


# ── utilities ──────────────────────────────────────────────────────


def _resample(values: list[float], target_len: int) -> list[float]:
    """Simple linear resampling of a list to a fixed length."""
    if len(values) == target_len:
        return values
    if len(values) == 0:
        return [0.0] * target_len
    result = []
    for i in range(target_len):
        pos = i * (len(values) - 1) / (target_len - 1) if target_len > 1 else 0
        lo = int(pos)
        hi = min(lo + 1, len(values) - 1)
        frac = pos - lo
        result.append(values[lo] * (1 - frac) + values[hi] * frac)
    return result


def _variance(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    return sum((v - mean) ** 2 for v in values) / len(values)

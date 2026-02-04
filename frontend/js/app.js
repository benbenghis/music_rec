// ── state ──────────────────────────────────────────────────────────

const favorites = new Map(); // track_id -> TrackSummary

// ── DOM refs ──────────────────────────────────────────────────────

const searchInput = document.getElementById("search-input");
const searchBtn = document.getElementById("search-btn");
const searchResults = document.getElementById("search-results");
const favoritesSection = document.getElementById("favorites-section");
const favoritesList = document.getElementById("favorites-list");
const favCount = document.getElementById("fav-count");
const recommendBtn = document.getElementById("recommend-btn");
const loadingSection = document.getElementById("loading-section");
const resultsSection = document.getElementById("results-section");
const resultsList = document.getElementById("results-list");
const startOverBtn = document.getElementById("start-over-btn");

// ── API helpers ───────────────────────────────────────────────────

async function apiSearch(query) {
    const resp = await fetch(`/api/search?q=${encodeURIComponent(query)}&limit=10`);
    if (!resp.ok) throw new Error(await resp.text());
    return resp.json();
}

async function apiRecommend(trackIds, numResults = 20) {
    const resp = await fetch("/api/recommend", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ track_ids: trackIds, num_results: numResults }),
    });
    if (!resp.ok) throw new Error(await resp.text());
    return resp.json();
}

// ── rendering ─────────────────────────────────────────────────────

function renderTrackCard(track, { isSelected = false, isFavorite = false } = {}) {
    const card = document.createElement("div");
    card.className = `track-card${isSelected ? " selected" : ""}${isFavorite ? " fav-card" : ""}`;
    card.dataset.id = track.id;

    const img = track.album_art
        ? `<img src="${track.album_art}" alt="">`
        : `<img src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 48 48'%3E%3Crect fill='%232a2e38' width='48' height='48'/%3E%3Ctext x='24' y='28' text-anchor='middle' fill='%236c5ce7' font-size='18'%3E%E2%99%AA%3C/text%3E%3C/svg%3E" alt="">`;

    const action = isFavorite ? "&#x2715;" : isSelected ? "&#x2713;" : "&#x2b;";

    card.innerHTML = `
        ${img}
        <div class="track-info">
            <div class="track-name">${escHtml(track.name)}</div>
            <div class="track-artist">${escHtml(track.artists.join(", "))} &middot; ${escHtml(track.album)}</div>
        </div>
        <div class="track-action">${action}</div>
    `;

    if (isFavorite) {
        card.addEventListener("click", () => removeFavorite(track.id));
    } else {
        card.addEventListener("click", () => toggleFavorite(track));
    }

    return card;
}

function renderResults(recommendations) {
    resultsList.innerHTML = "";

    if (recommendations.length === 0) {
        resultsList.innerHTML = `<p class="hint">No recommendations found. Try different seed songs.</p>`;
        return;
    }

    for (const rec of recommendations) {
        const card = document.createElement("div");
        card.className = "result-card";

        const img = rec.track.album_art
            ? `<img src="${rec.track.album_art}" alt="">`
            : `<img src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 56 56'%3E%3Crect fill='%232a2e38' width='56' height='56'/%3E%3Ctext x='28' y='34' text-anchor='middle' fill='%236c5ce7' font-size='22'%3E%E2%99%AA%3C/text%3E%3C/svg%3E" alt="">`;

        const scorePercent = Math.round(rec.similarity_score * 100);

        const reasonTags = rec.reasons
            .map(
                (r) =>
                    `<span class="reason-tag" data-cat="${escHtml(r.category)}">${escHtml(r.detail)}</span>`
            )
            .join("");

        card.innerHTML = `
            <div class="result-header">
                ${img}
                <div class="result-meta">
                    <div class="track-name">${escHtml(rec.track.name)}</div>
                    <div class="track-artist">${escHtml(rec.track.artists.join(", "))} &middot; ${escHtml(rec.track.album)}</div>
                </div>
                <div class="result-score">
                    <div class="score-value">${scorePercent}%</div>
                    <div class="score-label">match</div>
                </div>
            </div>
            <div class="result-reasons">${reasonTags}</div>
        `;

        resultsList.appendChild(card);
    }
}

function refreshFavorites() {
    favoritesList.innerHTML = "";
    favCount.textContent = favorites.size;

    if (favorites.size > 0) {
        favoritesSection.classList.remove("hidden");
        recommendBtn.disabled = false;
    } else {
        favoritesSection.classList.add("hidden");
        recommendBtn.disabled = true;
    }

    for (const track of favorites.values()) {
        favoritesList.appendChild(renderTrackCard(track, { isFavorite: true }));
    }

    // update selected state in search results
    for (const card of searchResults.querySelectorAll(".track-card")) {
        const id = card.dataset.id;
        if (favorites.has(id)) {
            card.classList.add("selected");
            card.querySelector(".track-action").innerHTML = "&#x2713;";
        } else {
            card.classList.remove("selected");
            card.querySelector(".track-action").innerHTML = "&#x2b;";
        }
    }
}

// ── actions ───────────────────────────────────────────────────────

function toggleFavorite(track) {
    if (favorites.has(track.id)) {
        favorites.delete(track.id);
    } else {
        if (favorites.size >= 10) return;
        favorites.set(track.id, track);
    }
    refreshFavorites();
}

function removeFavorite(trackId) {
    favorites.delete(trackId);
    refreshFavorites();
}

async function doSearch() {
    const query = searchInput.value.trim();
    if (!query) return;

    searchResults.innerHTML = `<p class="hint">Searching...</p>`;

    try {
        const tracks = await apiSearch(query);
        searchResults.innerHTML = "";

        if (tracks.length === 0) {
            searchResults.innerHTML = `<p class="hint">No results found.</p>`;
            return;
        }

        for (const track of tracks) {
            const isSelected = favorites.has(track.id);
            searchResults.appendChild(renderTrackCard(track, { isSelected }));
        }
    } catch (err) {
        searchResults.innerHTML = `<p class="hint" style="color:var(--red)">Search failed: ${escHtml(err.message)}</p>`;
    }
}

async function doRecommend() {
    if (favorites.size === 0) return;

    // show loading, hide others
    loadingSection.classList.remove("hidden");
    resultsSection.classList.add("hidden");
    document.getElementById("search-section").classList.add("hidden");
    favoritesSection.classList.add("hidden");

    try {
        const trackIds = Array.from(favorites.keys());
        const recommendations = await apiRecommend(trackIds, 20);

        loadingSection.classList.add("hidden");
        resultsSection.classList.remove("hidden");
        renderResults(recommendations);
    } catch (err) {
        loadingSection.classList.add("hidden");
        document.getElementById("search-section").classList.remove("hidden");
        favoritesSection.classList.remove("hidden");
        alert("Recommendation failed: " + err.message);
    }
}

function startOver() {
    favorites.clear();
    searchResults.innerHTML = "";
    searchInput.value = "";
    resultsSection.classList.add("hidden");
    loadingSection.classList.add("hidden");
    document.getElementById("search-section").classList.remove("hidden");
    refreshFavorites();
}

// ── utils ─────────────────────────────────────────────────────────

function escHtml(str) {
    const div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
}

// ── event listeners ───────────────────────────────────────────────

searchBtn.addEventListener("click", doSearch);
searchInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") doSearch();
});
recommendBtn.addEventListener("click", doRecommend);
startOverBtn.addEventListener("click", startOver);

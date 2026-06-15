const songOptions = window.songOptions || [];

function normalizeText(value) {
  return String(value || "").trim().toLowerCase();
}

function findSongOption(query) {
  const normalizedQuery = normalizeText(query);

  if (!normalizedQuery) {
    return null;
  }

  return songOptions.find((song) => {
    const displayValue = `${song.track_name} — ${song.primary_artist_name}`;
    return normalizeText(displayValue) === normalizedQuery;
  });
}

function formatProbability(value) {
  return `${(Number(value || 0) * 100).toFixed(1)}%`;
}

function renderPrediction(result) {
  const box = document.querySelector("#prediction-result");

  if (!box) {
    return;
  }

  if (result.error) {
    box.innerHTML = `<strong>Prediction error</strong><span class="muted">${result.error}</span>`;
    return;
  }

  const status = result.churned ? "Churned" : "Active";
  const matched = result.matched_track;
  const matchedCopy = matched
    ? `${matched.track_name} — ${matched.artist}`
    : "Manual feature scenario";

  box.innerHTML = `
    <strong>${status}</strong>
    <span class="muted">${matchedCopy}</span>
    <dl>
      <dt>Probability</dt>
      <dd>${formatProbability(result.churn_probability)}</dd>
      <dt>Matched locally</dt>
      <dd>${matched ? "Yes" : "No"}</dd>
    </dl>
  `;
}

async function postPrediction(payload) {
  const response = await fetch("/predict", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  const result = await response.json();
  renderPrediction(result);
}

function setupSongPrediction() {
  const form = document.querySelector("#song-predict-form");
  const input = document.querySelector("#song-query");

  if (!form || !input) {
    return;
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();

    const match = findSongOption(input.value);
    const payload = match
      ? { track_id: match.track_id }
      : { track_name: input.value };

    postPrediction(payload);
  });
}

function setupFeaturePrediction() {
  const form = document.querySelector("#feature-predict-form");

  if (!form) {
    return;
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();

    const features = {};
    const formData = new FormData(form);

    formData.forEach((value, key) => {
      features[key] = Number(value);
    });

    postPrediction({ features });
  });
}

function setupTableFilters() {
  const table = document.querySelector("#tracks-table");
  const search = document.querySelector("#table-search");
  const segments = Array.from(document.querySelectorAll(".segment"));

  if (!table || !search || !segments.length) {
    return;
  }

  let activeStatus = "all";
  const rows = Array.from(table.querySelectorAll("tbody tr"));

  function applyFilters() {
    const query = normalizeText(search.value);

    rows.forEach((row) => {
      const rowStatus = row.dataset.status;
      const rowSearch = row.dataset.search || "";
      const statusMatches = activeStatus === "all" || rowStatus === activeStatus;
      const queryMatches = !query || rowSearch.includes(query);

      row.hidden = !(statusMatches && queryMatches);
    });
  }

  segments.forEach((button) => {
    button.addEventListener("click", () => {
      segments.forEach((item) => item.classList.remove("is-active"));
      button.classList.add("is-active");
      activeStatus = button.dataset.status || "all";
      applyFilters();
    });
  });

  search.addEventListener("input", applyFilters);
}

setupSongPrediction();
setupFeaturePrediction();
setupTableFilters();

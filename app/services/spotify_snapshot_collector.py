import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
import requests
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = BASE_DIR / ".env"

load_dotenv(ENV_FILE)

CLIENT_ID = (
    os.getenv("Sportify_client_ID")
    or os.getenv("Spotify_client_ID")
    or os.getenv("SPOTIFY_CLIENT_ID")
)

CLIENT_SECRET = (
    os.getenv("client_secret")
    or os.getenv("SPOTIFY_CLIENT_SECRET")
)
TOKEN_FILE = BASE_DIR / "data" / "raw" / "spotify_tokens.json"
API_BASE_URL = "https://api.spotify.com/v1"

REQUEST_DELAY_SECONDS = 0.35
SNAPSHOT_DIR = BASE_DIR / "data" / "raw" / f"spotify_snapshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}"


def read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def write_json(path: Path, data: dict | list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)


def token_is_expired(tokens: dict) -> bool:
    created_at = datetime.fromisoformat(tokens["created_at"].replace("Z", "+00:00"))
    expires_at = created_at.timestamp() + tokens["expires_in"] - 60
    return datetime.now(timezone.utc).timestamp() > expires_at


def refresh_access_token(tokens: dict) -> dict:
    response = requests.post(
        "https://accounts.spotify.com/api/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": tokens["refresh_token"],
        },
        auth=(CLIENT_ID, CLIENT_SECRET),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=30,
    )

    response.raise_for_status()
    new_data = response.json()

    updated_tokens = {
        **tokens,
        "access_token": new_data["access_token"],
        "expires_in": new_data["expires_in"],
        "token_type": new_data.get("token_type", tokens.get("token_type")),
        "scope": new_data.get("scope", tokens.get("scope")),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    write_json(TOKEN_FILE, updated_tokens)
    return updated_tokens


def get_access_token() -> str:
    tokens = read_json(TOKEN_FILE)

    if token_is_expired(tokens):
        tokens = refresh_access_token(tokens)

    return tokens["access_token"]


def spotify_get(endpoint: str, params: dict | None = None) -> dict:
    access_token = get_access_token()

    response = requests.get(
        f"{API_BASE_URL}{endpoint}",
        params=params or {},
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=30,
    )

    if response.status_code == 429:
        wait_seconds = int(response.headers.get("Retry-After", 2))
        print(f"Rate limit. Waiting {wait_seconds} seconds...")
        time.sleep(wait_seconds)
        return spotify_get(endpoint, params)

    response.raise_for_status()
    return response.json()


def collect_paged(endpoint: str, params: dict | None = None) -> dict:
    all_items = []
    pages = []
    offset = 0

    while True:
        time.sleep(REQUEST_DELAY_SECONDS)

        page = spotify_get(
            endpoint,
            {
                **(params or {}),
                "limit": 50,
                "offset": offset,
            },
        )

        pages.append(page)
        all_items.extend(page.get("items", []))

        if not page.get("next"):
            break

        offset += page.get("limit", 50)

    return {
        "endpoint": endpoint,
        "params": params or {},
        "total_reported_by_spotify": pages[0].get("total") if pages else 0,
        "total_collected": len(all_items),
        "page_count": len(pages),
        "items": all_items,
        "raw_pages": pages,
    }


def save_snapshot_file(name: str, data: dict | list) -> str:
    path = SNAPSHOT_DIR / name
    write_json(path, data)
    return str(path)


def main() -> None:
    if not CLIENT_ID or not CLIENT_SECRET:
        raise RuntimeError("Missing Sportify_client_ID or client_secret in .env")

    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "snapshot_dir": str(SNAPSHOT_DIR),
        "files": {},
    }

    print("Collecting saved tracks...")
    saved_tracks = collect_paged("/me/tracks")
    manifest["files"]["saved_tracks"] = save_snapshot_file("saved_tracks.json", saved_tracks)

    print("Collecting saved albums...")
    saved_albums = collect_paged("/me/albums")
    manifest["files"]["saved_albums"] = save_snapshot_file("saved_albums.json", saved_albums)

    print("Collecting recently played...")
    recently_played = spotify_get("/me/player/recently-played", {"limit": 50})
    manifest["files"]["recently_played"] = save_snapshot_file("recently_played.json", recently_played)

    for time_range in ["short_term", "medium_term", "long_term"]:
        print(f"Collecting top tracks: {time_range}")
        top_tracks = collect_paged("/me/top/tracks", {"time_range": time_range})
        manifest["files"][f"top_tracks_{time_range}"] = save_snapshot_file(
            f"top_tracks_{time_range}.json",
            top_tracks,
        )

        print(f"Collecting top artists: {time_range}")
        top_artists = collect_paged("/me/top/artists", {"time_range": time_range})
        manifest["files"][f"top_artists_{time_range}"] = save_snapshot_file(
            f"top_artists_{time_range}.json",
            top_artists,
        )

    print("Collecting playlists...")
    playlists = collect_paged("/me/playlists")
    manifest["files"]["playlists"] = save_snapshot_file("playlists.json", playlists)

    manifest["files"]["manifest"] = save_snapshot_file("manifest.json", manifest)

    print("\nSnapshot complete.")
    print(f"Saved in: {SNAPSHOT_DIR}")


if __name__ == "__main__":
    main()
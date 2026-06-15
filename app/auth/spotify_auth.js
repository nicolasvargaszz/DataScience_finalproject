require("dotenv").config();

const express = require("express");
const crypto = require("crypto");
const fs = require("fs/promises");
const path = require("path");

const app = express();

const PORT = Number(process.env.SPOTIFY_AUTH_PORT || 8888);


const CLIENT_ID = process.env.SPOTIFY_CLIENT_ID;
const CLIENT_SECRET = process.env.SPOTIFY_CLIENT_SECRET;
const REDIRECT_URI = process.env.SPOTIFY_REDIRECT_URI || `http://127.0.0.1:${PORT}/callback`;


const SCOPES = [
  "user-library-read",
  "user-top-read",
  "user-read-recently-played",
  "playlist-read-private",
  "playlist-read-collaborative"
].join(" ");

const TOKEN_FILE = path.join(
  __dirname,
  "..",
  "..",
  "data",
  "raw",
  "spotify_tokens.json"
);

let expectedState = null;

function validateEnvironment() {
  if (!CLIENT_ID || !CLIENT_SECRET) {
    throw new Error(
      "Missing Spotify credentials. Check Sportify_client_ID and client_secret in your .env file."
    );
  }
}

function generateState() {
  return crypto.randomBytes(16).toString("hex");
}

function buildBasicAuthHeader() {
  const credentials = Buffer.from(`${CLIENT_ID}:${CLIENT_SECRET}`).toString(
    "base64"
  );

  return `Basic ${credentials}`;
}

async function exchangeCodeForToken(code) {
  const body = new URLSearchParams({
    grant_type: "authorization_code",
    code: code,
    redirect_uri: REDIRECT_URI
  });

  const response = await fetch("https://accounts.spotify.com/api/token", {
    method: "POST",
    headers: {
      Authorization: buildBasicAuthHeader(),
      "Content-Type": "application/x-www-form-urlencoded"
    },
    body: body
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(`Spotify token request failed: ${JSON.stringify(data)}`);
  }

  return data;
}

async function saveTokens(tokens) {
  const tokenPayload = {
    access_token: tokens.access_token,
    refresh_token: tokens.refresh_token,
    token_type: tokens.token_type,
    scope: tokens.scope,
    expires_in: tokens.expires_in,
    created_at: new Date().toISOString()
  };

  await fs.mkdir(path.dirname(TOKEN_FILE), { recursive: true });
  await fs.writeFile(TOKEN_FILE, JSON.stringify(tokenPayload, null, 2));

  return TOKEN_FILE;
}

app.get("/health", (request, response) => {
  response.json({
    status: "ok",
    client_id_loaded: Boolean(CLIENT_ID),
    client_secret_loaded: Boolean(CLIENT_SECRET),
    redirect_uri: REDIRECT_URI
  });
});

app.get("/login", (request, response) => {
  validateEnvironment();

  expectedState = generateState();

  const params = new URLSearchParams({
    response_type: "code",
    client_id: CLIENT_ID,
    scope: SCOPES,
    redirect_uri: REDIRECT_URI,
    state: expectedState,
    show_dialog: "true"
  });

  response.redirect(`https://accounts.spotify.com/authorize?${params}`);
});

app.get("/callback", async (request, response) => {
  const { code, state, error } = request.query;

  if (error) {
    return response.status(400).json({
      ok: false,
      error
    });
  }

  if (!code) {
    return response.status(400).json({
      ok: false,
      error: "Missing authorization code from Spotify."
    });
  }

  if (!state || state !== expectedState) {
    return response.status(400).json({
      ok: false,
      error: "State mismatch. Possible invalid OAuth callback."
    });
  }

  try {
    const tokens = await exchangeCodeForToken(code);
    const savedTo = await saveTokens(tokens);

    response.json({
      ok: true,
      message: "Spotify OAuth connection successful.",
      saved_to: savedTo,
      token_type: tokens.token_type,
      expires_in: tokens.expires_in,
      scopes: tokens.scope.split(" "),
      has_refresh_token: Boolean(tokens.refresh_token)
    });
  } catch (error) {
    response.status(500).json({
      ok: false,
      error: error.message
    });
  }
});

app.listen(PORT, () => {
  console.log(`Spotify OAuth server running on http://127.0.0.1:${PORT}`);
  console.log(`Start login at http://127.0.0.1:${PORT}/login`);
});
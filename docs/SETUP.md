# Setup and Cookies

1. Copy `.env.example` to `.env`.
2. Run `docker compose up --build -d`.
3. Open `http://SERVER-IP:8080/setup`.
4. Choose Gemini, OpenAI, or Ollama; enter its model settings and credentials.
5. Upload an Instagram Netscape-format `cookies.txt`.

Settings and cookies are written under `data/secrets` with restrictive in-container permissions. Stored secret values are never returned by the API. Replacing a key or cookie file is supported; leaving an existing key field blank keeps it.

Cookie uploads are capped at 5 MB and must contain Instagram domains. Reel to MD warns when `sessionid` is missing or detectably expired. Export only Instagram cookies when possible. Browser-profile extraction is available on bare metal with `reelmd config extract-cookies --browser BROWSER`; mounting a browser profile into a container increases exposure and is an advanced workflow.

The application has no login. Anyone who can reach it can replace settings, so keep it on a trusted LAN or protect it upstream.

# ReChord Open FLAC — starter add-on v1.0

Independent hobby implementation of the public BitChord HTTP add-on protocol for ReChord. No APK modification or account credentials are needed. Not affiliated with either app.

## What it plays
- Original native FLAC files you place in `music/`, including nested folders. Use audio you have permission to stream.
- An included three-second, 16-bit/44.1 kHz generated test tone.
- Optional online Internet Archive search, limited to items explicitly marked CC0 or Public Domain Mark, returning only FLAC files. Archive rights metadata is uploader-supplied and not proof of rights; check the original item page if in doubt. No commercial streaming service catalogue or DRM bypass. Archive sample rate and bit depth are not invented: they are omitted when unknown. A FLAC container cannot prove that a source was never transcoded from lossy audio.

## Run on Windows, macOS, Linux
Install Python 3.10 or later. Extract this archive, open a terminal in the extracted folder, and run:

```sh
python server.py
```

No pip dependencies. On Windows use `py server.py` if `python` is unavailable; on macOS/Linux use `python3 server.py` if needed. Open `http://127.0.0.1:8080/manifest.json` and `http://127.0.0.1:8080/search?q=ReChord%20Test%20Tone` in the same computer's browser. The latter should find the demo. Connect your phone and computer to the same trusted Wi-Fi. Find the computer's LAN IP (Windows: `ipconfig`). If it is `192.168.1.100`, the phone's add-on URL would be `http://192.168.1.100:8080/manifest.json` (replace with your actual IP). If Android or ReChord rejects plain HTTP, deploy using HTTPS below. Do not open router ports or expose your private music folder to the public internet. Allow the port on your private network only if your firewall requires it.

In ReChord: Settings > Sources > Add an addon > paste URL > Test > Save. Move it above JioSaavn and YouTube Music if your app supports reordering. Search for ReChord Test Tone (the demo may only appear if your app surfaces add-on search results; otherwise use the browser endpoint to test). Look at playback audio information for actual codec and metadata. If no match exists, the app should fall back to its other sources. Phone playback has not been tested here.

## Deploy an online-only/demo copy using Render
1. Create a GitHub repository and upload `server.py`, `README.md`, `test_server.py`, `demo/test.flac` and `.gitignore` (preserve folder names). Do not upload private or commercial audio. The `music/` folder is optional.
2. At https://dashboard.render.com create a Web Service connected to the repository. Select Python 3 and the Free instance if available. Set Build Command to `python -m py_compile server.py` and Start Command to `python server.py`. Set health check path to `/health` if desired. The service listens on Render's PORT and uses RENDER_EXTERNAL_URL for absolute HTTPS media links.
3. After successful deployment, open your actual Render URL followed by `/manifest.json`. Paste that actual URL into ReChord. A free instance may sleep and cause the first request to time out; open `/health` in a browser to wake it before testing. The service is publicly accessible: only serve material you can publish.

The server is a hobby starter, not hardened for public high traffic. It has no per-user auth or rate limiting. It does not log queries itself, but hosting infrastructure and Archive may log requests. It sends search terms to Archive only when online search is enabled and local search misses. Disable Archive via `ARCHIVE_ENABLED=0` if desired. For non-Render HTTPS hosting, set `PUBLIC_BASE_URL` to the actual external HTTPS root. `PORT` changes the listening port, `MUSIC_DIR` changes the music folder. Restart after changing environment variables. Files are scanned on each request, suitable for small collections, not large libraries. Local files are served unmodified with HTTP byte ranges.

## Tests
`python -m unittest -v` runs HTTP manifest, search, stream, media byte integrity, range/HEAD, missing-track tests and mocked Archive search/license checks. No live Archive or Android playback test is included. The archive search is intentionally conservative and not a full music discovery engine. Network failures yield no match so the client can fall back. The optional upstream BitChord-only auth flag is omitted for fork compatibility; no third-party authentication is bypassed.

## Protocol references
- https://bitchord.kushagrasingh.in/docs
- https://github.com/kushagrasinghx/BitChord
- https://github.com/dabestakoh/ReChord
- https://archive.org/developers
- https://render.com/docs/web-services

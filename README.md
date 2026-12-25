# SSSnaker Map Viewer

Renders the current arena season's maps with the secret passage entrances marked,
and publishes them as a static page with GitHub Actions + GitHub Pages.

## Run locally

    pip install -r requirements.txt
    export MAP_AES_KEY=... MAP_AES_IV=...     # PowerShell: $env:MAP_AES_KEY="..."
    python build_site.py
    python -m http.server -d site

## Deploy

1. Settings > Secrets and variables > Actions: add `MAP_AES_KEY` and `MAP_AES_IV`.
2. Settings > Pages > Source: **GitHub Actions**.
3. Actions > Build and deploy maps > Run workflow.

This is an unofficial fan tool. Game art belongs to its owner and is not stored in this repository.

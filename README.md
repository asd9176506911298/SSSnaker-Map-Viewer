# SSSnaker Map Viewer

Renders the current arena season's maps with the secret passage entrances marked,
and publishes them as a static page with GitHub Actions + GitHub Pages.

## Run locally

    pip install -r requirements.txt
    python build_site.py
    python -m http.server -d site

The config decryption keys are read from the game's own script at build time.
To override them, set `MAP_AES_KEY` and `MAP_AES_IV`.

## Deploy your own copy

1. Fork the repository.
2. Settings > Pages > Source: **GitHub Actions**.
3. Actions tab: enable workflows, then run **Build and deploy maps**.

## License

The code is released under the MIT License. This is an unofficial fan tool:
game art and data belong to their owner and are not covered by the license.

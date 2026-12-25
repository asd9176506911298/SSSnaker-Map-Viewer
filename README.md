# SSSnaker Map Viewer

Renders the current arena season's maps with the secret passage entrances marked,
and publishes them as a static page with GitHub Actions + GitHub Pages.

`data.html` lists arena ranks (attack / HP) and bloodline ranges, with times in the
visitor's time zone, plus the update news in the game's languages. New datasets go in `data.py`.

## Run locally

    pip install -r requirements.txt
    python build_site.py
    python -m http.server -d site

Config decryption uses the built-in keys first. If they stop working, the keys are
read from the game's own script.

## Deploy your own copy

1. Fork the repository.
2. Settings > Pages > Source: **GitHub Actions**.
3. Actions tab: enable workflows, then run **Build and deploy maps**.

## License

The code is released under the MIT License. This is an unofficial fan tool:
game art and data belong to their owner and are not covered by the license.

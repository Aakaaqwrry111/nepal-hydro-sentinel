"""Build frontend/mockup/sentinel.html (single self-contained file) from src/ + data.json.
Usage: python build.py [path/to/leaflet_dir_and_geojson_dir]   (needs leaflet.js/.css and npl_ADM0.min.json / npl_ADM1.min.json)
Default asset dir: ./assets (copy leaflet.js, leaflet.css, npl_*.min.json there; or run with the path)."""
import sys
from pathlib import Path
here = Path(__file__).resolve().parent
assets = Path(sys.argv[1]) if len(sys.argv) > 1 else here / "assets"
safe = lambda s: s.replace("</", "<\\/")
html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Nepal Hydro Sentinel</title>
<style>{(assets/'leaflet.css').read_text(encoding="utf-8")}</style>
<style>{(here/'src/styles.css').read_text(encoding="utf-8")}</style>
<style>{(here/'src/theme.css').read_text(encoding="utf-8")}</style></head>
<body>
{(here/'src/body.html').read_text(encoding="utf-8")}
<script>{(assets/'leaflet.js').read_text(encoding="utf-8")}</script>
<script>
{(here/'src/app.js').read_text(encoding="utf-8").replace('__DATA__', safe((here/'data.json').read_text(encoding="utf-8"))).replace('__ADM0__', safe((assets/'npl_ADM0.min.json').read_text(encoding="utf-8"))).replace('__ADM1__', safe((assets/'npl_ADM1.min.json').read_text(encoding="utf-8")))}
{(here/'src/agents.js').read_text(encoding="utf-8")}
{(here/'src/live.js').read_text(encoding="utf-8")}
{(here/'src/timeline.js').read_text(encoding="utf-8").replace('__TIMELINE__', safe((here/'timeline.json').read_text(encoding="utf-8")))}
{(here/'src/chat.js').read_text(encoding="utf-8")}
{(here/'src/ux.js').read_text(encoding="utf-8")}
</script></body></html>"""
out = here / "sentinel.html"
out.write_text(html, encoding="utf-8")
print("wrote", out, len(html) // 1024, "KB")

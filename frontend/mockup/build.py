"""Build frontend/mockup/sentinel.html (single self-contained file) from src/ + data.json.
Usage: python build.py [path/to/leaflet_dir_and_geojson_dir]   (needs leaflet.js/.css and npl_ADM0.min.json / npl_ADM1.min.json)
Default asset dir: ./assets (copy leaflet.js, leaflet.css, npl_*.min.json there; or run with the path)."""
import sys
from pathlib import Path
here = Path(__file__).resolve().parent
assets = Path(sys.argv[1]) if len(sys.argv) > 1 else here / "assets"
safe = lambda s: s.replace("</", "<\\/")
DATA = here.parents[1] / "data"  # warning-time budget JSON (latency_budget, downstream_arrivals, warning_budget_mc)
html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sentinel \u00b7 Nepal hydro early warning</title><link rel="icon" href="data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A//www.w3.org/2000/svg%22%20viewBox%3D%220%200%2064%2064%22%3E%3Crect%20width%3D%2264%22%20height%3D%2264%22%20rx%3D%2214%22%20fill%3D%22%230c0e14%22/%3E%3Csvg%20x%3D%224%22%20y%3D%2214%22%20width%3D%2256%22%20height%3D%2236%22%20viewBox%3D%22210%20740%201510%20450%22%3E%3Cg%20fill%3D%22none%22%20stroke-linecap%3D%22round%22%20stroke-linejoin%3D%22round%22%20stroke-width%3D%2295%22%3E%3Cpath%20d%3D%22M250%201100H398L563%20845L662%201000L801%20785L940%201005%22%20stroke%3D%22%23f1f3f7%22/%3E%3Cpath%20d%3D%22M940%201005C995%201090%201025%201145%201075%201145C1150%201145%201195%20935%201300%20935C1380%20935%201420%201015%201482%201015C1560%201015%201612%20905%201640%20850%22%20stroke%3D%22%2338bdf8%22/%3E%3C/g%3E%3Ccircle%20cx%3D%221645%22%20cy%3D%22838%22%20r%3D%22105%22%20fill%3D%22%23ef4444%22/%3E%3C/svg%3E%3C/svg%3E">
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
{(here/'src/budget.js').read_text(encoding="utf-8").replace('__BUDGET__', safe('{"latency":' + (DATA/'latency_budget.json').read_text(encoding="utf-8") + ',"arrivals":' + (DATA/'downstream_arrivals.json').read_text(encoding="utf-8") + ',"mc":' + (DATA/'warning_budget_mc.json').read_text(encoding="utf-8") + '}'))}
{(here/'src/seismic.js').read_text(encoding="utf-8").replace('__SEISMIC__', safe((DATA/'seismic_feed.json').read_text(encoding="utf-8")))}
</script></body></html>"""
out = here / "sentinel.html"
out.write_text(html, encoding="utf-8")
print("wrote", out, len(html) // 1024, "KB")

"""
Business Finder - the web app.

Run it:
    ./venv/bin/uvicorn web.app:app --reload
    then open http://127.0.0.1:8000

What it does:
  - a search box: type a city, hit Build
  - the build runs in the background (it takes a few minutes the first time)
    while a progress bar updates
  - when it's done you get a results page with three tabs:
      Table      - every business, filter / sort / search / download CSV
      Dashboard  - charts: counts by category, active vs closed, density by ZIP
      Map        - every business as a dot, coloured by active / closed
"""

import os
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))  # import project modules

from pipeline import HERE, OUT_DIR, build_city, slug  # noqa: E402
import webdata  # noqa: E402

WEB_DIR = os.path.dirname(__file__)
app = FastAPI(title="Business Finder")
app.mount("/static", StaticFiles(directory=os.path.join(WEB_DIR, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(WEB_DIR, "templates"))

# ---------------------------------------------------------------- job runner
# Builds are slow (minutes on a cold city), so they run on background threads.
# JOBS holds the live status of each one; the browser polls /api/jobs/<id>.
_pool = ThreadPoolExecutor(max_workers=2)
_lock = threading.Lock()
JOBS: dict[str, dict] = {}


def _run_job(job_id: str, place: str, check_web: bool):
    def progress(message, fraction):
        with _lock:
            JOBS[job_id]["message"] = message
            JOBS[job_id]["fraction"] = fraction

    try:
        result = build_city(place, check_web=check_web, progress=progress)
        with _lock:
            JOBS[job_id].update(state="done", result=result,
                                slug=result["slug"], fraction=1.0,
                                message="done")
    except Exception as e:  # noqa: BLE001 - surface any failure to the page
        with _lock:
            JOBS[job_id].update(state="error", error=str(e), message="failed")


# ---------------------------------------------------------------- pages
@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(
        request, "home.html", {"cities": webdata.list_cities()})


@app.post("/build")
def build(place: str = Form(...), check_web: str = Form("")):
    place = place.strip()
    if not place:
        return RedirectResponse("/", status_code=303)
    job_id = uuid.uuid4().hex[:12]
    with _lock:
        JOBS[job_id] = {"state": "running", "place": place,
                        "message": "starting", "fraction": None}
    _pool.submit(_run_job, job_id, place, check_web == "on")
    return RedirectResponse(f"/building/{job_id}", status_code=303)


@app.get("/building/{job_id}", response_class=HTMLResponse)
def building(request: Request, job_id: str):
    with _lock:
        job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "No such job")
    return templates.TemplateResponse(
        request, "building.html", {"job_id": job_id, "place": job["place"]})


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    with _lock:
        job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "No such job")
    return JSONResponse({k: job.get(k) for k in
                         ("state", "message", "fraction", "slug", "error")})


@app.get("/city/{city_slug}", response_class=HTMLResponse)
def city_page(request: Request, city_slug: str):
    found = webdata.resolve_slug(city_slug)
    if not found:
        raise HTTPException(404, "City not built yet")
    city, state = found
    return templates.TemplateResponse(request, "city.html", {
        "slug": city_slug, "summary": webdata.city_summary(city, state)})


@app.get("/city/{city_slug}/download")
def download(city_slug: str):
    path = os.path.join(OUT_DIR, city_slug + ".csv")
    if not os.path.exists(path):
        raise HTTPException(404, "No CSV yet")
    return FileResponse(path, filename=city_slug + ".csv", media_type="text/csv")


# ---------------------------------------------------------------- data api
def _city_or_404(city_slug):
    found = webdata.resolve_slug(city_slug)
    if not found:
        raise HTTPException(404, "City not built yet")
    return found


@app.get("/api/city/{city_slug}/businesses")
def api_businesses(city_slug: str, q: str = "", group: str = "",
                   status: str = "", zip: str = "", all: int = 0,
                   sort: str = "name", desc: int = 0,
                   limit: int = 50, offset: int = 0):
    city, state = _city_or_404(city_slug)
    return webdata.business_page(
        city, state, q=q, group=group, status=status, zip_=zip,
        in_city_only=not all, sort=sort, desc=bool(desc),
        limit=min(limit, 500), offset=offset)


@app.get("/api/city/{city_slug}/stats")
def api_stats(city_slug: str):
    city, state = _city_or_404(city_slug)
    return webdata.stats(city, state)


@app.get("/api/city/{city_slug}/map")
def api_map(city_slug: str, all: int = 0):
    city, state = _city_or_404(city_slug)
    return webdata.map_points(city, state, in_city_only=not all)

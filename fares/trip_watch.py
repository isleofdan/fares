"""Bounded exact-date collector for Spine's private saved trip watches."""
import json
import os
import re
import stat
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timezone

BASE = "http://spine-dan.internal:8080/internal/fares/watches"
LIMIT = 10

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def call(path, token, data=None):
    if path not in ("/due", "/results"):
        raise ValueError("Unknown collector endpoint")
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    request = urllib.request.Request(
        BASE + path,
        data=None if data is None else json.dumps(data).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        method="GET" if data is None else "POST",
    )
    with op.open(request, timeout=15) as resp:
        return json.loads(resp.read(65537))

def utcstamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z")

def validate_job(job):
    if not isinstance(job, dict) or set(job) != {"id","trip","version"}:
        raise ValueError("Invalid watch job")
    if not isinstance(job["id"], str) or not re.fullmatch(r"fare-watch-[a-f0-9-]{36}", job["id"]):
        raise ValueError("Invalid watch id")
    if type(job["version"]) != int or job["version"] < 1:
        raise ValueError("Invalid watch version")
    trip = job["trip"]
    if not isinstance(trip, dict) or set(trip) != {"origin","dest","depart","return","cabin"}:
        raise ValueError("Invalid watch query")
    if not all(isinstance(trip[k], str) and re.fullmatch(r"[A-Z]{3}", trip[k]) for k in ("origin","dest")) or trip["origin"] == trip["dest"]:
        raise ValueError("Invalid watch route")
    for k in ("depart","return"):
        if not isinstance(trip[k],str) or date.fromisoformat(trip[k]).isoformat() != trip[k]:
            raise ValueError("Invalid watch date")
    if trip["cabin"] not in ("business","first") or trip["return"] < trip["depart"]:
        raise ValueError("Invalid watch cabin or dates")
    return trip

def clean_rows(rows, trip):
    choices = {0: [], 1: []}
    for row in rows:
        if row.get("outbound_date") != trip["depart"]:
            continue
        for k, field in (("origin","origin_airport"),("dest","dest_airport")):
            if trip[k] in CITY_AIRPORTS and row.get(field) not in CITY_AIRPORTS[trip[k]]:
                break
            if trip[k] in KNOWN_AIRPORTS and row.get(field) != trip[k]:
                break
        else:
            # Business search requires business or better on every outbound leg.
            # First accepts mixed first/business, but only with at least one first leg.
            cabins = str(row.get("segment_cabins","")).split(",")
            if not all(c in ("business","first") for c in cabins) or (trip["cabin"] == "first" and "first" not in cabins):
                continue
            n,p,f = row.get("stops"),row.get("price"),row.get("flight_numbers")
            if type(n) != int or n not in choices or type(p) != int or not 0 < p <= 1000000 or not isinstance(f,str) or not re.fullmatch(r"[A-Z0-9 ]{1,60}", f):
                continue
            choices[n].append((p,f))
    best = [dict(zip(("price","flights"),min(choices[n]))) if choices[n] else None for n in (0,1)]
    return {"state":"observed" if any(best) else "no-match" if rows else "empty", "nonstop":best[0], "connection":best[1]}

# City codes are valid inputs as well. These common single-airport lookups get
# one further check; other city/airport membership is taken from the query source.
CITY_AIRPORTS = {"TYO": {"HND","NRT"}, "NYC":{"JFK","LGA","EWR"}, "LON":{"LHR","LGW","LCY","LTN","STN","SEN"}}
KNOWN_AIRPORTS = frozenset(("HND","NRT","IAH","HOU","DTW","TLV","BCN","LHR","LGW","JFK","EWR","LAX","SFO","SEA","ORD","DFW","FCO","CDG","FRA"))

def run(token, *, api, search, blocked, sleep=time.sleep):
    if not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{64}", token):
        raise ValueError("Set a dedicated trip-watch key before running collection")
    jobs = api("/due",token).get("due")
    if not isinstance(jobs,list) or len(jobs)>LIMIT:
        raise ValueError("Invalid number of due watches")
    specs = [validate_job(j) for j in jobs]
    counts = {"checked":0,"unavailable":0,"raced":0}
    for job, trip in zip(jobs,specs):
        if counts["checked"] or counts["raced"]:
            sleep(2)
        unavailable = False
        try:
            outcome = clean_rows(search(trip["dest"],trip["cabin"],trip["depart"],trip["return"],origin=trip["origin"]).itineraries, trip)
        except blocked:
            unavailable = True
            outcome = {"state":"unavailable","nonstop":None,"connection":None}
        except Exception:
            # Fail closed on connectivity/format errors, without exposing routes
            # or authentication through logs. No more source requests this run.
            unavailable = True
            outcome = {"state":"unavailable","nonstop":None,"connection":None}
        try:
            api("/results",token,{"id":job["id"],"version":job["version"],"result":{"at":utcstamp(),**outcome}})
            counts["checked"]+=1
        except urllib.error.HTTPError as e:
            if e.code != 409:
                raise
            counts["raced"]+=1
        if unavailable:
            counts["unavailable"]+=1
            break
    return counts

def load_key():
    if "FARES_WATCH_KEY" in os.environ:
        return os.environ["FARES_WATCH_KEY"]
    from . import config
    fd = os.open(config.DATA_DIR / "trip-watch.key", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        meta = os.fstat(stream.fileno())
        if not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.geteuid() or stat.S_IMODE(meta.st_mode) != 0o600:
            raise ValueError("Trip-watch key file needs to be owner-only")
        return stream.read(67).decode("ascii").rstrip("\n")

def main():
    from . import gflights
    try:
        result = run(load_key(), api=call,search=gflights.search,blocked=gflights.Blocked)
    except Exception as exc:
        print("Trip-watch collector could not complete (" + type(exc).__name__ + ").")
        return 1
    print("Trip-watch collector:", json.dumps(result))
    return int(bool(result["unavailable"]))

if __name__ == "__main__":
    raise SystemExit(main())

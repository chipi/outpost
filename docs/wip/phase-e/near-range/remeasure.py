import bisect, collections, math, sys
from pathlib import Path
from runfile.catalog import Catalog
cat = Catalog(Path(sys.argv[1])); cat.scan_paths()
raw_bins = collections.defaultdict(lambda: [0, 0]); map_bins = collections.defaultdict(lambda: [0, 0])
seen_hist = collections.Counter(); runs = looks = 0; shown = 0; truth_runs = 0
for rid in sorted(k for k in cat.paths if k.startswith("duck/")):
    try:
        data = cat.get(rid).data; sem = data.sem
    except Exception as e:
        continue
    if not sem["sightings"] or not sem["objects"]:
        continue
    runs += 1
    fr = getattr(data, "frames", None)
    if fr and any(fr.get("truth") or []):
        truth_runs += 1
    ots = [o["t"] for o in sem["objects"]]
    for s in sem["sightings"]:
        for d in s["seen"]:
            if d.get("range_m") is not None:
                seen_hist[round(math.floor(d["range_m"] * 10) / 10, 1)] += 1
        i = bisect.bisect_right(ots, s["t"]) - 1
        if i < 0: continue
        looks += 1
        x0, y0, yaw = s["pose"][:3]; half = math.radians(s["hfov_deg"] or 60) / 2
        c, sn = math.cos(yaw), math.sin(yaw)
        mapped = [(d.get("kind"), x0 + c * d["x"] - sn * d["y"], y0 + sn * d["x"] + c * d["y"], d.get("range_m")) for d in s["seen"]]
        for o in sem["objects"][i]["objects"]:
            if not o.get("confirmed"): continue
            r = math.dist((x0, y0), (o["x"], o["y"])); b = math.atan2(o["y"] - y0, o["x"] - x0) - yaw
            if r > (s["range_m"] or 3.0) or abs(math.atan2(math.sin(b), math.cos(b))) > half: continue
            raw = any(d.get("kind") == o["kind"] and math.dist((d["x"], d["y"]), (o["x"], o["y"])) < 0.5 for d in s["seen"])
            mp = any(k == o["kind"] and math.dist((mx, my), (o["x"], o["y"])) < 0.5 for k, mx, my, _ in mapped)
            k = round(math.floor(r * 10) / 10, 1)
            raw_bins[k][0] += 1; raw_bins[k][1] += raw; map_bins[k][0] += 1; map_bins[k][1] += mp
            if shown < 6 and r < 1.0 and s["seen"]:
                shown += 1
                print(f"SAMPLE {rid} t={s['t']:.1f} pose=({x0:.2f},{y0:.2f},{yaw:.2f}) obj {o['id']} at ({o['x']:.2f},{o['y']:.2f}) r={r:.2f} | seen raw={[(d['kind'], round(d['x'],2), round(d['y'],2), d.get('range_m')) for d in s['seen']]} | mapped={[(k, round(mx,2), round(my,2)) for k, mx, my, _ in mapped]} raw_match={raw} map_match={mp}")
print(f"runs {runs} (with truth frames: {truth_runs}), looks {looks}")
print("bin      in_view  raw_seen  map_seen")
for k in sorted(map_bins):
    n, a = raw_bins[k]; _, m = map_bins[k]
    print(f"{k:.1f}-{k+0.1:.1f}  {n:7d}  {a:5d} {100*a/n:5.1f}%  {m:5d} {100*m/n:5.1f}%")
print("sighting range_m histogram (the sim camera's truth range to the nearest part):")
for k in sorted(seen_hist): print(f"  {k:.1f}-{k+0.1:.1f}: {seen_hist[k]}")

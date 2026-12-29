"""Reconcile BOM quantities, bounds and poses against the exported hardware, not the shell."""
from collections import Counter
from math import sqrt
from hardware_model import cad_parts, name
from recipe import require


def bounds(p):
    x, y, r = p["x"], p["y"], p["od"] / 2
    ry = r * sqrt(3) / 2 if p["shape"] in ("nut", "post") else r
    return [[x - r, y - ry, p["z0"]], [x + r, y + ry, p["z1"]]]


def check_counts(r):
    expected = Counter({x["id"]: x["qty"] for x in r["rows"]})
    require(len(expected) == len(r["rows"]), "Duplicate BOM ID")
    actual = Counter(p["id"] for p in r["pieces"] if p["shape"] != "shaft")
    require(expected == actual, "BOM count differs from the hardware groups")
    keys = lambda shape: Counter(
        (p["id"], p["layer"], p["station"]) for p in r["pieces"] if p["shape"] == shape
    )
    require(keys("head") == keys("shaft"), "Missing screw head or shaft")
    require(len(set(map(name, r["pieces"]))) == len(r["pieces"]), "Duplicate hardware station")
    return dict(actual)


def check_bounds(measured, expected, tolerance):
    require(set(measured) == set(expected), "Hardware body identity mismatch")
    for label, b in expected.items():
        require(
            len(measured[label]) == 2
            and all(len(a) == 3 for a in measured[label])
            and all(abs(x - y) <= tolerance for m, n in zip(measured[label], b) for x, y in zip(m, n)),
            label + ": hardware position or size mismatch",
        )


def cad_check(r, readback):
    counts = check_counts(r)
    bodies = readback["bodies"]
    actual = {}
    for ob in bodies:
        require(
            ob.get("closed") and ob["volume_mm3"] > 0 and ob["name"] not in actual,
            "Open or duplicate hardware body",
        )
        actual[ob["name"]] = [ob["bbox"]["min"], ob["bbox"]["max"]]
    check_bounds(actual, {p["name"]: p["bounds"] for p in cad_parts(r)}, 0.025)
    return dict(
        counts=counts,
        closed_solids=len(actual),
        fingerprint=r["fingerprint"],
        scope="Hardware only: identity, quantity, positive closed solid and bounds; nominal threads, no mating fit test.",
    )


def blender_check(r, objects):
    counts = check_counts(r)
    actual = {}
    for obj in objects:
        require(
            obj.get("bom_fingerprint") == r["fingerprint"] and obj.get("bom_id") == obj.name[:3],
            "Hardware tag differs from BOM",
        )
        actual[obj.name] = [
            [fn((obj.matrix_world @ v.co)[axis] for v in obj.data.vertices) for axis in range(3)]
            for fn in (min, max)
        ]
    check_bounds(actual, {name(p): bounds(p) for p in r["pieces"]}, 0.025)
    return dict(
        counts=counts,
        reference_meshes=len(actual),
        fingerprint=r["fingerprint"],
        scope="Base meshes, not bevels; screw head and shank are two meshes per screw. Does not check actual fit.",
    )

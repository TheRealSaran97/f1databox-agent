"""Renders the 3D shots for a Reel. Run as a separate process (Blender can crash):
    python -m reel3d.scene spec.json
spec: out, accent [r,g,b 0-1], bars [{frac, colour}], seed, res_pct, samples, hero_frames, second_frames"""
import json
import math
import random
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

from reel3d.wing import build_wing, clear, look, mat, setup

spec = json.loads(Path(sys.argv[1]).read_text())
out = Path(spec["out"])
rnd = random.Random(spec.get("seed", 0))
TGT = (0, -0.18, 0.12)
CLOSED, OPEN = math.radians(-38), math.radians(-176)


def key(o, prop, f, val):
    setattr(o, prop, val)
    o.keyframe_insert(prop, frame=f)


def cam_move(co, f0, a, f1, b, tgt=TGT):
    for f, loc in ((f0, a), (f1, b)):
        bpy.context.scene.frame_set(f)
        look(co, loc, tgt)
        co.keyframe_insert("location", frame=f)
        co.keyframe_insert("rotation_euler", frame=f)


def render(folder, frames):
    sc = bpy.context.scene
    (out / folder).mkdir(parents=True, exist_ok=True)
    if spec.get("only_last"):  # quick look while testing
        frames = [list(frames)[-1]]
    for f in frames:
        sc.frame_set(f)
        sc.render.filepath = str(out / folder / f"{f:04d}.jpg")
        bpy.ops.render.render(write_still=True)


def base():
    clear()
    sc, co = setup(samples=spec.get("samples", 10))
    sc.render.use_persistent_data = True
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.adaptive_threshold = 0.05
    sc.cycles.max_bounces, sc.cycles.diffuse_bounces, sc.cycles.glossy_bounces = 3, 1, 2
    sc.cycles.transmission_bounces = 0
    sc.render.resolution_percentage = spec.get("res_pct", 66)
    return sc, co


accent = tuple(spec.get("accent", (0, 0.85, 1))) + (1,)
ANGLES = [((3.3, 3.0, 1.7), (2.0, 1.7, 0.95)), ((-3.2, 2.9, 1.5), (-2.0, 1.75, 0.9)),
          ((3.0, -2.4, 1.2), (2.1, -1.5, 0.7))]

# Shot 1: hero push-in, flap flips (the channel's signature opener)
sc, co = base()
sc.render.use_motion_blur = True
root, pv = build_wing(accent=accent)
a, b = rnd.choice(ANGLES)
n = spec.get("hero_frames", 54)
cam_move(co, 1, a, n, b)
key(pv, "rotation_euler", 18, (CLOSED, 0, 0))
key(pv, "rotation_euler", 33, (OPEN, 0, 0))
render("hero", range(1, n + 1))

# Shot 2: data bars rising (when the post has numbers to compare), else a wing orbit
bars = spec.get("bars") or []
n2 = spec.get("second_frames", 45)
layout = {}
if len(bars) >= 2:
    sc, co = base()
    k = len(bars)
    gap = 0.42
    tops = []
    for i, bar in enumerate(bars):
        x = ((k - 1) / 2 - i) * gap   # first bar on the left as seen by the camera
        h = 0.15 + 1.35 * max(0.05, min(1, bar["frac"]))
        bpy.ops.mesh.primitive_cube_add(size=1, location=(x, 0, -0.35))
        cube = bpy.context.object
        cube.scale = (0.3, 0.3, 0.001)
        bev = cube.modifiers.new("b", "BEVEL")
        bev.width, bev.segments = 0.02, 3
        col = tuple(c / 255 for c in bar["colour"]) + (1,)
        cube.data.materials.append(mat(f"bar{i}", col, 0.5, 0.25))
        bpy.ops.mesh.primitive_plane_add(size=0.3, location=(x, 0, -0.35))
        cap = bpy.context.object
        cap.data.materials.append(mat(f"cap{i}", col, 0, 0.4, 6))
        f_end = 8 + 22 + i * 4
        key(cube, "scale", 1 + i * 4, (0.3, 0.3, 0.001))
        key(cube, "location", 1 + i * 4, (x, 0, -0.35))
        key(cube, "scale", f_end, (0.3, 0.3, h))
        key(cube, "location", f_end, (x, 0, -0.35 + h / 2))
        key(cap, "location", 1 + i * 4, (x, 0, -0.349))
        key(cap, "location", f_end, (x, 0, -0.35 + h + 0.002))
        tops.append((x, 0, -0.35 + h))
    span = k * gap
    cam_move(co, 1, (span * 0.55, 4.4 + span, 1.9), n2, (span * 0.35, 3.8 + span, 1.5), tgt=(0, 0, 1.05))
    render("second", range(1, n2 + 1))
    sc.frame_set(n2)
    pts = [world_to_camera_view(sc, co, Vector(t)) for t in tops]
    layout["bars"] = [[p.x, 1 - p.y] for p in pts]
else:
    sc, co = base()
    root, pv = build_wing(accent=accent)
    pv.rotation_euler = (OPEN, 0, 0)
    a, b = rnd.choice([x for x in ANGLES])
    cam_move(co, 1, (b[0] * 1.1, -b[1] * 1.1, b[2] * 0.6), n2, (b[0] * 0.8, -b[1] * 0.9, b[2] * 0.55))
    key(pv, "rotation_euler", 12, (OPEN, 0, 0))
    key(pv, "rotation_euler", 27, (CLOSED, 0, 0))
    render("second", range(1, n2 + 1))
(out / "layout.json").write_text(json.dumps(layout))
print("SCENE DONE")

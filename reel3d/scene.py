"""Renders the 3D shots for a Reel. Run as a separate process (Blender can crash):
    python -m reel3d.scene spec.json

The hero subject matches the post (spec["hero"]["type"]):
  podium   race / sprint results: P2-P1-P3 blocks rising, glowing in the drivers' team colours
  lights   previews, qualifying, countdowns: the five start lights come on one by one, then lights out
  helmet   a driver or team story: race helmet in the team colour on a turntable (two for head-to-heads)
  trophy   standings, report cards, leaderboards: championship-style trophy on a turntable
  text     a key number or word extruded in 3D (stat spotlights, on-this-day years, countdown days)
  wing     aero / tech stories: the flipping rear wing
spec: out, accent, hero{type, colours, text}, bars[{frac, colour}], seed, res_pct, samples, hero_frames,
      second_frames, font"""
import json
import math
import random
import sys
from pathlib import Path

import bpy  # must come before bmesh
import bmesh  # noqa: E402
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

from reel3d.wing import build_wing, clear, look, mat, setup

spec = json.loads(Path(sys.argv[1]).read_text())
out = Path(spec["out"])
rnd = random.Random(spec.get("seed", 0))
hero = spec.get("hero") or {"type": "wing"}
HT = hero.get("type", "wing")
FONT = spec.get("font")


def rgba(c, default=(0, 0.85, 1)):
    c = c or default
    c = [v / 255 for v in c] if max(c) > 1 else list(c)
    return tuple(c[:3]) + (1,)


ACCENT = rgba(spec.get("accent"))
COLS = [rgba(c) for c in (hero.get("colours") or [])] or [ACCENT]


def key(o, prop, f, val):
    setattr(o, prop, val)
    o.keyframe_insert(prop, frame=f)


def cam_move(co, f0, a, f1, b, tgt):
    for f, loc in ((f0, a), (f1, b)):
        bpy.context.scene.frame_set(f)
        look(co, loc, tgt)
        co.keyframe_insert("location", frame=f)
        co.keyframe_insert("rotation_euler", frame=f)


def render(folder, frames):
    sc = bpy.context.scene
    (out / folder).mkdir(parents=True, exist_ok=True)
    frames = list(frames)
    if spec.get("only_last"):
        frames = [frames[len(frames) * 2 // 3], frames[-1]]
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


def bevel(o, w=0.012, seg=3):
    m = o.modifiers.new("bevel", "BEVEL")
    m.width, m.segments = w, seg
    return o


def cube(loc, size, material, name="box"):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.name, o.scale = name, size
    o.data.materials.append(material)
    return o


def text3d(body, loc, size, material, extrude=0.05, rot=(math.radians(90), 0, 0)):
    cu = bpy.data.curves.new("txt", "FONT")
    cu.body = body
    if FONT and Path(FONT).exists():
        cu.font = bpy.data.fonts.load(FONT)
    cu.size, cu.extrude, cu.bevel_depth, cu.bevel_resolution = size, extrude, 0.004, 2
    cu.align_x, cu.align_y = "CENTER", "CENTER"
    o = bpy.data.objects.new("txt", cu)
    bpy.context.collection.objects.link(o)
    o.location, o.rotation_euler = loc, rot
    cu.materials.append(material)
    return o


def lathe(profile, material, steps=64, name="lathe"):
    """Solid of revolution around Z from [(radius, z), ...]."""
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    rings = []
    for s in range(steps):
        a = 2 * math.pi * s / steps
        rings.append([bm.verts.new((r * math.cos(a), r * math.sin(a), z)) for r, z in profile])
    for s in range(steps):
        r0, r1 = rings[s], rings[(s + 1) % steps]
        for i in range(len(profile) - 1):
            bm.faces.new((r0[i], r1[i], r1[i + 1], r0[i + 1]))
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    o.data.materials.append(material)
    return o


def glow(col, strength=6):
    return mat("glow", col, 0, 0.5, strength)


CARBON = None


def carbon():
    return mat("carbon", (0.03, 0.035, 0.04, 1), 0.3, 0.3)


# ----------------------------------------------------------------------------- hero subjects
def build_podium():
    """P2 - P1 - P3 blocks; returns (target, animate(first_frame))."""
    c = COLS + [ACCENT] * 3
    specs = [(-0.55, 0.42, "2", c[1]), (0, 0.62, "1", c[0]), (0.55, 0.3, "3", c[2])]
    parts = []
    for x, h, label, col in specs:
        b = bevel(cube((x, 0, -0.35 + h / 2), (0.5, 0.5, h), carbon(), "step"))
        cap = cube((x, 0, -0.35 + h + 0.006), (0.5, 0.5, 0.012), glow(col, 5), "cap")
        t = text3d(label, (x, -0.255, -0.35 + h * 0.55), min(0.32, h * 0.7), mat("num", col, 0.2, 0.3, 2.5))
        parts.append((b, cap, t, x, h))

    def animate(f0=1):
        for i, (b, cap, t, x, h) in enumerate(parts):
            start = f0 + (2, 0, 4)[i] * 3
            for o, z_end in ((b, -0.35 + h / 2), (cap, -0.35 + h + 0.006), (t, -0.35 + h * 0.55)):
                key(o, "location", start, (x, 0 if o is not t else -0.255, z_end - h - 0.02))
                key(o, "location", start + 22, (x, 0 if o is not t else -0.255, z_end))
    return (0, 0, 0.0), animate


def build_lights():
    bar = bevel(cube((0, 0, 0.55), (1.9, 0.14, 0.12), carbon(), "gantry"))
    pole = bevel(cube((0, 0.05, 0.05), (0.08, 0.08, 1.0), carbon(), "pole"))
    lamps = []
    for i in range(5):
        x = (i - 2) * 0.36
        bevel(cube((x, 0, 0.3), (0.26, 0.16, 0.42), carbon(), "pod"))
        row = []
        for z in (0.41, 0.19):
            bpy.ops.mesh.primitive_cylinder_add(radius=0.075, depth=0.03, location=(x, -0.085, z),
                                                rotation=(math.radians(90), 0, 0))
            lens = bpy.context.object
            m = mat("lamp", (0.25, 0.01, 0.01, 1), 0, 0.3, 0)
            m.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = (1, 0.0, 0.0, 1)
            lens.data.materials.append(m)
            row.append(m)
        lamps.append(row)
    del bar, pole

    def animate(f0=1):
        for i, row in enumerate(lamps):
            for m in row:
                s = m.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
                s.default_value = 0
                s.keyframe_insert("default_value", frame=f0)
                s.keyframe_insert("default_value", frame=f0 + 4 + i * 6)
                s.default_value = 3.5
                s.keyframe_insert("default_value", frame=f0 + 5 + i * 6)
                s.keyframe_insert("default_value", frame=f0 + 40)
                s.default_value = 0
                s.keyframe_insert("default_value", frame=f0 + 41)
        for a in bpy.data.actions:  # instant on/off
            try:
                for fc in a.fcurves:
                    for k in fc.keyframe_points:
                        k.interpolation = "CONSTANT"
            except Exception:  # noqa: BLE001
                pass
    return (0, 0, 0.3), animate


def helmet(loc, col, yaw=0.0):
    root = bpy.data.objects.new("helmet", None)
    bpy.context.collection.objects.link(root)
    root.location, root.rotation_euler = loc, (0, 0, yaw)
    sc = (1.0, 1.28, 0.95)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.22, segments=64, ring_count=32, location=(0, 0.02, 0))
    shell = bpy.context.object
    shell.scale = sc
    shell.data.materials.append(mat("shell", col, 0.4, 0.2))
    bpy.ops.object.shade_smooth()
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0.12, -0.2))  # neck opening
    neck = bpy.context.object
    neck.scale = (0.5, 0.42, 0.16)
    m = shell.modifiers.new("neck", "BOOLEAN")
    m.operation, m.object = "DIFFERENCE", neck
    # visor: dark mirrored band across the front, slightly proud of the shell
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.224, segments=64, ring_count=32, location=(0, 0.02, 0))
    vis = bpy.context.object
    vis.scale = sc
    vis.data.materials.append(mat("visor", (0.02, 0.03, 0.04, 1), 1.0, 0.04))
    bpy.ops.object.shade_smooth()
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, -0.22, 0.06))
    cut = bpy.context.object
    cut.scale = (0.5, 0.26, 0.075)
    m = vis.modifiers.new("cut", "BOOLEAN")
    m.operation, m.object = "INTERSECT", cut
    # chin bar (darker) and glowing stripe over the crown
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.222, segments=64, ring_count=32, location=(0, 0.02, 0))
    chin = bpy.context.object
    chin.scale = sc
    chin.data.materials.append(mat("chin", tuple(v * 0.35 for v in col[:3]) + (1,), 0.4, 0.25))
    bpy.ops.object.shade_smooth()
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, -0.2, -0.11))
    cut2 = bpy.context.object
    cut2.scale = (0.5, 0.3, 0.07)
    m = chin.modifiers.new("cut", "BOOLEAN")
    m.operation, m.object = "INTERSECT", cut2
    bpy.ops.mesh.primitive_cylinder_add(radius=0.2, depth=0.16, location=(0, 0.02, -0.29))  # display plinth
    stripe = bpy.context.object
    stripe.data.materials.append(carbon())
    bpy.ops.mesh.primitive_torus_add(major_radius=0.2, minor_radius=0.006, location=(0, 0.02, -0.21))
    ring = bpy.context.object
    ring.data.materials.append(glow(ACCENT, 5))
    ring.parent = root
    # rear spoiler on top
    sp = bevel(cube((0, 0.2, 0.19), (0.2, 0.06, 0.025), mat("spoiler", col, 0.4, 0.2), "spoiler"), 0.006)
    for o in (shell, neck, vis, cut, chin, cut2, stripe, sp):
        o.parent = root
    for o in (neck, cut, cut2):
        o.hide_render = o.hide_viewport = True
    return root


def build_helmet():
    if len(COLS) >= 2:
        a = helmet((-0.3, 0, -0.05), COLS[0], math.radians(-35))
        b = helmet((0.3, 0, -0.05), COLS[1], math.radians(35))
        pair = [(a, -35), (b, 35)]
    else:
        pair = [(helmet((0, 0, -0.05), COLS[0], 0), 0)]

    def animate(f0=1):
        for o, yaw in pair:
            key(o, "rotation_euler", f0, (0, 0, math.radians(yaw - 40 * (1 if yaw >= 0 else -1) - (30 if yaw == 0 else 0))))
            key(o, "rotation_euler", f0 + 50, (0, 0, math.radians(yaw + (25 if yaw == 0 else 0))))
    return (0, 0, 0.0), animate


def build_trophy():
    bpy.data.objects["rim"].data.color = (1, 0.85, 0.6)
    gold = mat("gold", (1.0, 0.68, 0.22, 1), 1.0, 0.24) if not hero.get("silver") else mat("silver", (0.85, 0.87, 0.9, 1), 1, 0.15)
    prof = [(0.0, -0.35), (0.22, -0.35), (0.22, -0.27), (0.15, -0.25), (0.15, -0.17), (0.05, -0.13), (0.035, 0.05),
            (0.05, 0.1), (0.2, 0.2), (0.26, 0.42), (0.27, 0.55), (0.25, 0.56), (0.0, 0.56)]
    cup = lathe(prof, gold, name="trophy")
    for sx in (-1, 1):  # handles
        bpy.ops.mesh.primitive_torus_add(major_radius=0.1, minor_radius=0.018, location=(sx * 0.29, 0, 0.36),
                                         rotation=(math.radians(90), 0, 0))
        bpy.context.object.data.materials.append(gold)
        bpy.context.object.parent = cup
    bpy.ops.mesh.primitive_torus_add(major_radius=0.222, minor_radius=0.008, location=(0, 0, -0.31))
    bpy.context.object.data.materials.append(glow(COLS[0], 5))
    bpy.context.object.parent = cup

    def animate(f0=1):
        key(cup, "rotation_euler", f0, (0, 0, math.radians(-50)))
        key(cup, "rotation_euler", f0 + 55, (0, 0, math.radians(20)))
    return (0, 0, 0.1), animate


def build_text():
    t = text3d(str(hero.get("text") or "F1")[:8], (0, 0, 0.12), hero.get("size", 0.95 if len(str(hero.get("text", ""))) <= 4 else 0.45),
               mat("txt", COLS[0], 0.6, 0.25, 1.2), extrude=0.09)
    bpy.ops.object.select_all(action="DESELECT")

    def animate(f0=1):
        key(t, "rotation_euler", f0, (math.radians(90), 0, math.radians(-28)))
        key(t, "rotation_euler", f0 + 45, (math.radians(90), 0, math.radians(8)))
        key(t, "location", f0, (0, 0, -0.2))
        key(t, "location", f0 + 18, (0, 0, 0.12))
    return (0, 0, 0.12), animate


def build_wing_hero():
    root, pv = build_wing(accent=ACCENT)
    closed, opened = math.radians(-38), math.radians(-176)

    def animate(f0=1):
        key(pv, "rotation_euler", f0 + 17, (closed, 0, 0))
        key(pv, "rotation_euler", f0 + 32, (opened, 0, 0))
    return (0, -0.18, 0.12), animate


def build_tyre():
    """Slick tyre standing up, compound stripe on the sidewall, spinning slowly."""
    root = bpy.data.objects.new("tyre", None)
    bpy.context.collection.objects.link(root)
    root.location = (0, 0, 0.02)
    bpy.data.objects["rim"].data.color = (1, 1, 1)
    bpy.data.objects["rim"].data.energy = 220
    rubber = mat("rubber", (0.012, 0.012, 0.013, 1), 0.0, 0.7)
    prof = [(0.24, -0.17), (0.31, -0.19), (0.355, -0.17), (0.37, -0.12), (0.372, 0.0), (0.37, 0.12),
            (0.355, 0.17), (0.31, 0.19), (0.24, 0.17)]
    t = lathe(prof, rubber, steps=96, name="rubber")
    rim = lathe([(0.0, 0.06), (0.1, 0.07), (0.2, 0.12), (0.242, 0.15), (0.242, -0.15), (0.2, -0.12), (0.1, -0.07), (0.0, -0.06)],
                mat("rim", (0.55, 0.57, 0.6, 1), 1.0, 0.22), steps=64, name="rim")
    for k in range(10):  # spokes
        a = 2 * math.pi * k / 10
        sp = cube((0.15 * math.cos(a), 0.15 * math.sin(a), 0.1), (0.17, 0.025, 0.02), mat("spoke", (0.2, 0.21, 0.23, 1), 1.0, 0.3), "spoke")
        sp.rotation_euler = (0, 0, a)
        sp.parent = root
    col = COLS[0]
    stripes = []
    for z in (0.19, -0.19):  # compound colour band on both sidewalls
        bpy.ops.mesh.primitive_torus_add(major_radius=0.3, minor_radius=0.014, location=(0, 0, z))
        stripes.append(bpy.context.object)
        stripes[-1].data.materials.append(mat("stripe", col, 0, 0.4, 1.2))
    stripe = stripes[0]
    stripes[1].parent = root
    bpy.ops.mesh.primitive_cylinder_add(radius=0.05, depth=0.3, location=(0, 0, 0))
    hub = bpy.context.object
    hub.data.materials.append(glow(ACCENT, 3))
    for o in (t, rim, stripe, hub):
        o.parent = root
    root.rotation_euler = (math.radians(90), 0, 0)  # stand it up, sidewall towards the camera (-y)

    def animate(f0=1):
        key(root, "rotation_euler", f0, (math.radians(90), math.radians(-90), math.radians(-25)))
        key(root, "rotation_euler", f0 + 55, (math.radians(90), math.radians(40), math.radians(10)))
    return (0, 0, 0.02), animate


def build_headset():
    """Race engineer's radio headset; ear cups in two colours (e.g. old team -> new team)."""
    root = bpy.data.objects.new("headset", None)
    bpy.context.collection.objects.link(root)
    root.location = (0, 0, 0.05)
    dark = mat("hs", (0.03, 0.032, 0.036, 1), 0.5, 0.3)
    bpy.ops.mesh.primitive_torus_add(major_radius=0.24, minor_radius=0.022, major_segments=64, location=(0, 0, 0),
                                     rotation=(math.radians(90), 0, 0))
    band = bpy.context.object
    bm = bmesh.new()
    bm.from_mesh(band.data)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.y < -0.02], context="VERTS")  # keep the top arc
    bm.to_mesh(band.data)
    bm.free()
    band.data.materials.append(dark)
    c1 = COLS[0]
    c2 = COLS[1] if len(COLS) > 1 else COLS[0]
    parts = [band]
    for sx, col in ((-1, c1), (1, c2)):
        bpy.ops.mesh.primitive_cylinder_add(radius=0.1, depth=0.07, location=(sx * 0.25, 0, -0.03),
                                            rotation=(0, math.radians(90), 0))
        cup = bpy.context.object
        cup.data.materials.append(dark)
        bevel(cup, 0.01)
        bpy.ops.mesh.primitive_torus_add(major_radius=0.085, minor_radius=0.012, location=(sx * 0.29, 0, -0.03),
                                         rotation=(0, math.radians(90), 0))
        ring = bpy.context.object
        ring.data.materials.append(mat("cupglow", col, 0.2, 0.3, 4))
        bpy.ops.mesh.primitive_cylinder_add(radius=0.07, depth=0.012, location=(sx * 0.292, 0, -0.03),
                                            rotation=(0, math.radians(90), 0))
        cap = bpy.context.object
        cap.data.materials.append(mat("cap", col, 0.6, 0.25))
        parts += [cup, ring, cap]
    bpy.ops.mesh.primitive_cylinder_add(radius=0.008, depth=0.26, location=(-0.22, -0.12, -0.08),
                                        rotation=(math.radians(90), 0, math.radians(-25)))
    boom = bpy.context.object
    boom.data.materials.append(dark)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.022, location=(-0.17, -0.24, -0.08))
    mic = bpy.context.object
    mic.data.materials.append(glow(ACCENT, 3))
    for o in parts + [boom, mic]:
        o.parent = root

    def animate(f0=1):
        key(root, "rotation_euler", f0, (0, 0, math.radians(-40)))
        key(root, "rotation_euler", f0 + 55, (0, 0, math.radians(25)))
    return (0, 0, 0.05), animate


def build_engine():
    """Cutaway cylinder with a firing piston. heat: cold (blue, stays under the 16:1 line),
    hot (orange, rises past it) or warm (goes from cold to hot during the shot)."""
    heat = hero.get("heat", "warm")
    steel = mat("bore", (0.18, 0.19, 0.21, 1), 0.9, 0.3)
    bore = lathe([(0.2, -0.32), (0.25, -0.32), (0.25, 0.36), (0.2, 0.36), (0.2, -0.32)], steel, steps=64, name="bore")
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, -0.5, 0))
    cut = bpy.context.object
    cut.scale = (1.2, 1.0, 1.6)
    m = bore.modifiers.new("cutaway", "BOOLEAN")
    m.operation, m.object = "DIFFERENCE", cut
    cut.hide_render = cut.hide_viewport = True
    head = bevel(cube((0, 0.06, 0.4), (0.62, 0.42, 0.08), mat("head", (0.05, 0.055, 0.06, 1), 0.7, 0.3), "head"), 0.01)
    del head
    # the 16:1 limit: a glowing line around the bore
    bpy.ops.mesh.primitive_torus_add(major_radius=0.205, minor_radius=0.006, location=(0, 0, 0.2))
    bpy.context.object.data.materials.append(mat("limit", (1, 1, 1, 1), 0, 0.4, 6))
    root = bpy.data.objects.new("piston", None)
    bpy.context.collection.objects.link(root)
    pm = mat("piston", (0.55, 0.57, 0.6, 1), 0.9, 0.25)
    bsdf = pm.node_tree.nodes["Principled BSDF"]
    bpy.ops.mesh.primitive_cylinder_add(radius=0.192, depth=0.14, location=(0, 0, 0))
    crown = bpy.context.object
    crown.data.materials.append(pm)
    bevel(crown, 0.01)
    for z in (0.035, 0.0, -0.035):
        bpy.ops.mesh.primitive_torus_add(major_radius=0.193, minor_radius=0.005, location=(0, 0, z))
        bpy.context.object.data.materials.append(mat("ring", (0.1, 0.1, 0.1, 1), 1, 0.3))
        bpy.context.object.parent = root
    rod = cube((0, 0, -0.22), (0.06, 0.05, 0.32), mat("rod", (0.3, 0.31, 0.33, 1), 1, 0.3), "rod")
    crown.parent = rod.parent = root
    cold, hot = (0.1, 0.45, 1.0, 1), (1.0, 0.35, 0.03, 1)

    def animate(f0=1, n=54):
        bot = -0.05
        for i in range(0, n + 6, 6):
            p = min(1, i / max(n - 10, 1)) if heat == "warm" else (1 if heat == "hot" else 0)
            top = 0.17 + 0.11 * p  # crown top: just under the line cold, clearly past it hot
            key(root, "location", f0 + i, (0, 0, top - 0.07 if (i // 6) % 2 == 0 else bot))
        for f, p in ((f0, 0 if heat != "hot" else 1), (f0 + n - 10, 0 if heat == "cold" else 1)):
            bsdf.inputs["Emission Color"].default_value = hot if p else cold
            bsdf.inputs["Emission Color"].keyframe_insert("default_value", frame=f)
            bsdf.inputs["Emission Strength"].default_value = 1.6
            bsdf.inputs["Emission Strength"].keyframe_insert("default_value", frame=f)
    return (0, 0, 0.1), animate


BUILD = {"podium": build_podium, "lights": build_lights, "helmet": build_helmet, "trophy": build_trophy,
         "text": build_text, "wing": build_wing_hero, "tyre": build_tyre, "headset": build_headset, "engine": build_engine}
# Cameras look from the -y side (fronts of steps, lamps, visors and text face -y); the wing faces +y.
CAMS = {
    "podium": [((1.7, -5.2, 2.0), (1.0, -4.2, 1.5), (0, 0, 0.55)), ((-1.8, -5.0, 1.6), (-1.0, -4.1, 1.3), (0, 0, 0.5))],
    "lights": [((1.1, -5.8, 1.1), (0.5, -4.8, 0.9), (0, 0, 0.85)), ((-1.2, -5.6, 0.6), (-0.6, -4.7, 0.7), (0, 0, 0.8))],
    "helmet": [((0.8, -2.7, 0.6), (0.4, -2.1, 0.42), (0, 0, 0.2)), ((-0.9, -2.6, 0.35), (-0.45, -2.1, 0.3), (0, 0, 0.18))],
    "helmet2": [((0.9, -3.6, 0.8), (0.45, -3.0, 0.6), (0, 0, 0.3)), ((-1.0, -3.5, 0.5), (-0.5, -2.9, 0.45), (0, 0, 0.28))],
    "trophy": [((0.6, -3.3, 1.0), (0.3, -2.7, 0.75), (0, 0, 0.45)), ((-0.7, -3.2, 0.4), (-0.35, -2.6, 0.5), (0, 0, 0.42))],
    "text": [((1.3, -4.3, 1.3), (0.6, -3.6, 0.95), (0, 0, 0.6)), ((-1.3, -4.2, 0.6), (-0.6, -3.5, 0.75), (0, 0, 0.58))],
    "engine": [((0.7, -2.7, 0.85), (0.4, -2.15, 0.6), (0, 0, 0.08)), ((-0.75, -2.6, 0.6), (-0.42, -2.1, 0.45), (0, 0, 0.06))],
    "headset": [((0.5, -2.4, 0.55), (0.25, -1.9, 0.35), (0, 0, 0.12)), ((-0.6, -2.3, 0.3), (-0.3, -1.8, 0.25), (0, 0, 0.1))],
    "tyre": [((0.9, -2.9, 0.7), (0.45, -2.3, 0.45), (0, 0, 0.12)), ((-1.0, -2.8, 0.3), (-0.5, -2.2, 0.3), (0, 0, 0.1))],
    "wing": [((3.3, 3.0, 1.7), (2.0, 1.7, 0.95), (0, -0.18, 0.12)), ((-3.2, 2.9, 1.5), (-2.0, 1.75, 0.9), (0, -0.18, 0.12))],
}
if HT not in BUILD:
    HT = "wing"


def set_subject(h):
    """Point the builders at another subject (multi-shot Reels: one 3D scene per story)."""
    global hero, HT, COLS
    hero = h
    HT = h.get("type", "wing") if h.get("type") in BUILD else "wing"
    COLS = [rgba(c) for c in (h.get("colours") or [])] or [ACCENT]


def ease_all():
    for a in bpy.data.actions:
        try:
            for fc in a.fcurves:
                for k in fc.keyframe_points:
                    if k.interpolation != "CONSTANT":
                        k.interpolation, k.easing = "BEZIER", "AUTO"
        except Exception:  # noqa: BLE001
            pass


def hero_shot(folder, frames, cam_i):
    sc, co = base()
    sc.render.use_motion_blur = HT in ("wing", "podium")
    _, animate = BUILD[HT]()
    cams = CAMS["helmet2" if HT == "helmet" and len(COLS) >= 2 else HT]
    a, b, tgt = cams[cam_i % len(cams)]
    cam_move(co, 1, a, frames, b, tgt)
    if HT == "engine":
        animate(1, frames)
    else:
        animate(1)
    if HT != "lights":
        ease_all()
    render(folder, range(1, frames + 1))


# Shot 1: the subject
first_cam = rnd.randrange(2)
hero_shot("hero", spec.get("hero_frames", 54), first_cam)
# Extra named shots (one per story), when the script asks for them
for i, extra in enumerate(spec.get("shots") or []):
    set_subject(extra)
    hero_shot(extra["name"], extra.get("frames", 48), first_cam + 1 + i)
set_subject(spec.get("hero") or {"type": "wing"})

# Shot 2: data bars (when the post has numbers to compare), else the subject from another angle
bars = spec.get("bars") or []
n2 = spec.get("second_frames", 45)
layout = {}
if len(bars) >= 2:
    sc, co = base()
    k = len(bars)
    gap = 0.42
    tops = []
    for i, bar in enumerate(bars):
        x = ((k - 1) / 2 - i) * gap  # first bar on the left as seen by the camera
        h = 0.15 + 1.35 * max(0.05, min(1, bar["frac"]))
        bpy.ops.mesh.primitive_cube_add(size=1, location=(x, 0, -0.35))
        cb = bpy.context.object
        cb.scale = (0.3, 0.3, 0.001)
        bevel(cb, 0.02)
        col = rgba(bar["colour"])
        cb.data.materials.append(mat(f"bar{i}", col, 0.5, 0.25))
        bpy.ops.mesh.primitive_plane_add(size=0.3, location=(x, 0, -0.35))
        cap = bpy.context.object
        cap.data.materials.append(mat(f"cap{i}", col, 0, 0.4, 6))
        f_end = 8 + 22 + i * 4
        key(cb, "scale", 1 + i * 4, (0.3, 0.3, 0.001))
        key(cb, "location", 1 + i * 4, (x, 0, -0.35))
        key(cb, "scale", f_end, (0.3, 0.3, h))
        key(cb, "location", f_end, (x, 0, -0.35 + h / 2))
        key(cap, "location", 1 + i * 4, (x, 0, -0.349))
        key(cap, "location", f_end, (x, 0, -0.35 + h + 0.002))
        tops.append((x, 0, -0.35 + h))
    span = k * gap
    cam_move(co, 1, (span * 0.55, 4.4 + span, 1.9), n2, (span * 0.35, 3.8 + span, 1.5), tgt=(0, 0, 1.05))
    ease_all()
    render("second", range(1, n2 + 1))
    sc.frame_set(n2)
    pts = [world_to_camera_view(sc, co, Vector(t)) for t in tops]
    layout["bars"] = [[p.x, 1 - p.y] for p in pts]
else:
    hero_shot("second", n2, first_cam + 1)
layout["hero"] = HT
(out / "layout.json").write_text(json.dumps(layout))
print("SCENE DONE")

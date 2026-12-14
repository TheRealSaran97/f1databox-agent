"""Stylised F1 rear wing + studio for Blender (bpy). Used by reel3d.scene."""
import bpy, bmesh, math, sys
from mathutils import Vector
CYAN=(0.0,0.85,1.0,1)
def clear():
    bpy.ops.wm.read_factory_settings(use_empty=True)
def airfoil(chord, thick, camber, n=40):
    up=[];lo=[]
    for i in range(n+1):
        x=(1-math.cos(math.pi*i/n))/2
        t=5*thick*(0.2969*math.sqrt(x)-0.126*x-0.3516*x*x+0.2843*x**3-0.1036*x**4)
        c=camber*4*x*(1-x)
        up.append((x*chord,c+t*chord)); lo.append((x*chord,c-t*chord))
    return up+lo[::-1][1:-1]
def mat(name,col,metal=0.6,rough=0.3,emit=0):
    m=bpy.data.materials.new(name); m.use_nodes=True
    b=m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value=col
    b.inputs["Metallic"].default_value=metal; b.inputs["Roughness"].default_value=rough
    if emit:
        b.inputs["Emission Color"].default_value=col; b.inputs["Emission Strength"].default_value=emit
    return m
def element(name,chord,thick,camber,span,m,stripe=None):
    prof=airfoil(chord,thick,camber)
    me=bpy.data.meshes.new(name); bm=bmesh.new()
    L=[bm.verts.new((-span/2,-x,y)) for x,y in prof]
    R=[bm.verts.new((span/2,-x,y)) for x,y in prof]
    n=len(prof)
    for i in range(n):
        j=(i+1)%n; bm.faces.new((L[i],L[j],R[j],R[i]))
    bm.faces.new(L[::-1]); bm.faces.new(R)
    bm.to_mesh(me); bm.free()
    for p in me.polygons: p.use_smooth=True
    o=bpy.data.objects.new(name,me); bpy.context.collection.objects.link(o)
    o.data.materials.append(m)
    if stripe:  # glowing trailing-edge strip
        s=bpy.data.meshes.new(name+"_s"); bm=bmesh.new()
        x=prof[n//2][0]  # trailing edge
        v=[bm.verts.new(p) for p in [(-span/2+.02,-chord+0.005,0.004),(span/2-.02,-chord+0.005,0.004),(span/2-.02,-chord+0.005,0.018),(-span/2+.02,-chord+0.005,0.018)]]
        bm.faces.new(v); bm.to_mesh(s); bm.free()
        so=bpy.data.objects.new(name+"_s",s); bpy.context.collection.objects.link(so); so.parent=o
        s.materials.append(stripe)
    return o
def build_wing(origin=(0,0,0),tag="W",body=None,accent=CYAN):
    body=body or mat("carbon"+tag,(0.035,0.04,0.045,1),0.3,0.32)
    silver=mat("silver"+tag,(0.8,0.83,0.86,1),0.85,0.18)
    glow=mat("glow"+tag,accent,0,0.5,8)
    root=bpy.data.objects.new("wing"+tag,None); bpy.context.collection.objects.link(root)
    root.location=origin
    mp=element("main"+tag,0.32,0.09,0.05,1.0,body,glow); mp.parent=root
    mp.rotation_euler=(math.radians(-8),0,0)
    pivot=bpy.data.objects.new("pivot"+tag,None); bpy.context.collection.objects.link(pivot)
    pivot.parent=root; pivot.location=(0,-0.20,0.17)
    fl=element("flap"+tag,0.2,0.08,0.03,0.98,silver,glow); fl.parent=pivot
    fl.location=(0,0.10,0)
    pivot.rotation_euler=(math.radians(-38),0,0)
    # endplates
    for sx in (-1,1):
        ep=bpy.data.meshes.new("ep"); bm=bmesh.new()
        pts=[(0.05,-0.06),(-0.40,-0.06),(-0.44,0.30),(0.02,0.34)]
        vs=[bm.verts.new((sx*0.51+dx,y,z)) for y,z in pts for dx in (-0.008,0.008)]
        bm.faces.new([vs[i] for i in (0,2,4,6)]); bm.faces.new([vs[i] for i in (7,5,3,1)])
        for i in range(4):
            a,b=i*2,((i+1)%4)*2; bm.faces.new((vs[a],vs[b],vs[b+1],vs[a+1]))
        bm.to_mesh(ep); bm.free()
        e=bpy.data.objects.new("ep"+tag,ep); bpy.context.collection.objects.link(e); e.parent=root
        ep.materials.append(body)
        # cyan edge on endplate top
        st=bpy.data.meshes.new("es"); bm=bmesh.new()
        v=[bm.verts.new((sx*0.519,y,z)) for y,z in [(0.02,0.335),(-0.44,0.295),(-0.44,0.275),(0.02,0.315)]]
        bm.faces.new(v); bm.to_mesh(st); bm.free()
        so=bpy.data.objects.new("es"+tag,st); bpy.context.collection.objects.link(so); so.parent=root; st.materials.append(glow)
    # pylon
    py=element("pylon"+tag,0.12,0.12,0,0.05,body); py.parent=root; py.rotation_euler=(0,math.radians(90),0)
    py.location=(0,-0.1,-0.05); py.scale=(1,1,1)
    return root,pivot
def setup(res=(1080,1920),samples=12,fps=30):
    sc=bpy.context.scene
    sc.render.engine='CYCLES'; sc.cycles.device='CPU'; sc.cycles.samples=samples
    sc.cycles.use_denoising=True; sc.cycles.max_bounces=4
    sc.render.resolution_x,sc.render.resolution_y=res; sc.render.fps=fps
    sc.render.image_settings.file_format='JPEG'; sc.render.image_settings.quality=94
    sc.view_settings.view_transform='AgX'; sc.view_settings.look='AgX - Punchy'
    w=bpy.data.worlds.new("w"); sc.world=w; w.use_nodes=True
    w.node_tree.nodes["Background"].inputs[0].default_value=(0.004,0.008,0.014,1)
    w.node_tree.nodes["Background"].inputs[1].default_value=1
    # floor with soft reflection
    bpy.ops.mesh.primitive_plane_add(size=30,location=(0,0,-0.35))
    fm=mat("floor",(0.002,0.003,0.005,1),0.0,0.6)
    try: fm.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value=0.12
    except Exception: pass
    bpy.context.object.data.materials.append(fm)
    def light(name,loc,energy,col,size):
        l=bpy.data.lights.new(name,'AREA'); l.energy=energy; l.color=col; l.size=size
        o=bpy.data.objects.new(name,l); bpy.context.collection.objects.link(o); o.location=loc
        o.rotation_euler=(Vector((0,0,0))-Vector(loc)).to_track_quat('-Z','Y').to_euler()
    light("key",(2.0,2.2,2.6),650,(1,1,1),1.5)
    light("rim",(-0.8,-2.6,2.2),380,(0.0,0.8,1.0),1.5)
    light("fill",(-2.5,2,1.2),160,(0.6,0.7,1),2)
    light("side",(3,-0.2,0.6),0,(1,1,1),1.5)
    cam=bpy.data.cameras.new("cam"); cam.lens=50
    co=bpy.data.objects.new("cam",cam); bpy.context.collection.objects.link(co); sc.camera=co
    return sc,co
def look(co,loc,target=(0,-0.15,0.1)):
    co.location=loc
    co.rotation_euler=(Vector(target)-Vector(loc)).to_track_quat('-Z','Y').to_euler()

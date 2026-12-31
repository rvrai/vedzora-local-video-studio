"""Original local Blender animation rig: two full-body characters plant a seed.
Use Blender -b --factory-startup --python garden_planting.py -- <output-prefix>.
No model, network, external assets or music are used. Fixed camera, timed action.
"""
import bpy, math, sys, random
from mathutils import Vector
from pathlib import Path
from math import sin,cos,pi
args=sys.argv[sys.argv.index('--')+1:];out=Path(args[0]).resolve();out.parent.mkdir(parents=True,exist_ok=True);mode=args[1] if len(args)>1 else 'full';engine=args[2] if len(args)>2 else 'cycles';assert mode in {'full','still'} and engine in {'cycles','workbench','eevee'}
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
s=bpy.context.scene

def material(name,color):
    m=bpy.data.materials.new(name);m.diffuse_color=(*color,1);m.use_nodes=True
    m.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(*color,1)
    m.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value=.7;return m
skin=material('warm skin',(.77,.43,.27));hair=material('dark brown hair',(.055,.028,.018));white=material('cream',(.95,.94,.84));black=material('eyes',(.025,.017,.012));blue=material('indigo trousers',(.065,.18,.39));sun=material('marigold shirt',(.96,.61,.06));teal=material('teal shirt',(.02,.44,.42));rose=material('smile',(.47,.10,.07));grass=material('grass',(.20,.48,.10));soil=material('soil',(.17,.075,.034));leaf=material('plant green',(.09,.38,.11));lightleaf=material('sunlit leaves',(.31,.56,.13));wood=material('wood tan',(.54,.28,.13));seedmat=material('seed',(.87,.65,.22));red=material('tomato red',(.80,.07,.025))
def ell(n,p,d,m):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24,ring_count=12,location=p);o=bpy.context.object;o.name=n;o.scale=d;o.data.materials.append(m)
    for f in o.data.polygons:f.use_smooth=True
    return o

def box(n,p,d,m,bevel=.025):
    bpy.ops.mesh.primitive_cube_add(size=1,location=p);o=bpy.context.object;o.name=n;o.dimensions=d;bpy.ops.object.transform_apply(location=False,rotation=False,scale=True);o.data.materials.append(m)
    if bevel:mod=o.modifiers.new('round edge','BEVEL');mod.width=bevel;mod.segments=3;o.modifiers.new('weighted normals','WEIGHTED_NORMAL')
    return o

def link_update(o,a,b,r):
    a,b=Vector(a),Vector(b);o.location=(a+b)/2;o.scale=(r,r,(b-a).length/2+r*.35);o.rotation_euler=(b-a).to_track_quat('Z','Y').to_euler()

def limb(n,a,b,r,m):
    o=ell(n,(0,0,0),(r,r,r),m);link_update(o,a,b,r);return o

def key(o,f,paths=('location','scale','rotation_euler')):
    for p in paths:o.keyframe_insert(data_path=p,frame=f)

def smooth(x):x=max(0,min(1,x));return x*x*(3-2*x)
class Character:
    def __init__(self,name,x,y,scale,shirt):
        self.name=name;self.x=x;self.y=y;self.sc=scale;self.shirt=shirt
        self.body=ell(name+' torso',(x,y,1),(1,1,1),shirt)
        self.hip=ell(name+' pelvis',(x,y,.7),(1,1,1),blue)
        self.neck=ell(name+' neck',(x,y,1.6),(1,1,1),skin)
        self.head=bpy.data.objects.new(name+' head pivot',None);bpy.context.collection.objects.link(self.head)
        def part(n,p,d,m):
            o=ell(name+' '+n,p,d,m);o.parent=self.head;return o
        part('face',(0,0,.04),(.33,.29,.37),skin);part('hair',(0,.045,.20),(.345,.30,.235),hair)
        for xx in (-.11,.11):
            part('eye white',(xx,-.261,.085),(.077,.028,.087),white);part('pupil',(xx,-.284,.08),(.039,.018,.049),black);part('eye glint',(xx-.013,-.30,.106),(.012,.007,.015),white)
        for xx in (-.32,.32):part('ear',(xx,0,.04),(.075,.072,.10),skin)
        part('nose',(0,-.287,-.015),(.057,.055,.049),skin);part('soft smile',(0,-.267,-.14),(.107,.025,.036),rose)
        for xx in (-.11,.11):
            q=part('expressive eyebrow',(xx,-.257,.183),(.064,.020,.018),hair);q.rotation_euler.y=.10 if xx<0 else -.10
        for j in range(5):
            xx=-.26+j*.115;q=part('hair fringe',(xx,-.17,.255+.025*cos(j)),(.098,.11,.108),hair);q.rotation_euler.y=-.35+.12*j
        if name=='father':
            part('small moustache',(-.056,-.281,-.082),(.062,.023,.024),hair)
            part('small moustache',(.056,-.281,-.082),(.062,.023,.024),hair)
        self.arms=[];self.legs=[]
        for side in (-1,1):
            self.arms.append([ell(name+' upper arm',(0,0,0),(1,1,1),shirt),ell(name+' forearm',(0,0,0),(1,1,1),skin),ell(name+' hand',(0,0,0),(1,1,1),skin)])
            self.legs.append([ell(name+' thigh',(0,0,0),(1,1,1),blue),ell(name+' shin',(0,0,0),(1,1,1),blue),ell(name+' shoe',(0,0,0),(1,1,1),hair)])
    def pose(self,f,bend,hand_target=None):
        k=self.sc;x,y=self.x,self.y
        # Knees flex; planted shoes remain fixed on ground throughout.
        hip=Vector((x,y+.22*bend*k,(.78-.34*bend)*k))
        shoulder=hip+Vector((0,-.35*bend*k,.58*k))
        head=shoulder+Vector((0,-.15*bend*k,.34*k))
        self.body.location=(hip+shoulder)/2;self.body.scale=(.26*k,.18*k,.39*k);self.body.rotation_euler.x=-.33*bend
        self.hip.location=hip;self.hip.scale=(.23*k,.16*k,.19*k);self.neck.location=shoulder+Vector((0,0,.16*k));self.neck.scale=(.08*k,.08*k,.12*k)
        self.head.location=head;headscale=k*(.88 if self.name=='father' else 1.0);self.head.scale=(headscale,headscale,headscale);self.head.rotation_euler=(.22*bend,0,.06*sin(f/24*2));
        for o in (self.body,self.hip,self.neck,self.head):key(o,f)
        for i,side in enumerate((-1,1)):
            a=hip+Vector((side*.12*k,0,0));foot=Vector((x+side*.16*k,y-.08*k,.12*k));knee=(a+foot)/2+Vector((0,-.26*bend*k,0))
            u,l,shoe=self.legs[i];link_update(u,a,knee,.105*k);link_update(l,knee,foot,.09*k);shoe.location=foot+Vector((0,-.09*k,-.04*k));shoe.scale=(.11*k,.19*k,.08*k)
            a=shoulder+Vector((side*.22*k,0,0));w=Vector((x+side*.30*k,y-.15*k,(.78+.1*bend)*k))
            if side==1 and hand_target is not None:w=Vector(hand_target)
            e=(a+w)/2+Vector((side*.13*k,.04*k,0));u,l,h=self.arms[i];link_update(u,a,e,.085*k);link_update(l,e,w,.065*k);h.location=w;h.scale=(.086*k,.078*k,.08*k)
            for o in self.legs[i]+self.arms[i]:key(o,f)
# Complete world and two independently articulated full bodies.
box('ground',(0,0,-.13),(20,20,.24),grass,.025)
box('raised garden border',(0,-.44,.11),(2.25,1.40,.24),wood,.08);box('garden soil',(0,-.44,.258),(2.08,1.20,.10),soil,.06)
for ii in range(9):
    x=-2.4+ii*.60;box('garden fence',(x,2.2,.62),(.16,.12,1.24),wood,.04)
for z in (.35,.84):box('fence rail',(0,2.23,z),(5.05,.10,.12),wood)
random.seed(37)
for i in range(8):
    x=-4+i*1.18;y=3+random.random();limb('tree trunk',(x,y,.05),(x,y,1.6),.11,wood)
    ell('tree crown',(x,y,1.95),(.65,.52,.80),leaf if i%2 else lightleaf)
for x in (-.84,.80):
    limb('plant stem',(x,-.30,.29),(x,-.30,.67),.028,leaf)
    for dx,dz in ((-.12,.44),(.12,.53),(-.09,.64)):
        o=ell('plant leaf',(x+dx,-.30,dz),(.14,.055,.055),lightleaf);o.rotation_euler.y=-dx*2
    ell('ripe tomato',(x,-.36,.47),(.11,.10,.11),red)
father=Character('father',-1.44,.32,1.08,teal);child=Character('child',.25,.43,.77,sun)
seed=ell('seed held then deposited',(0,0,0),(.048,.032,.048),seedmat)
# 96 true frames; seed stays attached to hand until physical soil contact, then remains in soil.
s.render.fps=24;s.frame_start=1;s.frame_end=96
contact=Vector((.44,-.30,.36));initial=Vector((.49,.05,.86))
for f in range(1,97):
    t=(f-1)/24;down=smooth((t-.45)/1.25);up=smooth((t-2.15)/1.25);b=down*(1-up)
    hand=initial.lerp(contact,down);hand=hand.lerp(initial,up)
    child.pose(f,b,hand);father.pose(f,.36*b,Vector((-1.12,-.05,1.10-.24*b)))
    seed.location=hand+Vector((0,-.045,-.025)) if t<1.9 else contact+Vector((0,-.045,-.025));key(seed,f,('location',))
# Soft rendered surfaces, fixed camera framing complete characters.
world=bpy.data.worlds.new('soft sky');s.world=world;world.use_nodes=True;world.node_tree.nodes['Background'].inputs[0].default_value=(.57,.75,.91,1);world.node_tree.nodes['Background'].inputs[1].default_value=.55
for loc,power,size in [((-4,-5,6),800,5),((4,-1,5),450,4),((0,4,4),600,3)]:
    bpy.ops.object.light_add(type='AREA',location=loc);l=bpy.context.object;l.data.energy=power;l.data.shape='DISK';l.data.size=size;l.rotation_euler=(Vector((0,0,1))-l.location).to_track_quat('-Z','Y').to_euler()
bpy.ops.object.camera_add(location=(3.25,-7.2,4.1));cam=bpy.context.object;cam.rotation_euler=(Vector((-.35,.0,1.18))-cam.location).to_track_quat('-Z','Y').to_euler();cam.data.type='ORTHO';cam.data.ortho_scale=5.95;s.camera=cam
s.render.engine={'cycles':'CYCLES','workbench':'BLENDER_WORKBENCH','eevee':'BLENDER_EEVEE_NEXT'}[engine];s.cycles.samples=24;s.cycles.use_denoising=False;s.render.resolution_x=640;s.render.resolution_y=360;s.render.resolution_percentage=100;s.render.image_settings.file_format='PNG';s.render.threads_mode='FIXED';s.render.threads=5;s.render.filepath=str(out)
# Separate cheap first-frame preflight before expensive full animation.
if engine=='workbench':
    d=s.display.shading;d.light='STUDIO';d.studio_light='paint.sl';d.color_type='MATERIAL';d.show_shadows=False;d.show_cavity=True;d.cavity_type='BOTH';d.background_type='WORLD';s.view_settings.view_transform='Standard';s.view_settings.exposure=.5
    s.display.render_aa='32'
if mode=='still':
    s.frame_set(44);bpy.ops.render.render(write_still=True)
else:
    bpy.ops.render.render(animation=True)

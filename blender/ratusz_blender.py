# -*- coding: utf-8 -*-
"""
Ratusz Starej Warszawy: model i animacja w Blenderze (5.3).

Uruchomienie bez interfejsu:
    blender -b -P ratusz_blender.py -- --save ratusz_warszawa.blend
albo w środowisku z modułem bpy:
    python ratusz_blender.py --save ratusz_warszawa.blend [--render-stills DIR] [--render-film DIR]

Co powstaje:
  * Rynek Starego Miasta (90 x 73 m) z kamienicami w pięciu wersjach (drewniane, gotyckie,
    późnorenesansowe, ruiny 1944, odbudowa),
  * ratusz z cegieł (wątek gotycki) i jego przebudowy 1429-1817, kramy Tylmana z Gameren,
    szubienice 1794, topole 1817, fontanna z Syrenką,
  * animacja: każda epoka ma odcinek osi czasu, cegły spadają z góry (Geometry Nodes
    „SpadajaceCegly”), montaż z osobnymi ujęciami i planszami,
  * znaczniki epok na osi czasu Blendera, przekroje wnętrz (kolekcje Wnetrze_*).
Źródła i stopnie pewności: patrz tekst CZYTAJ_MNIE w pliku .blend.
"""
import bpy, bmesh, math, random, sys, os, colorsys
from mathutils import Vector, Matrix, Euler

random.seed(1817)

# ------------------------------------------------------------------ epoki
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nakladka_os_czasu import EPOCHS, SEG, TOTAL, FPS, seg_start, FRAME_1781, KONIEC, montaz
from rezyseria import ustaw
from render_gpu import konfiguracja
from efekty import efekty

# ------------------------------------------------------------------ narzędzia
def lin(c): return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
def hexrgb(h): return [lin(((h >> 16) & 255) / 255), lin(((h >> 8) & 255) / 255), lin((h & 255) / 255)]
def tone(h, mul=1.0):
    r, g, b = ((h >> 16) & 255) / 255, ((h >> 8) & 255) / 255, (h & 255) / 255
    hh, ll, ss = colorsys.rgb_to_hls(r, g, b)
    hh += (random.random() - 0.5) * 0.02
    ll = min(1, ll * (0.82 + random.random() * 0.32) * mul)
    ss = min(1, ss * (0.85 + random.random() * 0.25))
    r, g, b = colorsys.hls_to_rgb(hh, ll, ss)
    return (lin(r), lin(g), lin(b))

MATS = {}
def mat(name, hexcol, rough=0.85, metal=0.0):
    if name in MATS: return MATS[name]
    m = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0): m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*hexrgb(hexcol), 1)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    b.inputs['Specular IOR Level'].default_value = 0.1 if rough >= 0.9 else 0.3
    m.diffuse_color = (*hexrgb(hexcol), 1)
    MATS[name] = m; return m

def brick_material():
    m = bpy.data.materials.new('Cegla')
    if bpy.app.version < (5, 0, 0): m.use_nodes = True
    nt = m.node_tree; b = nt.nodes['Principled BSDF']
    a = nt.nodes.new('ShaderNodeAttribute'); a.attribute_name = 'col'; a.attribute_type = 'GEOMETRY'
    nt.links.new(a.outputs['Color'], b.inputs['Base Color'])
    b.inputs['Roughness'].default_value = 0.92; b.inputs['Specular IOR Level'].default_value = 0.15
    m.diffuse_color = (*hexrgb(0x9b4631), 1)
    return m

def collection(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(c)
    return c

# ------------------------------------------------------------------ budowniczy siatek
class MB:
    """Składa wiele prostych brył w jeden obiekt (z wieloma materiałami)."""
    def __init__(self):
        self.bm = bmesh.new(); self.mats = []
    def _mi(self, m):
        if m not in self.mats: self.mats.append(m)
        return self.mats.index(m)
    def _add(self, verts, faces, m, loc=(0, 0, 0), rot=(0, 0, 0), smooth=False):
        M = Matrix.Translation(Vector(loc)) @ Euler(rot, 'XYZ').to_matrix().to_4x4()
        vs = [self.bm.verts.new(M @ Vector(v)) for v in verts]
        mi = self._mi(m)
        for f in faces:
            try:
                face = self.bm.faces.new([vs[i] for i in f]); face.material_index = mi; face.smooth = smooth
            except ValueError:
                pass
    def box(self, loc, size, m, rot=(0, 0, 0)):
        sx, sy, sz = size[0] / 2, size[1] / 2, size[2]
        v = [(-sx, -sy, 0), (sx, -sy, 0), (sx, sy, 0), (-sx, sy, 0), (-sx, -sy, sz), (sx, -sy, sz), (sx, sy, sz), (-sx, sy, sz)]
        f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        self._add(v, f, m, loc, rot)
    def prism(self, loc, w, length, h, axis, m):
        """Dach dwuspadowy: kalenica wzdłuż osi 'x' lub 'y', w = rozpiętość."""
        L, W = length / 2, w / 2
        if axis == 'x': v = [(-L, -W, 0), (-L, W, 0), (-L, 0, h), (L, -W, 0), (L, W, 0), (L, 0, h)]
        else:           v = [(-W, -L, 0), (W, -L, 0), (0, -L, h), (-W, L, 0), (W, L, 0), (0, L, h)]
        f = [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (0, 2, 5, 3), (1, 4, 5, 2)]
        self._add(v, f, m, loc)
    def hip(self, loc, w, d, h, m):
        if w >= d:
            r = (w - d) / 2
            v = [(-w/2, -d/2, 0), (w/2, -d/2, 0), (w/2, d/2, 0), (-w/2, d/2, 0), (-r, 0, h), (r, 0, h)]
            f = [(0, 3, 2, 1), (0, 1, 5, 4), (2, 3, 4, 5), (1, 2, 5), (3, 0, 4)]
        else:
            r = (d - w) / 2
            v = [(-w/2, -d/2, 0), (w/2, -d/2, 0), (w/2, d/2, 0), (-w/2, d/2, 0), (0, -r, h), (0, r, h)]
            f = [(0, 3, 2, 1), (1, 2, 5, 4), (3, 0, 4, 5), (0, 1, 4), (2, 3, 5)]
        self._add(v, f, m, loc)
    def tent(self, loc, w, d, h, m, top=0):
        """Dach namiotowy lub jego dolna część do załamania mansardy."""
        base = [(-w/2, -d/2, 0), (w/2, -d/2, 0), (w/2, d/2, 0), (-w/2, d/2, 0)]
        faces = [(0, 3, 2, 1)]
        if top:
            verts = base + [(x * top, y * top, h) for x, y, _ in base]
            faces.append((4, 5, 6, 7))
        else:
            verts = base + [(0, 0, h)]
        for i in range(4):
            j = (i + 1) % 4
            faces.append((i, j, j + 4, i + 4) if top else (i, j, 4))
        self._add(verts, faces, m, loc)

    def lathe(self, loc, profile, seg, m, rot=(0, 0, 0), smooth=True, scale_xy=(1, 1), closed=False):
        v, f, rings = [], [], []
        for (r, z) in profile:
            if r < 1e-4:
                rings.append([len(v)]); v.append((0, 0, z))
            else:
                ring = []
                for k in range(seg):
                    a = 2 * math.pi * k / seg + math.pi / seg
                    ring.append(len(v)); v.append((scale_xy[0] * r * math.cos(a), scale_xy[1] * r * math.sin(a), z))
                rings.append(ring)
        if closed: rings.append(rings[0])
        for A, B in zip(rings, rings[1:]):
            if len(A) == 1 and len(B) == 1: continue
            if len(A) == 1:
                for k in range(seg): f.append((A[0], B[k], B[(k + 1) % seg]))
            elif len(B) == 1:
                for k in range(seg): f.append((A[k], A[(k + 1) % seg], B[0]))
            else:
                for k in range(seg): f.append((A[k], A[(k + 1) % seg], B[(k + 1) % seg], B[k]))
        if not closed and len(rings[0]) > 1: f.append(tuple(reversed(rings[0])))
        if not closed and len(rings[-1]) > 1: f.append(tuple(rings[-1]))
        self._add(v, f, m, loc, rot, smooth)
    def cyl(self, loc, r1, r2, h, seg, m, rot=(0, 0, 0), smooth=True):
        self.lathe(loc, [(r1, 0), (r2, h)], seg, m, rot, smooth)
    def build(self, name, coll, loc=(0, 0, 0), rotz=0.0):
        bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces)
        me = bpy.data.meshes.new(name); self.bm.to_mesh(me); self.bm.free()
        for m in self.mats: me.materials.append(m)
        ob = bpy.data.objects.new(name, me); ob.location = loc; ob.rotation_euler = (0, 0, rotz)
        coll.objects.link(ob)
        return ob

# ------------------------------------------------------------------ cegły (Geometry Nodes)
def make_brick_nodes():
    ng = bpy.data.node_groups.new('SpadajaceCegly', 'GeometryNodeTree')
    it = ng.interface
    it.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
    it.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    for nm, val in [('Start budowy', 1e6), ('Start rozbiorki', 1e6), ('Wysokosc zrzutu', 28.0),
                    ('Przekroj Z', 1e4), ('Cegla H', 0.31), ('Cegla T', 0.45),
                    ('Czas spadania', 16.0), ('Czas rozpadu', 20.0)]:
        s = it.new_socket(nm, in_out='INPUT', socket_type='NodeSocketFloat'); s.default_value = val
        s.min_value = -1e7; s.max_value = 1e7
    it.new_socket('Material', in_out='INPUT', socket_type='NodeSocketMaterial')
    N, L = ng.nodes, ng.links
    gi = N.new('NodeGroupInput'); go = N.new('NodeGroupOutput')
    G = gi.outputs
    def mth(op, a, b=None, clamp=False):
        n = N.new('ShaderNodeMath'); n.operation = op; n.use_clamp = clamp
        for i, v in enumerate((a, b)):
            if v is None: continue
            if isinstance(v, (int, float)): n.inputs[i].default_value = v
            else: L.new(v, n.inputs[i])
        return n.outputs[0]
    def attr(name):
        n = N.new('GeometryNodeInputNamedAttribute'); n.data_type = 'FLOAT'; n.inputs['Name'].default_value = name
        return n.outputs['Attribute']
    def cmp(op, a, b):
        n = N.new('FunctionNodeCompare'); n.data_type = 'FLOAT'; n.operation = op
        for i, v in enumerate((a, b)):
            if isinstance(v, (int, float)): n.inputs[i].default_value = v
            else: L.new(v, n.inputs[i])
        return n.outputs[0]
    def bor(a, b):
        n = N.new('FunctionNodeBooleanMath'); n.operation = 'OR'; L.new(a, n.inputs[0]); L.new(b, n.inputs[1]); return n.outputs[0]
    def comb(x, y, z):
        n = N.new('ShaderNodeCombineXYZ')
        for i, v in enumerate((x, y, z)):
            if isinstance(v, (int, float)): n.inputs[i].default_value = v
            else: L.new(v, n.inputs[i])
        return n.outputs[0]

    frame = N.new('GeometryNodeInputSceneTime').outputs['Frame']
    sep = N.new('ShaderNodeSeparateXYZ'); L.new(N.new('GeometryNodeInputPosition').outputs[0], sep.inputs[0])
    rnd = attr('rnd')
    # postęp spadania 0..1 (każda cegła ma własne opóźnienie zależne od wysokości)
    inP = mth('DIVIDE', mth('SUBTRACT', mth('SUBTRACT', frame, G['Start budowy']), attr('delay')), G['Czas spadania'], clamp=True)
    fc = N.new('ShaderNodeFloatCurve'); L.new(inP, fc.inputs['Value'])
    cu = fc.mapping.curves[0]
    for (x, y) in [(0.3, 0.3), (0.55, 1.0), (0.7, 0.9), (0.83, 1.0), (0.92, 0.975)]:
        cu.points.new(x, y)
    for p in cu.points:
        p.handle_type = 'VECTOR' if abs(p.location[1] - 1.0) < 1e-3 or p.location[0] == 0 else 'AUTO'
    fc.mapping.update()
    fall = mth('SUBTRACT', 1.0, fc.outputs[0])                    # 1 = w powietrzu, 0 = na miejscu
    dropZ = mth('MULTIPLY', fall, mth('ADD', G['Wysokosc zrzutu'], mth('MULTIPLY', rnd, 2.5)))
    # postęp rozpadu 0..1
    outP = mth('DIVIDE', mth('SUBTRACT', mth('SUBTRACT', frame, G['Start rozbiorki']), attr('delay_out')), G['Czas rozpadu'], clamp=True)
    outSq = mth('MULTIPLY', outP, outP); outCu = mth('MULTIPLY', outSq, outP)
    newZ = mth('MAXIMUM', mth('MULTIPLY', mth('ADD', sep.outputs['Z'], dropZ), mth('SUBTRACT', 1.0, outSq)), 0.1)
    drift = mth('MULTIPLY', mth('MULTIPLY', mth('SUBTRACT', rnd, 0.5), 5.0), outP)
    wob = mth('MULTIPLY', mth('SUBTRACT', rnd, 0.5), mth('ADD', mth('MULTIPLY', fall, 2.0), mth('MULTIPLY', outP, 4.0)))
    newX = mth('ADD', mth('ADD', sep.outputs['X'], drift), mth('MULTIPLY', wob, fall))
    newY = mth('ADD', sep.outputs['Y'], mth('MULTIPLY', drift, 0.7))
    # usuń cegły jeszcze niezrzucone, już rozsypane i te ponad płaszczyzną przekroju
    sel = bor(bor(cmp('LESS_EQUAL', inP, 0.0), cmp('GREATER_EQUAL', outP, 1.0)), cmp('GREATER_THAN', sep.outputs['Z'], G['Przekroj Z']))
    dele = N.new('GeometryNodeDeleteGeometry'); dele.domain = 'POINT'
    L.new(G['Geometry'], dele.inputs['Geometry']); L.new(sel, dele.inputs['Selection'])
    setp = N.new('GeometryNodeSetPosition'); L.new(dele.outputs[0], setp.inputs['Geometry']); L.new(comb(newX, newY, newZ), setp.inputs['Position'])
    cube = N.new('GeometryNodeMeshCube')
    L.new(comb(1.0, G['Cegla T'], mth('MULTIPLY', G['Cegla H'], 0.9)), cube.inputs['Size'])
    iop = N.new('GeometryNodeInstanceOnPoints')
    L.new(setp.outputs[0], iop.inputs['Points']); L.new(cube.outputs['Mesh'], iop.inputs['Instance'])
    L.new(comb(0.0, 0.0, mth('ADD', attr('rot'), wob)), iop.inputs['Rotation'])
    k = mth('SUBTRACT', 1.0, outCu)
    L.new(comb(mth('MULTIPLY', attr('len'), k), k, k), iop.inputs['Scale'])
    real = N.new('GeometryNodeRealizeInstances'); L.new(iop.outputs[0], real.inputs[0])
    smat = N.new('GeometryNodeSetMaterial'); L.new(real.outputs[0], smat.inputs['Geometry']); L.new(G['Material'], smat.inputs['Material'])
    L.new(smat.outputs[0], go.inputs[0])
    ids = {i.name: i.identifier for i in ng.interface.items_tree if getattr(i, 'in_out', None) == 'INPUT'}
    return ng, ids

class Bricks:
    def __init__(self, color, header, L=0.62, H=0.31, T=0.45, bond='gothic'):
        self.c, self.hc, self.L, self.H, self.T, self.bond = color, header, L, H, T, bond
        self.list = []
    def wall(self, x0, y0, x1, y1, z0, z1, hole=None):
        dx, dy = x1 - x0, y1 - y0; ln = math.hypot(dx, dy); ux, uy = dx / ln, dy / ln
        rot = math.atan2(dy, dx); rows = round((z1 - z0) / self.H)
        for r in range(rows):
            z = z0 + r * self.H + self.H / 2
            s = -(r % 2) * self.L * 0.45; k = r % 2
            while s < ln:
                header = self.bond == 'gothic' and k % 2 == 1
                Lb = self.L * 0.5 if header else self.L
                a, b = max(s, 0), min(s + Lb, ln)
                if b - a > 0.12:
                    sc = (a + b) / 2
                    if not (hole and hole(sc, z, ln)):
                        self.list.append(dict(x=x0 + ux * sc, y=y0 + uy * sc, z=z, len=(b - a) - 0.03, rot=rot,
                                              c=tone(self.hc) if header else tone(self.c)))
                s += Lb; k += 1
        return self
    def rect(self, cx, cy, hx, hy, z0, z1, hole=None):
        t = self.T / 2
        H = (lambda face: (lambda s, z, l: hole(face, s, z, l))) if hole else (lambda face: None)
        self.wall(cx - hx, cy - hy + t, cx + hx, cy - hy + t, z0, z1, H('S'))
        self.wall(cx + hx, cy + hy - t, cx - hx, cy + hy - t, z0, z1, H('N'))
        self.wall(cx + hx - t, cy - hy + 2 * t, cx + hx - t, cy + hy - 2 * t, z0, z1, H('E'))
        self.wall(cx - hx + t, cy + hy - 2 * t, cx - hx + t, cy - hy + 2 * t, z0, z1, H('W'))
        return self
    def cyl(self, cx, cy, rad, z0, z1):
        n = max(6, round(2 * math.pi * rad / (self.L * 0.8))); rows = round((z1 - z0) / self.H)
        for r in range(rows):
            z = z0 + r * self.H + self.H / 2
            for i in range(n):
                a = (i + (r % 2) * 0.5) / n * 2 * math.pi
                self.list.append(dict(x=cx + math.cos(a) * rad, y=cy + math.sin(a) * rad, z=z,
                                      len=2 * math.pi * rad / n - 0.03, rot=a + math.pi / 2,
                                      c=tone(self.c) if (i + r) % 2 else tone(self.hc)))
        return self

# ------------------------------------------------------------------ rejestr części
def set_input(mod, name, value):
    # Blender 5.3 udostępnia wejścia Geometry Nodes przez właściwości gniazd.
    key = GNI[name]
    if hasattr(mod, 'properties'):
        getattr(mod.properties.inputs, key).value = value
    else:
        mod[key] = value

PARTS = []
def brick_part(name, frm, to, bricks, coll, order=0, cert='src', ratusz=True):
    bl = bricks.list
    zs = [b['z'] for b in bl]; zmin, zmax = min(zs), max(zs); rng = max(0.5, zmax - zmin)
    spread = 28.0 if rng > 12 else 20.0
    for b in bl:
        nr = (b['z'] - zmin) / rng; b['rnd'] = random.random()
        b['delay'] = nr * spread + b['rnd'] * 8.0
        b['delay_out'] = (1 - nr) * spread * 0.55 + b['rnd'] * 6.0
    me = bpy.data.meshes.new(name)
    me.from_pydata([(b['x'], b['y'], b['z']) for b in bl], [], [])
    for key in ('rot', 'len', 'delay', 'delay_out', 'rnd'):
        a = me.attributes.new(key, 'FLOAT', 'POINT'); a.data.foreach_set('value', [b[key] for b in bl])
    c = me.attributes.new('col', 'FLOAT_COLOR', 'POINT'); c.data.foreach_set('color', [v for b in bl for v in (*b['c'], 1.0)])
    ob = bpy.data.objects.new(name, me); coll.objects.link(ob)
    mod = ob.modifiers.new('Cegly', 'NODES'); mod.node_group = GN
    set_input(mod, 'Cegla H', bricks.H)
    set_input(mod, 'Cegla T', bricks.T)
    set_input(mod, 'Material', BRICK_MAT)
    PARTS.append(dict(name=name, obj=ob, kind='bricks', frm=frm, to=to, order=order, house=False, cert=cert, ratusz=ratusz))
    return ob

def form_part(name, frm, to, ob, order=0, house=False, cert='src', ratusz=False):
    zmin = min((ob.matrix_world @ Vector(v)).z for v in ob.bound_box)
    zmax = max((ob.matrix_world @ Vector(v)).z for v in ob.bound_box)
    PARTS.append(dict(name=name, obj=ob, kind='form', frm=frm, to=to, order=order, house=house, cert=cert,
                      h=max(2.0, zmax - min(zmin, 0)), ratusz=ratusz))
    return ob

# ------------------------------------------------------------------ życie Rynku
def wydarzenia():
    """Współrzędne w Blenderze. Lokalne +X to kierunek marszu i jazdy."""
    rng = random.Random(1789)
    pi, sin, cos = math.pi, math.sin, math.cos
    grupa = collection('Rynek – ludzie i wydarzenia (hipotezy)')
    siatki = {}
    drewno = mat('Drewno', 0x7a5a3c)
    skora = mat('Twarz', 0xd8a078)
    czarny = mat('Sukno czarne', 0x16151b)
    but = mat('Skóra butów', 0x392c28)
    zloto = mat('Lamówka', 0xd6ac59)
    czerwien = mat('Karmazyn', 0xa82d32)
    granat = mat('Granat', 0x253858)
    cegla = mat('Gruz ceglany', 0xad563d)
    plotno = mat('Płótno', 0xe7d5ac)
    dawne = [mat('Wełna %d' % i, c) for i, c in enumerate(
        (0x885738, 0x716b64, 0x934740, 0x496780, 0x684934))]
    kontusze = [czerwien, granat, mat('Zieleń', 0x28583e), czarny]
    szare = [mat('Drelich %d' % i, c) for i, c in enumerate((0x686b72, 0x928d86, 0x504e51))]

    def scena(nazwa, od, do, zrodlo, pewnosc='src', wysokosc=3):
        nonlocal kol, korzen, start, koniec
        kol = collection(f'{nazwa} {od} – hipoteza', grupa)
        korzen = bpy.data.objects.new(kol.name, None)
        kol.objects.link(korzen)
        korzen.empty_display_size = 0.1
        korzen['źródło'], korzen['pewność wydarzenia'] = zrodlo, pewnosc
        PARTS.append(dict(name=kol.name, obj=korzen, kind='form', frm=od, to=do,
                          order=1, house=False, cert='hip', h=wysokosc, ratusz=False))
        korzen['od_roku'] = od
        okres = [seg_start(i) for i, e in enumerate(EPOCHS) if od <= e['y'] < do]
        start, koniec = okres[0], okres[-1] + SEG - 1

    kol = korzen = start = koniec = None

    def model(nazwa, klucz, buduj, pozycja, kat=0, rodzic=None):
        if klucz not in siatki:
            m = MB()
            buduj(m)
            ob = m.build(nazwa, kol)
            siatki[klucz] = ob.data
        else:
            ob = bpy.data.objects.new(nazwa, siatki[klucz])
            kol.objects.link(ob)
        ob.parent = rodzic or korzen
        ob.location = pozycja
        ob.rotation_euler.z = kat
        ob['cert'] = 'hip'
        return ob

    def droga(ob, trasa):
        # Próbki po łuku pozwalają obrócić zaprzęg razem z dyszlem.
        for f in range(start, koniec + 1, 4):
            x, y, kat = trasa((f - start) / (koniec - start))
            ob.location.x, ob.location.y, ob.rotation_euler.z = x, y, kat
            for i in (0, 1):
                ob.keyframe_insert('location', index=i, frame=f)
            ob.keyframe_insert('rotation_euler', index=2, frame=f)
        for fc in action_curves(ob):
            for kp in fc.keyframe_points:
                kp.interpolation = 'LINEAR'

    def wahadlo(ob, os, amplituda, faza, polokres):
        for f in range(start - faza, koniec + polokres + 1, polokres):
            ob.rotation_euler[os] = amplituda
            ob.keyframe_insert('rotation_euler', index=os, frame=f)
            amplituda = -amplituda

    # Sylwetki, tkaniny i rekwizyty są hipotezą. Oś X biegnie w przód.
    def owal(m, p, a, b, c, barwa, kat=0):
        profil = [(sin(j*pi/8), -c*cos(j*pi/8)) for j in range(9)]
        m.lathe(p, profil, 10, barwa, (0, kat, 0), scale_xy=(a, b))

    def lacz(m, a, b, r1, r2, material):
        v = Vector(b) - Vector(a)
        m.cyl(a, r1, r2, v.length, 8, material, v.to_track_quat('Z','Y').to_euler())

    def osoba(x, y, kat, kolor, dystans=0, rola='Mieszczanin', dluga=False, trasa=None, z=0):
        idzie = bool(dystans or trasa)
        gwardia = rola == 'Gwardzista'
        robota = rola in ('Robotnik', 'Taczki', 'Ceglarz')
        rok = korzen['od_roku']
        grupa_stroju = 0 if rok < 1580 else 1 if rok < 1701 else 2 if rok < 1817 else 3 if rok < 1953 else 4
        pas = czerwien if gwardia else (but if robota or kolor == czarny else zloto)
        czepiec = rola == 'Przekupka' or (dluga and rola in ('Klient','Widz','Mieszczanin'))
        gest = not idzie and not gwardia and rng.random() < .55
        wlosy = rng.choice([but, drewno, czarny])
        klucz = (rola, kolor.name, dluga, idzie, grupa_stroju, gest, wlosy.name, czepiec)

        def ramie(m, s, zgiete):
            lokiec = (.025, .24*s, -.31)
            dlon = (.31 if zgiete else .105, .21*s, -.23 if zgiete else -.57)
            lacz(m, (0,0.215*s,0), lokiec, .094, .066, kolor)
            owal(m, (0,.215*s,-.01), .093,.084,.093, kolor)
            lacz(m, lokiec, dlon, .072,.055, kolor)
            lacz(m, Vector(dlon).lerp(Vector(lokiec),.17), dlon, .06,.057, pas)
            owal(m, dlon, .062,.044,.085, skora, -.7 if zgiete else 0)

        def sylwetka(m):
            dol = .17 if dluga and not idzie else .51 if dluga else .73 if grupa_stroju < 4 else .84
            m.lathe((0,0,0), [(.335 if dluga else .224,dol), (.221,.86), (.183,1.04),
                                (.243,1.31), (.237,1.394), (.115,1.46)], 12, kolor, scale_xy=(.72,1))
            m.cyl((0,0,1.4), .076,.074,.14,10, skora)
            m.lathe((0,0,0), [(.193,1.012),(.196,1.079)], 12,pas,scale_xy=(.74,1))
            if grupa_stroju in (1,2,3):
                m.lathe((0,0,1.41), [(.145,0),(.108,.065)], 12, plotno, scale_xy=(.9,1))
                for i in range(4):
                    owal(m,(.15+.009*i,0,1.14+.073*i),.014,.016,.016,pas)
            if czepiec:
                m.lathe((.065,0,0), [(.25,.22),(.165,1.03)], 10,plotno,scale_xy=(.79,1))
            if gwardia:
                lacz(m, (.115,-.16,1.418), (.168,.142,1.02),.044,.044,plotno)
            # Odrębne płaszczyzny brody, policzków, nosa i włosów.
            m.lathe((.016,0,1.48), [(.066,0),(.104,.066),(.12,.154),(.102,.235),(.04,.265)],
                    12,skora,scale_xy=(1.03,.86))
            owal(m,(-.031,0,1.654),.125,.111,.137,wlosy)
            owal(m,(.138,0,1.588),.032,.024,.038,skora,-.28)
            for s in (-1,1):
                owal(m,(.127,.044*s,1.627),.009,.013,.008,but)
                owal(m,(-.012,.102*s,1.585),.021,.014,.032,skora)
            if czepiec:
                owal(m,(-.052,0,1.667),.147,.13,.153,plotno)
                owal(m,(-.172,0,1.57),.081,.084,.09,plotno)
            elif grupa_stroju == 0:
                m.lathe((-.046,0,1.69),[(.144,0),(.154,.065),(.101,.144),(.018,.19)],10,kolor,(0,-.32,0))
                m.lathe((0,0,1.29),[(.3,0),(.22,.12),(.134,.21)],10,but,scale_xy=(.71,1))
            elif grupa_stroju == 2 and not robota:
                m.cyl((0,0,1.71),.145,.123,.14,12,czarny)
                m.lathe((0,0,1.72),[(.27,0),(.28,.067),(.24,.1)],3,czarny,smooth=False)
                m.lathe((0,0,1.814),[(.251,0),(.251,.012)],3,pas,smooth=False)
                owal(m,(-.14,0,1.497),.066,.064,.125,wlosy)
            elif grupa_stroju == 1 or (grupa_stroju == 3 and not robota):
                m.cyl((0,0,1.708),.21,.214,.026,14,but)
                m.cyl((0,0,1.728),.145,.117,.139,12,kolor)
                m.cyl((0,0,1.739),.146,.146,.039,12,but)
            elif rok < 2000:
                owal(m,(.022,0,1.749),.168,.128,.077,kolor)
                m.cyl((.069,0,1.703),.131,.128,.018,12,but)
            for s in (-1,1):
                if not idzie:
                    lacz(m,(0,.093*s,.89),(.05*s,.105*s,.1),.093,.059,but)
                    owal(m,(.06+.05*s,.105*s,.067),.137,.071,.068,but)
            if rola == 'Uciekinier':
                m.lathe((-.29, 0, .86), [(.18, 0), (.32, .25), (.08, .6), (.14, .68)], 7, plotno, smooth=False)
            if rola == 'Ceglarz':
                m.box((.31, 0, 1.155), (.2, .4, .14), cegla)
            if rola == 'Taczki':
                for s in (-1, 1):
                    m.box((.67, s*.26, .68), (1.42, .07, .07), drewno)
                m.tent((.88, 0, .47), .7, .55, .38, drewno, 1.35)
                m.cyl((1.22, .09, .27), .27, .27, .18, 10, but, (pi/2, 0, 0))
                for i in (-1, 0, 1):
                    m.box((.89+i*.25, 0, .85), (.21, .46, .14), cegla)

        ob = model(rola, klucz, sylwetka, (x, y, z), kat)
        ob['postać'] = True
        ob.scale = (1, 1, 1 if rola == 'Taczki' else rng.uniform(.92, 1.05))
        faza = rng.randrange(10)
        # Na łuku prędkość pieszych jest przybliżona. Długość kroku wynika z drogi.
        predkosc = (4 if trasa else abs(dystans)) * FPS / (koniec-start)
        polokres = 11 if predkosc >= .65 else 15
        wykrok = predkosc * polokres / FPS / 2
        if idzie:
            droga(ob, trasa or (lambda t: (x+dystans*t*cos(kat), y+dystans*t*sin(kat), kat)))
        else:
            wahadlo(ob, 0, .018, faza, rng.randint(21, 33))
        for s in (-1, 1):
            zgiete = (gest and s > 0) or rola == 'Ceglarz'
            reka = model('Rękaw i dłoń', ('ramię',kolor.name,pas.name,s,zgiete),
                         lambda m: ramie(m,s,zgiete), (0,0,1.39), rodzic=ob)
            if zgiete and gest:
                wahadlo(reka, 1, .22, faza, 21)
            if not idzie:
                continue
            if rola not in ('Taczki','Ceglarz'):
                wahadlo(reka, 1, -s*wykrok*1.36, faza, polokres)

            def gora(m):
                m.cyl((0,0,-.43), .077,.105,.43,9,kolor)
            def dol(m):
                m.cyl((0,0,-.39), .056,.082,.39,9,but)
                m.cyl((0,0,-.115), .084,.085,.043,9,but)
                owal(m,(.05,0,-.411),.143,.072,.062,but)
            udo = model('Udo', ('udo',kolor.name), gora, (0,s*.094,.894), rodzic=ob)
            lydka = model('But', 'but', dol, (0,0,-.43), rodzic=udo)
            # W fazie podporu stopa cofa się względem biodra. W powrocie zgina się kolano.
            for j in range(-2, (koniec-start)//polokres*2+6):
                f = start - faza + j*polokres/2
                t = (j + (2 if s < 0 else 0)) % 4
                x_stopy = (-wykrok, 0, wykrok, 0)[t]
                h = .747 if t == 1 else .813
                zgiecie = math.acos(min(1, math.hypot(x_stopy,h)/.82))
                udo.rotation_euler.y = -math.atan2(x_stopy,h) - zgiecie
                lydka.rotation_euler.y = 2*zgiecie
                for czesc in (udo,lydka):
                    czesc.keyframe_insert('rotation_euler', index=1, frame=f)

    def towary(m):
        m.box((0,0,0), (.75,2.1,.82), drewno)
        for i, tkanina in enumerate([granat, czerwien, zloto, kontusze[2]]):
            for j in range(2 if i%2 else 1):
                m.cyl((-.43, i*.25-.84, .93+.228*j),.115,.115,.86,12,tkanina,(0,pi/2,0))
                m.cyl((.43, i*.25-.84, .93+.228*j),.065,.065,.012,10,plotno,(0,pi/2,0))
        m.lathe((0,.57,.82),[(.22,0),(.32,.23),(.3,.27)],12,but)
        for j in range(10):
            owal(m,(.21*cos(.63*j),.57+.21*sin(.63*j),1.11),.07,.07,.07,zloto)
        owal(m,(0,.57,1.14),.149,.15,.1,czerwien)

    def rozmowa(x, y, paleta):
        for j in range(3):
            a = 2*pi*j/3
            osoba(x+.795*cos(a), y+.795*sin(a), a+pi, rng.choice(paleta), rola='Rozmówca', dluga=j==0)

    # Dwa rozstawy drewnianych kramów. Kupujący stoją przy ladach, piesi idą za nimi.
    for od, do, r, paleta in [(1300, 1429, 9, dawne), (1429, 1580, 13, dawne), (1580, 1701, 13, kontusze)]:
        scena('tlum-targ' if od < 1580 else 'tlum-sejm', od, do,
              'Pela 2001, Zwierz 2014 przyp. 22' if od < 1580 else 'Zwierz 2014 za Jarzębskim 1643', 'prob')
        for s in (-1, 1):
            rozmowa(s*23, s*(r+2), paleta)
            for i in range(12):
                osoba((i-5.5)*3+rng.uniform(-.6,.6), s*(r+rng.uniform(2,3)), -s*pi/2,
                      rng.choice(paleta), dluga=i%3 == 0)
            for i in range(8):
                osoba(-23+i*5, s*(r+4.5+rng.random()), 0, rng.choice(paleta), (koniec-start)/18)

    scena('Kuchnie magnackie', 1621, 1701, 'Zwierz 2014 za Jarzębskim 1643, s. 71', 'prob')
    def kuchnia(m):
        for i in range(3):
            a = i*2*pi/3
            m.cyl((.95*cos(a), .95*sin(a), 0), .06, .05, 2.45, 6, drewno, (0, -.4, a))
            m.cyl((.23*cos(a), .23*sin(a), .05), .26, 0, .6, 6, mat('Ogień', 0xff7621))
        m.cyl((0, 0, 1.18), .035, .035, 1.1, 6, czarny)
        m.lathe((0, 0, .56), [(.32, 0), (.59, .25), (.52, .66)], 10, czarny)
    for y in (-12, 12):
        model('Kocioł na trójnogu', 'kuchnia', kuchnia, (-21, y, 0))
        osoba(-22.4, y, 0, dawne[0], rola='Kucharz')

    for od, do in [(1701, 1749), (1764, 1781)]:
        scena('tlum-kramy', od, do, 'Żaryn 1953, Zwierz 2014', 'prob')
        for s in (-1, 1):
            rozmowa(35*s, -6, kontusze)
            for i in range(6):
                model('Sukno i kosz', 'towary', towary, (29.4*s, -11.5+i*4.6, 0), 0 if s > 0 else pi)
                osoba(28.6*s, -11.5+i*4.6, 0 if s > 0 else pi, rng.choice(kontusze), rola='Kupiec', dluga=True)
                osoba(32*s, -15+i*5, pi/2, rng.choice(kontusze), 3.3)
            for i in range(5):
                model('Lada kupca', 'towary', towary, (s*(5+i*4.6),18.8,0), pi/2)
                osoba(s*(5+i*4.6), 18, pi/2, rng.choice(kontusze), rola='Kupiec')
                osoba(s*(5+i*4.6), 22.8, -pi/2, rng.choice(kontusze), 3.2)

    scena('pozar-1749', 1749, 1750, 'Żaryn 1953 za Kurierem Polskim 1749, nr 672')
    for s in (-1, 1):
        for i in range(8):
            osoba(-21+i*6, s*18, s*pi/2, rng.choice(kontusze), rng.uniform(5, 7), 'Uciekinier')
        for y in (-12, -6, 6, 12):
            osoba(s*28.5, y, 0 if s > 0 else pi, rng.choice(kontusze), 6, 'Uciekinier')
    for i in range(12):
        osoba(-8.25+i*1.5, -28, pi/2, granat, rola='Gwardzista')

    scena('hold-1764', 1764, 1781, 'Żaryn 1953, ryc. 130, plan w AGAD', 'prob', 8)
    def dekoracja(m):
        # Łuk centralny i dwie pary bocznych arkad.
        for i in range(-2, 3):
            x = i*5
            h = 4 if not i else 2.5
            for s in (-1, 1):
                m.box((x+s*2.3, -21, 0), (.42, .65, h), plotno)
            for j in range(12):
                a = (j+.5)*pi/12
                m.box((x+2.1*cos(a), -21, h+2.1*sin(a)), (.43, .64, .65), plotno, (0, -a, 0))
            m.box((x, -21, h+2.5), (5, .82, .32), zloto)
        m.box((0, -31, 0), (5, 3, .6), drewno)
        for x in (-2, 2):
            for y in (-32, -30):
                m.cyl((x, y, .6), .09, .09, 3.7, 8, zloto)
        m.tent((0, -31, 4.3), 5, 3.2, 1.15, czerwien, .3)
        m.box((0, -31, .6), (1.45, 1, .7), zloto)
        m.box((0, -31.45, 1.3), (1.45, .2, 1.6), czerwien)
        for s in (-1, 1):
            for j in range(3):
                m.box((s*(6+j*1.6), -26.65, 0), (1.25, 9.5, .3+j*.36), drewno)
    model('Brama, arkady, ławy i tron Zuga', 'Zug', dekoracja, (0, 0, 0))
    for s in (-1, 1):
        for j in range(3):
            for i in range(10):
                x, y = s*(6+j*1.6), -22.6-i*.9
                osoba(x, y, math.atan2(-31-y, -x), rng.choice(kontusze), rola='Delegat', dluga=True, z=.3+j*.36)

    scena('procesja-1789', 1789, 1794, 'Zwierz 2014, przyp. 21')
    def kareta(m):
        m.box((0, 0, .56), (2.12, 1.28, .23), but)
        m.tent((0, 0, .79), 1.7, 1.23, .72, czarny, 1.1)
        m.box((0, 0, 1.51), (1.82, 1.32, .64), granat)
        for x in (-.88, 0, .88):
            m.box((x, 0, 1.49), (.07, 1.36, .7), zloto)
        m.tent((0, 0, 2.15), 2.15, 1.57, .32, czarny, .72)
        for s in (-1, 1):
            m.box((1.77, s*.405, .93), (1.93, .052, .052), drewno)
            for x in (-.43,.43):
                m.box((x,s*.671,1.56),(.717,.033,.518),mat('Szkło karety',0x37536b,.18,.35))
                m.box((x,s*.695,1.594),(.027,.03,.45),zloto)
            for h in (1.47,2.13):
                m.box((0,s*.684,h),(1.89,.044,.05),zloto)
            m.box((.92,s*.648,1.47),(.14,.14,.245),plotno)
            m.tent((.92,s*.648,1.715), .19,.19,.12,czarny)
        # Sylwetka konia i uprząż stanowią hipotezę.
        masc = mat('Gniada sierść', 0x84472c, .58)
        owal(m,(2.25,0,1.235),.792,.324,.373,masc)
        for x in (1.76,2.71):
            owal(m,(x,0,1.245),.36,.346,.43,masc)
        lacz(m,(2.59,0,1.29),(2.984,0,1.996),.316,.171,masc)
        owal(m,(2.733,0,1.77),.117,.18,.436,czarny,.494)
        owal(m,(3.076,0,1.91),.184,.162,.277,masc,-.64)
        lacz(m,(3.075,0,1.966),(3.36,0,1.598),.172,.108,masc)
        owal(m,(3.353,0,1.602),.142,.125,.129,but)
        lacz(m,(3.28,0,1.705),(3.302,0,1.67),.145,.144,czarny)
        lacz(m,(1.47,0,1.434),(1.22,0,.543),.103,.069,czarny)
        for s in (-1,1):
            lacz(m,(3,s*.091,2.057),(2.974,s*.132,2.279),.067,.01,masc)
            owal(m,(3.166,s*.148,1.947),.032,.021,.029,czarny)
            lacz(m,(3.001,s*.155,2.063),(3.302,s*.137,1.662),.025,.018,czarny)
            lacz(m,(3.30,s*.132,1.69),(.91,s*.482,1.281),.014,.014,but)
            lacz(m,(2.56,s*.334,1.523),(2.809,s*.313,.935),.048,.043,czarny)
            owal(m,(2.74,s*.363,1.096),.049,.03,.049,zloto)
        m.lathe((2.129,0,1.244),[(.395,0),(.399,.123)],16,czarny,(0,pi/2,0),scale_xy=(1,.836))

    def konczyna_konia(m, kier):
        staw = (-.098*kier,0,-.52)
        lacz(m, (0,0,0),staw,.153,.068,but)
        owal(m,staw,.082,.08,.102,but)

    def pecina(m):
        lacz(m,(0,0,0),(.015,0,-.49),.066,.045,but)
        owal(m,(.015,0,-.493),.064,.065,.072,but)
        lacz(m,(.015,0,-.482),(.077,0,-.574),.052,.063,but)
        m.cyl((.086,0,-.657),.097,.071,.104,10,czarny)

    def kola(m):
        for s in (-1, 1):
            m.lathe((0, s*.78, 0), [(.42,-.07), (.5,-.07), (.5,.07), (.42,.07)],
                    12, but, (pi/2, 0, 0), closed=True)
            for j in range(4):
                a = j*pi/4
                m.box((-.45*sin(a), s*.78, -.45*cos(a)), (.055, .08, .9), drewno, (0, a, 0))

    def szlak(d, bok=0):
        # Od portalu po prostej, ćwierćokręgiem o promieniu 8 m i dalej ku narożnikowi.
        a = min(pi/2, max(0, (d-6)/8))
        x = 28+min(d, 6)+(8+bok)*sin(a)
        y = -8+(8+bok)*cos(a)-max(0, d-6-4*pi)
        # Łagodny skręt w kierunku wylotu ulicy przy rogu.
        t = max(0, (-y-19)/15)
        return x+1.9*t*t, y, -a+math.atan(3.8*t/15)

    for i in range(8):
        ob = model('Kareta Jana Dekerta' if i == 7 else 'Kareta', 'kareta', kareta, (0, 0, 0))
        droga(ob, lambda t: szlak(1.2+4.85*i+5*t))
        for s in (-1, 1):
            os = model('Oś z kołami', 'koła', kola, (s*.77, 0, .5), rodzic=ob)
            for f, droga_m in [(start, 0), (koniec, 5)]:
                os.rotation_euler.y = droga_m/.5
                os.keyframe_insert('rotation_euler', index=1, frame=f)
            for kp in action_curves(os)[0].keyframe_points:
                kp.interpolation = 'LINEAR'
            for przod in (-1, 1):
                noga = model('Noga konia', ('noga konia',przod), lambda m: konczyna_konia(m,przod),
                             (2.24+przod*.484, s*.184, 1.18), rodzic=ob)
                kopyto = model('Pęcina i kopyto', 'kopyto', pecina, (-.098*przod,0,-.52), rodzic=noga)
                przesuniecie = i + (14 if s > 0 else 0) + (7 if przod > 0 else 0)
                for j in range(-1, SEG//7+7):
                    f = start-przesuniecie+j*7
                    noga.rotation_euler.y = (.162,-.303,-.155,.0)[j%4]
                    kopyto.rotation_euler.y = (0,.71,0,0)[j%4]
                    for czesc in (noga,kopyto):
                        czesc.keyframe_insert('rotation_euler', index=1, frame=f)
    for s in (-1, 1):
        for i in range(25):
            osoba(0, 0, 0, czarny, rola='Przedstawiciel', dluga=i%3 == 0,
                  trasa=lambda t: szlak(1+i*1.48+4*t, s*1.55))
    for i in range(24):
        x, y, a = szlak(1+i*1.48, 2.43)
        osoba(x, y, a-pi/2, rng.choice(dawne), rola='Widz', dluga=i%2 == 0)

    scena('egzekucja-1794', 1794, 1795, 'Zahorski 1967, Norblin 1794, Zwierz 2014')
    for j in range(4):
        for i in range(30):
            a = (i+rng.uniform(-.21,.21))*pi/15
            x, y = (10+j*1.2)*cos(a), (4.8+j*.9)*sin(a)
            osoba(x, -26+y, math.atan2(-y, -x), rng.choice(kontusze), rola='Widz', dluga=i%3 == 0)

    def sklad(m, odbudowa):
        for i in range(70):
            if odbudowa:
                m.box(((i%7-3)*.51, (i//7%2)*.28, i//14*.18), (.49,.26,.17), cegla)
            else:
                a, r = rng.random()*2*pi, rng.uniform(0, 1.8)
                m.box((r*cos(a), r*sin(a), .48*(1-r/1.8)), (.54,.3,.28),
                      rng.choice([cegla, szare[1]]), (0, rng.uniform(-.3,.3), a))
        if odbudowa:
            for i in range(8):
                m.box((0, -1.3+i%4*.29, i//4*.26), (4,.26,.25), drewno)

    for od, do, nazwa, zrodlo in [(1817, 1855, 'rozbiorka-1817', 'Żaryn 1953, ekipa Michała Różyckiego'),
                                    (1953, 2000, 'odbudowa-1953', 'Pela 2001')]:
        scena(nazwa, od, do, zrodlo)
        for j in range(3):
            y = (j-1)*5
            for x in (-7, 0, 7):
                model('Cegły i belki' if od == 1953 else 'Gruz', (od, x if od == 1817 else 0),
                      lambda m: sklad(m, od == 1953), (x, y, 0))
                osoba(x-2.6, y, 0, rng.choice(szare+[granat]), rola='Robotnik')
            for i in range(4):
                osoba(-11+i*5.5, y+2.45, 0, rng.choice(szare+[granat]), 3, 'Ceglarz' if i%2 else 'Taczki')

    scena('targowisko-1855', 1855, 1912, 'Zwierz 2014')
    def stragan(m):
        towary(m)
        for s in (-1, 1):
            m.box((0, s*1.31, .83), (.1, .1, 1.65), drewno)
        m.prism((0, 0, 2.4), 2.9, 3.3, .63, 'y', daszek)

    for i in range(15):
        a = i*2*pi/15
        daszek = [plotno, dawne[2], dawne[3]][i%3]
        model('Stragan', ('stragan', i%3), stragan, (14*cos(a), 14*sin(a), 0), a)
        for r, bok in [(13, 0), (15.2, -.65), (15.4, .65)]:
            osoba(r*cos(a)-bok*sin(a), r*sin(a)+bok*cos(a), a if r == 13 else a+pi,
                  rng.choice(szare), rola='Przekupka' if r == 13 else 'Klient', dluga=r != 15.2)
        osoba(18*cos(a), 18*sin(a), a+pi/2, rng.choice(szare), 3)

    scena('Spacerowicze', 2000, 3000, 'EPOCHS – Rynek dzisiaj', 'prob')
    for s in (-1,1):
        for j in range(5):
            rozmowa(s*(11+j*5), rng.uniform(4,21), dawne+szare)
            osoba(-24+j*10, 7*s+rng.uniform(-1,1), 0, rng.choice(dawne+szare), 9)
            osoba(23-j*10, 13*s, pi, rng.choice(kontusze+szare), 10)

# ------------------------------------------------------------------ scena
def build():
    global GN, GNI, BRICK_MAT
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.name = 'Rynek_Starego_Miasta'
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'; sc.cycles.samples = 16; sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 4; sc.cycles.diffuse_bounces = 2; sc.cycles.glossy_bounces = 2; sc.cycles.transparent_max_bounces = 4
    sc.render.resolution_x = 1280; sc.render.resolution_y = 720; sc.render.fps = FPS
    sc.frame_start = 1; sc.frame_end = TOTAL
    sc.render.use_persistent_data = True
    sc.view_settings.view_transform = 'AgX'; sc.view_settings.exposure = .0
    sc.view_settings.look = 'AgX - Medium High Contrast'
    sc.unit_settings.system = 'METRIC'

    # niebo i słońce
    w = bpy.data.worlds.new('Niebo'); sc.world = w
    if bpy.app.version < (5, 0, 0): w.use_nodes = True
    sun = bpy.data.lights.new('Slonce', 'SUN'); sun.energy = 2.3; sun.angle = math.radians(1.2)
    sun.color = (1.0, 0.93, 0.84)
    so = bpy.data.objects.new('Slonce', sun); sc.collection.objects.link(so)
    so.rotation_euler = Euler((math.radians(58), 0, math.radians(215 - 180 + 90)), 'XYZ')

    GN, GNI = make_brick_nodes()
    BRICK_MAT = brick_material()

    C_GROUND = collection('Teren'); C_RAT = collection('Ratusz'); C_KR = collection('Kramy_i_plac')
    C_HOUSE = collection('Kamienice'); C_IN = collection('Wnetrza')
    C_IN_P = collection('Wnetrze_piwnica', C_IN); C_IN_G = collection('Wnetrze_parter', C_IN); C_IN_U = collection('Wnetrze_pietro', C_IN)

    RX, RY, HX, HY = 45.0, 36.5, 7.5, 6.5

    # --- teren: ziemia z otworem na rynek, bruk z otworem na piwnicę, zaślepka
    def ring_mesh(name, outer, inner, z, m, coll):
        (ox, oy), (ix, iy) = outer, inner
        v = [(-ox, -oy, z), (ox, -oy, z), (ox, oy, z), (-ox, oy, z), (-ix, -iy, z), (ix, -iy, z), (ix, iy, z), (-ix, iy, z)]
        f = [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        me = bpy.data.meshes.new(name); me.from_pydata(v, [], f); me.materials.append(m)
        ob = bpy.data.objects.new(name, me); coll.objects.link(ob); return ob
    earth = mat('Ziemia', 0x3a3129, 1.0)
    pave = bpy.data.materials.new('Bruk')
    if bpy.app.version < (5, 0, 0): pave.use_nodes = True
    nt = pave.node_tree; pb = nt.nodes['Principled BSDF']; pb.inputs['Roughness'].default_value = 0.95; pb.inputs['Specular IOR Level'].default_value = 0.05
    tc = nt.nodes.new('ShaderNodeTexCoord'); br = nt.nodes.new('ShaderNodeTexBrick')
    br.inputs['Color1'].default_value = (*hexrgb(0x6e675e), 1); br.inputs['Color2'].default_value = (*hexrgb(0x5a534b), 1)
    br.inputs['Mortar'].default_value = (*hexrgb(0x3e3934), 1); br.inputs['Scale'].default_value = 1.6
    br.inputs['Mortar Size'].default_value = 0.025; br.inputs['Brick Width'].default_value = 0.5; br.inputs['Row Height'].default_value = 0.25
    nt.links.new(tc.outputs['Object'], br.inputs['Vector']); nt.links.new(br.outputs['Color'], pb.inputs['Base Color'])
    pave.diffuse_color = (*hexrgb(0x7a7268), 1)
    ring_mesh('Ziemia', (320, 320), (RX, RY), -0.02, earth, C_GROUND)
    ring_mesh('Bruk_Rynku', (RX, RY), (HX, HY), 0.0, pave, C_GROUND)
    ziemia = MB()
    ziemia.box((0,0,-.05),(2*RX,2*RY,.056),mat('Klepisko',0x88674c))
    form_part('Niebrukowany plac',1300,1429,ziemia.build('Niebrukowany plac',C_GROUND))
    plug = MB(); plug.box((0, 0, -0.1), (2 * HX, 2 * HY, 0.1), pave); plug.build('Bruk_nad_piwnica', C_GROUND)
    cellar_earth = MB(); cellar_earth.box((0, 0, -3.6), (2 * HX + 1, 2 * HY + 1, 0.3), earth); cellar_earth.build('Dno_piwnicy', C_GROUND)

    # --- RATUSZ (cegły)
    BRICK_GOT, BRICK_NEW, ZEND = 0x9b4631, 0xa8563b, 0x3d2620
    def win_hole(face, s, z, ln):
        if face == 'S' and abs(s - ln / 2) < 1.1 and z < 3.4: return True
        if not ((1.5 < z < 3.6) or (6.3 < z < 8.6)): return False
        if s < 1.6 or s > ln - 1.6: return False
        m = (s - 1.6) % 2.6; return 0.8 < m < 1.85
    brick_part('Ratusz_parter', 1429, 1817, Bricks(BRICK_GOT, ZEND).rect(0, 0, HX, HY, 0, 4.96, win_hole), C_RAT, 0, 'src')
    brick_part('Ratusz_pietro_gotyk', 1429, 1749, Bricks(BRICK_GOT, ZEND).rect(0, 0, HX, HY, 4.96, 9.92, win_hole), C_RAT, 1, 'src')
    brick_part('Ratusz_pietro_barok', 1750, 1817, Bricks(BRICK_NEW, 0x6b3426, bond='flemish').rect(0, 0, HX, HY, 4.96, 9.92, win_hole), C_RAT, 1, 'src')
    stone = mat('Kamien_gzyms', 0xb9ad98, 0.8)
    m = MB(); m.box((0, 0, 9.9), (15.6, 13.6, 0.35), stone); form_part('Ratusz_gzyms_gotyk', 1429, 1749, m.build('Ratusz_gzyms_gotyk', C_RAT), 2, ratusz=True)
    m = MB(); m.box((0, 0, 9.9), (15.6, 13.6, 0.35), mat('Kamien_gzyms_jasny', 0xc8bca6, 0.8)); form_part('Ratusz_gzyms_barok', 1750, 1817, m.build('Ratusz_gzyms_barok', C_RAT), 2, ratusz=True)
    # Szczyty schodkowe według hipotezy Żaryna (1953).
    tile = mat('Dachowka_gotycka', 0x8f4532, 0.75)
    gable = mat('Cegla_szczytow', BRICK_GOT)
    m = MB()
    m.prism((0, 0, 10.2), 13.8, 16.2, 8.0, 'x', tile)
    for sign in (-1, 1):
        for k in range(5):
            m.box((sign * (HX - 0.05), 0, 10.2 + k * 1.6), (0.6, 13.8 * (1 - k / 5), 2.1), gable)
    form_part('Ratusz_dach_gotycki', 1429, 1621, m.build('Ratusz_dach_gotycki', C_RAT), 3, cert='hip', ratusz=True)
    att = mat('Attyka', 0xc9bfae, 0.8)
    m = MB()
    for (loc, size) in [((0, 6.45, 10.2), (15.4, 0.5, 1.6)), ((0, -6.45, 10.2), (15.4, 0.5, 1.6)), ((7.45, 0, 10.2), (0.5, 12.4, 1.6)), ((-7.45, 0, 10.2), (0.5, 12.4, 1.6))]:
        m.box(loc, size, att)
    for i in range(-3, 4):
        for y in (6.45, -6.45): m.cyl((i * 2.2, y, 11.8), 0.32, 0.0, 1.3, 4, att, smooth=False)
    m.tent((0, 0, 10.2), 13.5, 11.5, 2.2, mat('Dach_ciemny', 0x7d4636, 0.8))
    form_part('Ratusz_attyka_1621', 1621, 1749, m.build('Ratusz_attyka_1621', C_RAT), 3, cert='prob', ratusz=True)
    # Mansarda według rysunku Walla z 1764 r.
    mansard = mat('Dach_barokowy', 0x6e4a3e, 0.75)
    m = MB()
    m.tent((0, 0, 10.2), 15.8, 13.8, 3.2, mansard, top=0.72)
    m.tent((0, 0, 13.4), 15.8 * 0.72, 13.8 * 0.72, 2.2, mansard)
    form_part('Ratusz_dach_mansardowy', 1750, 1817, m.build('Ratusz_dach_mansardowy', C_RAT), 3, cert='src', ratusz=True)
    corners = [(HX, HY), (-HX, HY), (HX, -HY), (-HX, -HY)]
    b = Bricks(BRICK_GOT, ZEND, L=0.5)
    for (x, y) in corners: b.cyl(x, y, 1.25, 0, 10.85)
    brick_part('Ratusz_skarpy_narozne', 1580, 1817, b, C_RAT, 1, 'prob')
    m = MB()
    for (x, y) in corners: m.cyl((x, y, 10.8), 1.45, 0.0, 2.4, 10, mat('Blacha_ciemna', 0x4f5a55, 0.5, 0.3))
    form_part('Ratusz_skarpy_daszki', 1580, 1817, m.build('Ratusz_skarpy_daszki', C_RAT), 3, cert='hip', ratusz=True)
    # Współrzędne HTML (x, wysokość, z) odpowiadają w Blenderze (x, -z, wysokość).
    # Rzut z wykopu pod Syrenkę (Pela 2001), od Strony Dekerta.
    TWX, TWZ = 2.9, 1.9
    TX, TZ = 0, -(HY + TWZ)
    TY = -TZ
    def low_hole(face, s, z, ln):
        return face != 'S' and 12 < z < 14.2 and abs(s - ln / 2) < 0.5
    def up_hole(face, s, z, ln):
        return 23.6 < z < 25.4 and abs(s - ln / 2) < 0.6
    b = Bricks(BRICK_GOT, ZEND).rect(TX, TY, TWX, TWZ, 0, 18, low_hole)
    brick_part('Wieza_dol', 1429, 1817, b, C_RAT, 1, 'prob')
    b = Bricks(BRICK_GOT, ZEND).rect(TX, TY, TWX, TWZ, 18, 26, up_hole)
    brick_part('Wieza_gora_1429', 1429, 1749, b, C_RAT, 2, 'src')
    b = Bricks(BRICK_NEW, 0x6b3426, bond='flemish').rect(TX, TY, TWX, TWZ, 18, 26, up_hole)
    brick_part('Wieza_gora_barok', 1750, 1817, b, C_RAT, 2, 'src')

    m = MB()
    dial = mat('Tarcza_zegara', 0xe9dcbc, 0.6)
    for sign in (-1, 1):
        m.cyl((TX, TY + sign * TWZ, 21.6), 0.8, 0.8, 0.02, 24, dial, (-sign * math.pi / 2, 0, 0), False)
        m.cyl((TX + sign * TWX, TY, 21.6), 0.8, 0.8, 0.02, 24, dial, (0, sign * math.pi / 2, 0), False)
    # Hipoteza wskazówek i podziałki. Tarcze wysunięte przed lico cegieł.
    for i, d in enumerate((TWX,TWZ,TWX,TWZ)):
        a = i*math.pi/2
        n = Vector((math.cos(a),math.sin(a),0))
        v = Vector((-math.sin(a),math.cos(a),0))
        c = Vector((TX,TY,21.6)) + n*(d+.31)
        m.cyl(c,.965,.965,.08,48,mat('Oprawa zegara',0xc58b39),(0,math.pi/2,a))
        m.cyl(c+n*.08,.861,.861,.02,48,dial,(0,math.pi/2,a))
        for j in range(12):
            u = j*math.pi/6
            kier = v*math.sin(u)+Vector((0,0,math.cos(u)))
            m.cyl(c+n*.12+kier*.66,.034,.033,.146,6,tile,(-u,0,a))
        for u, dl in ((-1.09,.45),(.62,.67)):
            m.cyl(c+n*.141,.041,.019,dl,8,mat('Wskazówki',0x34251d),(-u,0,a))
    form_part('Zegar_1545', 1545, 1749, m.build('Zegar_1545', C_RAT), 3, cert='src', ratusz=True)

    m = MB()
    m.tent((TX, TY, 26), 2 * TWX + 0.5, 2 * TWZ + 0.5, 9, tile)
    form_part('Wieza_dach_gotycki', 1429, 1621, m.build('Wieza_dach_gotycki', C_RAT), 3, cert='hip', ratusz=True)

    # Ganek i hełm baniasty (Żaryn 1953, widoki z lat 1621–1662).
    m = MB()
    rail = mat('Kamien_ganku', 0xcfc5b3, 0.8)
    m.box((TX, TY, 26), (2 * TWX + 1, 2 * TWZ + 1, 0.3), rail)
    for sign in (-1, 1):
        for i in range(-2, 3):
            m.box((TX + i * (TWX - 0.15) / 2, TY + sign * (TWZ + 0.35), 26.3), (0.25, 0.25, 1.6), rail)
        for i in range(-1, 2):
            m.box((TX + sign * (TWX + 0.35), TY + i * (TWZ - 0.15), 26.3), (0.25, 0.25, 1.6), rail)
    m.box((TX, TY, 27.9), (2 * TWX + 0.9, 2 * TWZ + 0.9, 0.18), rail)
    profile = [(2.9, 0), (2.9, 0.5), (2, 1), (2.7, 2.4), (2.2, 3.6), (0.9, 4.6),
               (0.45, 5.2), (0.85, 6), (0.6, 6.8), (0.25, 7.2), (0.25, 8.6), (0.05, 10.5)]
    m.lathe((TX, TY, 27.9), profile, 12, mat('Helm_baniasty', 0x2f3d3a, 0.6, 0.3), scale_xy=(0.82, 0.62))
    form_part('Wieza_helm_1621', 1621, 1749, m.build('Wieza_helm_1621', C_RAT), 3, cert='src', ratusz=True)

    m = MB()
    m.box((TX, TY, 26), (6.1, 4.1, 0.3), mat('Drewno_wiezy', 0x6b5844))
    m.tent((TX, TY, 26.3), 6.1, 4.1, 3.2, mat('Dach_wiezy', 0x5a4a3c))
    form_part('Wieza_dach_1750', 1750, 1781, m.build('Wieza_dach_1750', C_RAT), 3, cert='src', ratusz=True)

    m = MB()
    trim = mat('Gzyms_nadstawy', 0xd8cdb8)
    m.box((TX, TY, 26), (6.1, 4.1, 0.35), trim)
    m.box((TX, TY, 26.35), (4.6, 3, 4.2), mat('Drewno_nadstawy', 0x8a7a66))
    m.box((TX, TY, 30.55), (4.9, 3.3, 0.3), trim)
    dome = [(1.5, 0), (1.4, 0.6), (1, 1.3), (0.45, 1.8), (0.12, 2.2), (0.12, 2.8)]
    m.lathe((TX, TY, 30.85), dome, 12, mat('Kopulka', 0x5f6b5e, 0.5, 0.3))
    ball = [(0.32 * math.sin(a), -0.32 * math.cos(a)) for a in (i * math.pi / 10 for i in range(11))]
    m.lathe((TX, TY, 34), ball, 14, mat('Galka', 0xc9a24a, 0.35, 0.8))
    m.box((TX, TY, 34.2), (0.06, 0.06, 1.6), mat('Maszt', 0x2a2a2a))
    m.box((TX + 0.48, TY, 35.2), (0.9, 0.04, 0.5), mat('Choragiewka', 0xc9a24a, 0.4, 0.7))
    form_part('Wieza_nadstawa_1781', 1781, 1817, m.build('Wieza_nadstawa_1781', C_RAT), 3, cert='src', ratusz=True)

    # Ryzalit tylko od południa, naprzeciw wieży.
    y0 = -(HY + 0.55)
    def rh(s, z, ln):
        if z < 3.4 and abs(s - ln / 2) < 1.1: return True
        return ((1.5 < z < 3.6) or (6.3 < z < 8.6) or (10.6 < z < 12.4)) and abs(s - ln / 2) < 0.55
    b = Bricks(0xd9c9a8, 0xc9b892, bond='flemish', H=0.35)
    b.wall(-2.7, y0, 2.7, y0, 0, 13.65, rh)
    brick_part('Ratusz_ryzalit_1781', 1781, 1817, b, C_RAT, 2, 'src')
    m = MB()
    tym = mat('Tynk_klasycystyczny', 0xe7dcc4, 0.8)
    m.box((0, y0, 13.6), (6, 1.3, 0.45), tym)
    m.prism((0, y0, 14.05), 6, 1, 2.4, 'y', tym)
    m.prism((0, -(HY - 1.6), 13.9), 5.6, 5, 2.2, 'y', mansard)
    form_part('Ratusz_tympanon_1781', 1781, 1817, m.build('Ratusz_tympanon_1781', C_RAT), 3, cert='src', ratusz=True)

    # --- KRAMY TYLMANA Z GAMEREN 1701 (55 x 34 m)
    KX, KY, KD = 27.5, 17.0, 5.5
    def kh(s, z, ln, step):
        if z > 3.1: return False
        m_ = (s - 1.2) % step; return 1.4 < s < ln - 1.4 and 0.5 < m_ < step - 0.6
    b = Bricks(0xa3573e, 0x7c3a2a, L=0.9, H=0.44, T=0.5, bond='flemish')
    b.rect(0, 0, KX, KY, 0, 4.4, lambda f, s, z, l: (z < 4.0) if abs(s - l / 2) < 2 else kh(s, z, l, 4.6))
    b.rect(0, 0, KX - KD, KY - KD, 0, 4.4, lambda f, s, z, l: kh(s, z, l, 3.6))
    brick_part('Kramy_Tylmana_1701', 1701, 1817, b, C_KR, 0, 'src', ratusz=False)
    m = MB(); roof = mat('Dach_kramow', 0x4a3a33, 0.8); st = mat('Kamien_attyki', 0xd6ccb8, 0.75)
    for (loc, size) in [((0, KY - KD / 2, 4.4), (2 * KX, KD, 0.4)), ((0, -KY + KD / 2, 4.4), (2 * KX, KD, 0.4)),
                        ((KX - KD / 2, 0, 4.4), (KD, 2 * KY - 2 * KD, 0.4)), ((-KX + KD / 2, 0, 4.4), (KD, 2 * KY - 2 * KD, 0.4))]:
        m.box(loc, size, roof)
    for z, hh in ((4.8, 0.25), (5.75, 0.22)):
        m.box((0, KY, z), (2 * KX + 0.3, 0.5, hh), st); m.box((0, -KY, z), (2 * KX + 0.3, 0.5, hh), st)
        m.box((KX, 0, z), (0.5, 2 * KY, hh), st); m.box((-KX, 0, z), (0.5, 2 * KY, hh), st)
    x = -KX
    while x <= KX + 1e-6:
        for y in (KY, -KY): m.cyl((x, y, 5.05), 0.15, 0.1, 0.7, 6, st, smooth=False)
        x += 0.55
    y = -KY + 0.55
    while y < KY:
        for xx in (KX, -KX): m.cyl((xx, y, 5.05), 0.15, 0.1, 0.7, 6, st, smooth=False)
        y += 0.55
    for (px, py, ax) in [(0, KY + 0.3, 'y'), (0, -KY - 0.3, 'y'), (KX + 0.3, 0, 'x'), (-KX - 0.3, 0, 'x')]:
        if ax == 'y':
            m.box((px - 2.3, py, 0), (0.7, 0.7, 4.6), st); m.box((px + 2.3, py, 0), (0.7, 0.7, 4.6), st)
            m.box((px, py, 4.6), (5.4, 0.8, 0.8), st); m.prism((px, py, 5.4), 5.6, 0.8, 1.5, 'y', st)
        else:
            m.box((px, py - 2.3, 0), (0.7, 0.7, 4.6), st); m.box((px, py + 2.3, 0), (0.7, 0.7, 4.6), st)
            m.box((px, py, 4.6), (0.8, 5.4, 0.8), st); m.prism((px, py, 5.4), 5.6, 0.8, 1.5, 'x', st)
    form_part('Kramy_dach_attyka_portale', 1701, 1817, m.build('Kramy_dach_attyka_portale', C_KR), 1)
    # drewniane kramy (hipoteza)
    wood, woodr = mat('Drewno', 0x7a5a3c, 0.9), mat('Drewno_dach', 0x5a4330, 0.9)
    m = MB()
    for i in range(9):
        for y in (9, -9):
            m.box((-20 + i * 5, y, 0), (3.4, 3.0, 2.6), wood); m.prism((-20 + i * 5, y, 2.6), 3.8, 3.4, 1.3, 'x', woodr)
    form_part('Kramy_drewniane_ok1300', 1300, 1429, m.build('Kramy_drewniane_ok1300', C_KR), 1, cert='hip')
    m = MB()
    for i in range(6):
        for y in (13, -13):
            m.box((-15 + i * 6, y, 0), (3.4, 3.0, 2.6), wood); m.prism((-15 + i * 6, y, 2.6), 3.8, 3.4, 1.3, 'x', woodr)
    form_part('Kramy_drewniane_1429', 1429, 1701, m.build('Kramy_drewniane_1429', C_KR), 2, cert='hip')
    # Pręgierz i kuna (Jarzębski 1643, Zwierz 2014). Położenie kuny według Peli (2001).
    kx, ky = RX - 16, RY - 12.5
    px, py = kx - 5, ky + 1.5
    base = mat('Kamien_pregierza', 0x9c9384)
    m = MB()
    m.box((kx, ky, 0), (1.4, 1.4, 0.3), base)
    m.box((kx, ky, 0.3), (0.4, 0.4, 2.8), mat('Slup_kuny', 0x4b3a2c))
    # Obręcz w pionowej płaszczyźnie XZ, po południowej stronie słupa.
    ring = [(0.28 + 0.04 * math.cos(i * math.pi / 3), 0.04 * math.sin(i * math.pi / 3)) for i in range(6)]
    m.lathe((kx, ky - 0.24, 1.7), ring, 16, mat('Zelazo_kuny', 0x2b2b2b, 0.5, 0.7),
            rot=(math.pi / 2, 0, 0), closed=True)
    m.box((px, py, 0), (2.4, 2.4, 0.3), base)
    m.box((px, py, 0.3), (1.7, 1.7, 0.3), base)
    m.cyl((px, py, 0.6), 0.36, 0.3, 3.6, 12, mat('Kolumna_pregierza', 0xb3aa98))
    m.box((px, py, 4.2), (0.9, 0.9, 0.35), base)
    form_part('Pregierz_i_kuna', 1621, 1800, m.build('Pregierz_i_kuna', C_KR), 2, cert='prob')

    # szubienice 1794
    m = MB(); gw = mat('Drewno_szubienic', 0x4b3a2c, 0.9); gy = -26
    for x in (-5, 0, 5):
        m.box((x - 1.4, gy, 0.6), (0.35, 0.35, 5), gw); m.box((x + 1.4, gy, 0.6), (0.35, 0.35, 5), gw); m.box((x, gy, 5.6), (3.4, 0.35, 0.35), gw)
    m.box((0, gy, 0), (16, 4, 0.6), mat('Pomost', 0x5c4a3a, 0.9))
    form_part('Szubienice_1794', 1794, 1795, m.build('Szubienice_1794', C_KR), 1, cert='hip')
    # topole 1817
    m = MB(); fence = mat('Ogrodzenie', 0x2c2c2c, 0.6); leaf = mat('Topola', 0x3d5a36, 0.9); trunk = mat('Pien', 0x4a3a2a, 0.9)
    m.box((0, 10, 0), (32, 0.12, 1), fence); m.box((0, -10, 0), (32, 0.12, 1), fence); m.box((16, 0, 0), (0.12, 20, 1), fence); m.box((-16, 0, 0), (0.12, 20, 1), fence)
    for i in range(8):
        for y in (-8.5, 8.5):
            m.box((-14 + i * 4, y, 0), (0.3, 0.3, 1), trunk); m.cyl((-14 + i * 4, y, 0.7), 1.0, 0.0, 11, 8, leaf)
    for i in range(4):
        for x in (-14, 14): m.cyl((x, -4.5 + i * 3, 0.7), 1.0, 0.0, 11, 8, leaf)
    form_part('Plac_z_topolami_1817', 1817, 1855, m.build('Plac_z_topolami_1817', C_KR), 1, cert='src')
    # Syrenka
    def syrenka(name, stc, frm, to, cert):
        m = MB(); s = mat(name + '_kamien', stc, 0.8); bz = mat('Braz', 0x3a4a44, 0.4, 0.6)
        m.cyl((0, 0, 0), 4.4, 4.2, 0.9, 32, s); m.cyl((0, 0, 0.84), 3.8, 3.8, 0.1, 32, mat('Woda', 0x3f5f6e, 0.1))
        m.box((0, 0, 0.5), (1.4, 1.4, 2.2), s)
        m.lathe((0, 0, 2.7), [(0.45, 0), (0.6, 0.4), (0.42, 0.9), (0.3, 1.6), (0.42, 2.2), (0.28, 2.6), (0.22, 2.75), (0.27, 2.95), (0.0, 3.2)], 12, bz)
        m.cyl((-0.5, 0.1, 4.2), 0.55, 0.55, 0.08, 16, bz, rot=(0, math.radians(90), 0))
        m.box((0.45, 0, 4.4), (0.07, 0.07, 1.9), mat('Miecz', 0x6a7570, 0.3, 0.8), rot=(0, math.radians(-20), 0))
        form_part(name, frm, to, m.build(name, C_KR), 1, cert=cert)
    syrenka('Fontanna_Syrenka_1855', 0x8d877b, 1855, 1928, 'src')
    syrenka('Syrenka_dzis_kopia', 0x9a9488, 2000, 3000, 'src')

    # --- KAMIENICE
    SIDES = [('Strona_Dekerta', 8, (-RX + 5, RY), (RX - 5, RY), 0.0),
             ('Strona_Zakrzewskiego', 7, (-RX + 5, -RY), (RX - 5, -RY), math.pi),
             ('Strona_Barssa', 12, (RX, -RY + 4), (RX, RY - 4), -math.pi / 2),
             ('Strona_Kollataja', 9, (-RX, -RY + 4), (-RX, RY - 4), math.pi / 2)]
    OLD = [0xb98a5e, 0xa9655a, 0xc9b27c, 0x8f9a83, 0xc7b9a3, 0x9d7a66, 0xb59a6a]
    NEW = [0xd9a441, 0xc8664f, 0xe2cfa1, 0x9fb08a, 0xe8dcc4, 0xb6784f, 0x8ea1b0, 0xd78f62]
    win, frame_m, side = mat('Okno', 0x1e2328, 0.25), mat('Obramienie', 0xf0e8d8, 0.7), mat('Sciana_boczna', 0x6c625a, 0.9)
    STY = [('drewniana', 1300, 1429), ('gotycka', 1429, 1607), ('renesansowa', 1607, 1944), ('ruina', 1944, 1953), ('odbudowana', 1953, 3000)]
    def house(style, w, i, dep=14.0):
        m = MB()
        if style == 'drewniana':
            h = 6 + (i % 2); body = mat('Dom_drewniany', 0x7d5a3d, 0.95)
            m.box((0, dep / 2, 0), (w - 0.6, dep, h), body); m.prism((0, dep / 2, h), w - 0.2, dep + 0.6, 4, 'y', mat('Gont', 0x5b4a3b, 0.95))
            for x in (-w / 4, w / 4): m.box((x, -0.02, 2.9), (0.9, 0.12, 1.0), win)
            m.box((0, -0.02, 0), (1.2, 0.12, 2.2), win)
        elif style == 'gotycka':
            h = 11 + (i % 3); body = mat('Dom_gotycki_cegla', 0x96472f, 0.9)
            m.box((0, dep / 2, 0), (w - 0.4, dep, h), body); m.prism((0, dep / 2, h), w - 0.3, dep, 6.5, 'y', mat('Dachowka', 0x6e2f22, 0.75))
            m.prism((0, -0.05, h), w - 0.4, 0.4, 6.75, 'y', body)
            for z in (3.5, 6.5, 9.0):
                for x in (-w / 4, w / 4):
                    m.box((x, -0.02, z), (0.9, 0.12, 1.6), win); m.cyl((x, -0.02, z + 1.6), 0.45, 0.0, 0.5, 4, win, smooth=False)
            m.box((0, -0.02, 0), (1.4, 0.12, 2.6), win)

        elif style in ('renesansowa', 'odbudowana'):
            pal = NEW if style == 'odbudowana' else OLD; col = pal[(i * 5 + 3) % len(pal)]
            h = 14 + (i % 3) * 1.2; body = mat(f'Tynk_{style}_{col:06x}', col, 0.9)
            m.box((0, dep / 2, 0), (w - 0.3, dep, h), body)
            m.box((0, 0.25, h), (w - 0.3, 0.5, 2.2), body)
            m.box((0, -0.1, h - 0.25), (w, 0.7, 0.35), frame_m)
            for k in range(3): m.cyl(((k - 1) * (w - 1.5) / 2, 0.25, h + 2.2), 0.35, 0.0, 1.4, 4, body, smooth=False)
            m.prism((0, dep / 2 + 0.5, h), dep - 1, w - 0.6, 3, 'x', mat('Dachowka_ren', 0x6e3a2c, 0.75))
            xs = (-w / 3.2, 0, w / 3.2)
            for z in (4.0, 7.2, 10.4):
                for x in xs:
                    # Hipoteza detalu elewacji – szprosy, parapety i gzymsy.
                    m.box((x,-.157,z),(.054,.065,1.7),frame_m)
                    m.box((x,-.155,z+1.06),(1,.067,.066),frame_m)
                    m.box((x,-.131,z-.165),(1.43,.34,.133),frame_m)
                    m.box((x,-.124,z+1.79),(1.42,.26,.132),frame_m)
                    m.box((x, -0.02, z - 0.12), (1.25, 0.06, 1.95), frame_m); m.box((x, -0.06, z), (1.0, 0.12, 1.7), win)
            for j in range(15):
                a = (j+.5)*math.pi/15
                m.box((.89*math.cos(a),-.123,2.52+.89*math.sin(a)),(.22,.31,.215),frame_m,(0,-a,0))
            for s in (-1,1):
                m.box((s*.91,-.109,0),(.228,.29,2.59),frame_m)
            m.cyl((0,-.045,2.46),.789,.789,.1,18,win,(math.pi/2,0,0))
            m.box((0, -0.06, 0), (1.6, 0.12, 2.6), win)
            for x in (-w / 3.2, w / 3.2): m.box((x, -0.06, 0.8), (1.4, 0.12, 1.6), win)
            m.box((0, -0.05, 3.3), (w - 0.3, 0.12, 0.18), frame_m)
        else:  # ruina
            h = 3 + ((i * 37) % 7); body = mat('Ruina', 0x4a433d, 0.95)
            m.box((0, dep * 0.3, 0), (w - 0.4, dep * 0.6, h), body)
            m.box((-w * 0.2, 0.4, 0), (w * 0.4, 0.8, h + 2 + (i % 4)), body)
            for k in range(3):
                m.box(((random.random() - 0.5) * w * 0.8, -0.02, 1 + random.random() * (h - 2)), (1.0 + random.random(), 0.12, 1.2 + random.random()), win)
            rub = mat('Gruz', 0x4a443e, 0.95)
            for k in range(4):
                s = 1.2 + random.random() * 1.6
                m.box(((random.random() - 0.5) * w, -1.2 - random.random() * 2.5, -0.2), (s, s * 0.9, s * 0.7), rub,
                      rot=(random.random() * 0.4, random.random() * 0.4, random.random() * 3))
        return m, h
    for si, (sname, n, a, b2, rotz) in enumerate(SIDES):
        dx, dy = (b2[0] - a[0]) / n, (b2[1] - a[1]) / n; w = math.hypot(dx, dy)
        c_side = collection(sname, C_HOUSE)
        for i in range(n):
            x, y = a[0] + dx * (i + 0.5), a[1] + dy * (i + 0.5)
            for (st_, frm, to) in STY:
                m, h = house(st_, w, i + si * 3)
                ob = m.build(f'{sname}_{i + 1:02d}_{st_}', c_side, (x, y, 0), rotz)
                form_part(ob.name, frm, to, ob, 0, house=True, cert='hip')

    # --- WNĘTRZA (hipoteza poza piwnicą)
    wallc, wood2, dark = mat('Mur_piwnicy', 0x7d6a58, 0.95), mat('Drewno_mebli', 0x5d4026, 0.8), mat('Krata', 0x2f2f2f, 0.5)
    m = MB()
    m.box((0, 0, -3.2), (2 * HX, 2 * HY, 0.2), mat('Posadzka_piwnicy', 0x4a4038, 0.95))
    m.box((0, HY - 0.25, -3.0), (2 * HX, 0.5, 3.0), wallc); m.box((0, -HY + 0.25, -3.0), (2 * HX, 0.5, 3.0), wallc)
    m.box((HX - 0.25, 0, -3.0), (0.5, 2 * HY, 3.0), wallc); m.box((-HX + 0.25, 0, -3.0), (0.5, 2 * HY, 3.0), wallc)
    m.box((-2.4, 0, -3.0), (0.45, 2 * HY - 1, 3.0), wallc)
    for i in range(6): m.cyl((5.6 - 0.65, 5 - i * 1.8, -2.4), 0.55, 0.55, 1.3, 12, mat('Beczka', 0x6b4a2b, 0.7), rot=(0, math.radians(90), 0))
    m.box((1.2, 0.5, -2.2), (3.2, 1.1, 0.15), wood2); m.box((1.2, -2.5, -2.2), (3.2, 1.1, 0.15), wood2)
    for x in (-6, -4): m.box((x, 2.2, -3.0), (1.6, 0.12, 2.2), dark)
    m.build('Piwnica_szynk_i_areszt', C_IN_P)
    m = MB(); plaster = mat('Tynk_wnetrza', 0xd8cfbf, 0.9)
    m.box((0, 0, 0.0), (2 * HX - 0.9, 2 * HY - 0.9, 0.1), mat('Podloga', 0x8a6a4a, 0.8))
    m.box((-2.2, 0, 0), (0.3, 2 * HY - 0.9, 3.9), plaster); m.box((2.2, 0, 0), (0.3, 2 * HY - 0.9, 3.9), plaster)
    m.box((-4.8, 0, 0.9), (5.0, 1.4, 0.12), wood2); m.box((-4.8, 1.1, 0), (5.0, 0.4, 0.5), wood2); m.box((-4.8, -1.1, 0), (5.0, 0.4, 0.5), wood2)
    m.box((4.8, 4.5, 0), (1.6, 1.2, 1.4), wood2); m.box((4.8, 2.8, 0), (1.6, 1.2, 1.4), wood2); m.box((6.6, 3, 0), (0.6, 4, 3.2), mat('Szafa_archiwum', 0x6b4a2b))
    m.box((4.8, -2.4, 0.9), (2.6, 1.2, 0.1), wood2)
    m.build('Parter_izba_sadowa_kancelaria', C_IN_G)
    m = MB(); plaster2 = mat('Tynk_wnetrza_pietro', 0xe0d6c4, 0.9)
    m.box((0, 0, 4.7), (2 * HX - 0.9, 2 * HY - 0.9, 0.3), mat('Podloga_pietra', 0x7a5a3d, 0.8))
    m.box((1.4, 0, 5.0), (0.3, 2 * HY - 0.9, 4.0), plaster2); m.box((4.3, 0, 5.0), (5.6, 0.3, 4.0), plaster2)
    m.box((-3.2, 2.2, 5.9), (6.5, 1.2, 0.15), wood2); m.box((-3.2, -2.2, 5.9), (6.5, 1.2, 0.15), wood2); m.box((-6.0, 0, 5.9), (1.2, 5.6, 0.15), wood2)
    m.box((4.4, 3.2, 5.9), (2.2, 1.2, 0.12), wood2); m.box((4.6, -3.6, 5.0), (1.6, 1.0, 1.2), mat('Skrzynia_skarbca', 0x3e3a36, 0.5, 0.3)); m.box((4.6, -1.8, 5.0), (1.6, 1.0, 1.2), mat('Skrzynia_skarbca', 0x3e3a36))
    m.build('Pietro_sala_rady_skarbiec', C_IN_U)
    for c in (C_IN_P, C_IN_G, C_IN_U): c.hide_render = True; c.hide_viewport = True

    # --- harmonogram animacji
    wydarzenia()
    efekty(MB, collection, form_part, mat, hexrgb)
    schedule()

    # --- kamery
    C_CAM = collection('Kamery')
    ustaw(sc, C_CAM, so, hexrgb)
    montaz(sc)
    konfiguracja(sc)
    def still_cam(name, loc, look):
        t = bpy.data.objects.new('Cel_' + name, None); t.location = look; C_CAM.objects.link(t)
        d = bpy.data.cameras.new(name); d.lens = 30
        o = bpy.data.objects.new(name, d); o.location = loc; C_CAM.objects.link(o)
        c = o.constraints.new('TRACK_TO'); c.target = t; c.track_axis = 'TRACK_NEGATIVE_Z'; c.up_axis = 'UP_Y'
        return o
    still_cam('Kamera_wnetrze', (15, -19, 21), (0, 0, 0.5))
    still_cam('Kamera_piwnica', (11, -14, 15), (0, 0, -2.6))
    still_cam('Kamera_ujecie', (44, -56, 36), (-1, 0, 8))

    # --- znaczniki epok na osi czasu
    for i, e in enumerate(EPOCHS):
        sc.timeline_markers.new(f"{e['lab']} {e['title']}", frame=seg_start(i))
    sc.timeline_markers.new('Tytuł', frame=1)
    sc.timeline_markers.new('Źródła i rekonstrukcja', frame=KONIEC)
    sc.frame_set(FRAME_1781)

    # --- opis w pliku
    t = bpy.data.texts.new('CZYTAJ_MNIE')
    t.write(README)

def schedule():
    # Widoczność jest skokowa w punkcie pełnego ściemnienia. Aktorzy i domy
    # stoją na gruncie od pierwszej klatki ujęcia. Budujemy tylko mury z 1429.
    for p in PARTS:
        ob = p['obj']
        ob['cert'], ob['od_roku'], ob['do_roku'] = p['cert'], p['frm'], p['to']
        lata = [i for i, e in enumerate(EPOCHS) if p['frm'] <= e['y'] < p['to']]
        a = seg_start(lata[0]) if lata[0] else 1
        b = seg_start(lata[-1]+1) if lata[-1] < len(EPOCHS)-1 else TOTAL+1
        if p['to'] == 1749 and p['ratusz']:
            # Ujęcie pokazuje chwilę po zaprószeniu ognia, przed utratą dachu.
            b = seg_start(7)
        if p['kind'] == 'bricks':
            mod = ob.modifiers['Cegly']
            budowa = a + 8 + 22*p['order'] if p['frm'] == 1429 else a-100
            set_input(mod, 'Start budowy', float(budowa))
            set_input(mod, 'Wysokosc zrzutu', 3.)
            set_input(mod, 'Start rozbiorki', float(b))
        elif p['frm'] == 1429 and p['ratusz']:
            a += 80 if ob.name != 'Wieza_dach_gotycki' else 102
            for f, z in [(a, .001), (a+16, 1.)]:
                ob.scale.z = z
                ob.keyframe_insert('scale', index=2, frame=f)
        ob['pierwsza_klatka'], ob['ostatnia_klatka'] = a, b-1
        for f, ukryty in [(0,True), (a,False), (b,True)]:
            for pole in ('hide_render','hide_viewport'):
                setattr(ob,pole,ukryty)
                ob.keyframe_insert(pole, frame=f)
        if ob.type == 'EMPTY':
            for dziecko in ob.users_collection[0].objects:
                if dziecko == ob:
                    continue
                dziecko['od_roku'], dziecko['do_roku'] = p['frm'],p['to']
                for f, ukryty in [(0,True), (a,False), (b,True)]:
                    dziecko.hide_render = dziecko.hide_viewport = ukryty
                    for pole in ('hide_render','hide_viewport'):
                        dziecko.keyframe_insert(pole, frame=f)


def action_curves(ob):
    # Od Blendera 5 krzywe są przypisane do slotu akcji.
    anim = ob.animation_data
    if hasattr(anim.action, 'fcurves'):
        return anim.action.fcurves
    return anim.action.layers[0].strips[0].channelbag(anim.action_slot).fcurves

README = """RATUSZ STAREJ WARSZAWY: model w Blenderze (prototyp)

OŚ CZASU
  Każda epoka ma 216 klatek (9 s przy 24 kl./s). Znaczniki na osi czasu Blendera
  noszą nazwy epok: ok. 1300, 1429, 1580, 1607, 1621, 1701, 1749, 1764, 1781, 1789, 1794, 1817,
  1855, 1944, 1953, dziś. Przewiń oś czasu, żeby zobaczyć budowę i rozbiórkę.
  Plansze i przejścia są w kompozytorze. Uruchom render_gpu.py z -- --film.
  Rok 1749 pokazuje trwający pożar przed zawaleniem dachu i górnej części wieży.
  Pora dnia, światło, ruch ognia, pyłu, dymu i wody są hipotezami.

LUDZIE I WYDARZENIA
  Kolekcje oznaczone jako hipotezy zawierają rekonstrukcje na podstawie sceny_ludzie.md.
  cert = hip dotyczy wyglądu i rozmieszczenia. Pewność samego wydarzenia i źródło
  podano osobno na obiekcie nadrzędnym. W 1789 pokazano część z 289 przedstawicieli.

ANIMACJA CEGIEŁ
  Ściany ratusza, wieży, skarp, ryzalitu i kramów to chmury punktów z modyfikatorem
  Geometry Nodes „SpadajaceCegly”. Każdy punkt to jedna cegła (atrybuty: rot, len, col,
  delay, delay_out, rnd). Wejścia modyfikatora:
    Start budowy / Start rozbiorki – klatka startu (1000000 = nigdy),
    Wysokosc zrzutu – z jakiej wysokości spadają cegły,
    Przekroj Z – cegły powyżej tej wysokości są ukryte (przekrój wnętrza, np. 4.1 = parter),
    Czas spadania / Czas rozpadu – w klatkach.
  Ściany gotyckie mają wątek gotycki (wozówka–główka) z ciemniejszymi główkami z zendrówki.
  Cegły są ok. 2 razy większe od prawdziwych (cegła gotycka ok. 28 × 13 × 9 cm).

PRZEKROJE WNĘTRZ
  Kolekcje Wnetrza/Wnetrze_piwnica, _parter, _pietro są ukryte. Włącz jedną, ustaw
  „Przekroj Z” obiektów ratusza (0.02 piwnica, 4.1 parter, 9.0 piętro), ukryj dachy i hełm,
  i patrz kamerą Kamera_wnetrze albo Kamera_piwnica.
  Pewne jest tylko to, że w piwnicy był szynk piwa wareckiego i piątkowskiego
  (Bystroń 1977, s. 25). Reszta układu to hipoteza (typowy program ratusza).

STOPNIE PEWNOŚCI (ŹRÓDŁO / PRAWDOPODOBNE / HIPOTEZA)
  Właściwość cert określa pewność, a do_roku oznacza pierwszy rok poza okresem.
  src – zegar z 1545 r., hełm z gankiem z lat 1620–1621, kramy Tylmana (1701),
  pożar (1749), mansarda i drewniane zakończenie wieży według rysunku Walla (1764),
  ryzalit i drewniana nadstawa z gałką i chorągiewką (1781), rozbiórka (1817).
  prob – wieża od Strony Dekerta (rzut 5,8 × 3,8 m według wykopu z 1999 r.),
  skarpy narożne, attyka, pręgierz i kuna (opis Jarzębskiego z 1643 r.).
  hip – schodkowe szczyty i spiczasty dach wieży do 1621 r. Hipotetyczne są też
  wysokość wieży, kształt kopułki, wygląd pręgierza i kuny oraz głębokość kramów.

ŹRÓDŁA
  Żaryn, „Ratusz staromiejski” (1953), Pela, „Badania archeologiczne na Rynku…” (2001),
  Zwierz, „Zapomnienie i uznanie…” (2014). Szczegóły w kartach epok wersji HTML.
  J. S. Bystroń, Warszawa, PIW 1977 (s. 25, 179); A. Zahorski, Warszawa w powstaniu
  kościuszkowskim, 1967, s. 122; K. Zienkowska, Stanisław August Poniatowski, 2004, s. 410;
  A. Pawlikowska-Piechotka, A. Tryzno, Ekonomiczne Problemy Turystyki 31 (2015);
  A. Ciborowski, Warszawa – o zniszczeniu i odbudowie miasta, 1969; J. P. Norblin,
  egzekucja targowiczan 9 V 1794 (ikonografia); UNESCO, Historic Centre of Warsaw, nr 30.
  Hasła Wikipedii PL/EN użyte jako punkt wyjścia.
"""

# ------------------------------------------------------------------ renderowanie
CERT_COL = {'src': 0x5fae96, 'prob': 0xd9a441, 'hip': 0x9b7fd1}

def set_interior(level):
    """level: None, 'piwnica', 'parter', 'pietro'"""
    clip = {None: 1e4, 'piwnica': 0.02, 'parter': 4.1, 'pietro': 9.0}[level]
    for p in PARTS:
        if p['kind'] == 'bricks' and p['ratusz']: set_input(p['obj'].modifiers['Cegly'], 'Przekroj Z', clip)
        if p['kind'] == 'form' and p['ratusz']: p['obj'].hide_render = level is not None
    cols = {'piwnica': 'Wnetrze_piwnica', 'parter': 'Wnetrze_parter', 'pietro': 'Wnetrze_pietro'}
    for k, cn in cols.items(): bpy.data.collections[cn].hide_render = (k != level)
    bpy.data.objects['Bruk_nad_piwnica'].hide_render = (level == 'piwnica')
    for o in bpy.data.objects:
        if o.name.startswith('Strona_'): o.hide_render = level is not None

def render_still(path, camera, frame, w=1280, h=720, samples=32):
    sc = bpy.context.scene
    sc.camera = bpy.data.objects[camera]; sc.frame_set(frame)
    sc.render.resolution_x, sc.render.resolution_y = w, h; sc.cycles.samples = samples
    sc.render.image_settings.media_type = 'IMAGE'
    sc.render.image_settings.file_format = 'PNG'; sc.render.filepath = path
    bpy.ops.render.render(write_still=True)

def render_stills(d):
    os.makedirs(d, exist_ok=True)
    f1781 = FRAME_1781
    set_interior('parter'); render_still(os.path.join(d, 'wnetrze_parter_1781.png'), 'Kamera_wnetrze', f1781)
    set_interior('pietro'); render_still(os.path.join(d, 'wnetrze_pietro_1781.png'), 'Kamera_wnetrze', f1781)
    set_interior('piwnica'); render_still(os.path.join(d, 'wnetrze_piwnica_1781.png'), 'Kamera_piwnica', f1781)
    set_interior(None)
    # mapa pewności
    saved = {}
    certm = {k: mat('Pewnosc_' + k, v, 0.7) for k, v in CERT_COL.items()}
    for p in PARTS:
        o = p['obj']
        if p['kind'] == 'bricks':
            saved[o.name] = ('b', BRICK_MAT)
            set_input(o.modifiers['Cegly'], 'Material', certm[p['cert']])
        else:
            saved[o.name] = ('f', [s.material for s in o.material_slots])
            for s in o.material_slots: s.material = certm[p['cert']]
    render_still(os.path.join(d, 'mapa_pewnosci_1781.png'), 'Kamera_ujecie', f1781)
    for p in PARTS:
        o = p['obj']; kind, val = saved[o.name]
        if kind == 'b': set_input(o.modifiers['Cegly'], 'Material', val)
        else:
            for s, m in zip(o.material_slots, val): s.material = m
    render_still(os.path.join(d, 'ujecie_1781.png'), 'Kamera_ujecie', f1781)

def render_film(d, start, end, step=1, w=960, h=540, samples=5):
    os.makedirs(d, exist_ok=True)
    sc = bpy.context.scene; sc.camera = bpy.data.objects['Kamera_film']
    sc.render.resolution_x, sc.render.resolution_y = w, h; sc.cycles.samples = samples
    sc.render.image_settings.media_type = 'IMAGE'
    sc.render.image_settings.file_format = 'PNG'
    for f in range(start, end + 1, step):
        out = os.path.join(d, f'klatka_{f:05d}.png')
        if os.path.exists(out): continue
        sc.frame_set(f); sc.render.filepath = out
        bpy.ops.render.render(write_still=True)
        print('RENDERED', f, flush=True)

if __name__ == '__main__':
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
    build()
    if '--save' in argv:
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(argv[argv.index('--save') + 1]), compress=True)
        print('SAVED')
    if '--test' in argv:
        d = argv[argv.index('--test') + 1]; os.makedirs(d, exist_ok=True)
        for fr in [int(x) for x in argv[argv.index('--test') + 2].split(',')]:
            render_still(os.path.join(d, f'test_{fr:05d}.png'), 'Kamera_film', fr, 640, 360, 8)
    if '--render-stills' in argv:
        render_stills(argv[argv.index('--render-stills') + 1])
    if '--render-film' in argv:
        i = argv.index('--render-film'); d = argv[i + 1]
        rng = argv[i + 2] if len(argv) > i + 2 and not argv[i + 2].startswith('--') else f'1-{TOTAL}'
        a, b = [int(x) for x in rng.split('-')]
        step = int(argv[argv.index('--step') + 1]) if '--step' in argv else 1
        render_film(d, a, b, step)

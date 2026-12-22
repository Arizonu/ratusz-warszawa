"""Ruch kamery i oświetlenie Rynku. Współrzędne w metrach, +Y ku Stronie Dekerta."""
import math

import bpy

from nakladka_os_czasu import EPOCHS, SEG, KONIEC, TOTAL, seg_start

# Rok, pozycje kamery, punkty obserwacji i ogniskowe na obu końcach jazdy.
# Oś optyczna biegnie nieco poniżej głównego motywu, nad polem napisów.
UJECIA = [
    (1300, (-29,-30,29), (-11,-28,13), (0,0,-3), (0,-5,0), 28,34),
    (1429, (11,8,55), (32,-17,34), (0,1,1), (0,2,12), 26,20),
    (1580, (20,24,16), (11,16,22), (0,8,19), (0,8.5,21), 40,51),
    (1607, (-29,18,6), (0,13,10), (-5,36,7), (14,36,8), 27,31),
    (1621, (-22,12,25), (-14,26,34), (0,8,29), (0,8,30), 30,34),
    (1701, (44,28,69), (18,29,53), (0,1,0), (0,4,3), 25,24),
    (1749, (39,-33,24), (31,-26,20), (0,3,17), (0,4,18), 21,19),
    (1764, (-18,-22,8), (-9,-22,4.7), (0,-27,1), (0,-29,1.4), 28,30),
    (1781, (-16,-23,14), (3,-15,11), (0,-5,10), (0,-6,11.8), 26,21),
    (1789, (32,-22,2.2), (34,-27,1.67), (42,-13,1.05), (42,-19,.98), 43,49),
    (1794, (-14,-35,7.8), (-7,-35,4.6), (0,-26,1.4), (0,-26,1.75), 22,21),
    (1817, (8,-7,7), (-5,-7,3.8), (2,1,.4), (-2,1,.7), 27,31),
    (1855, (8,-8,2), (4,-9,2.8), (0,0,2.65), (0,0,2.5), 27,25),
    (1944, (-23,11,2), (-10,19,3.2), (0,35,3.4), (5,36,4), 37,35),
    (1953, (11,10,3.5), (-6,16,9), (0,-4,1), (0,-14,2), 34,29),
    (2026, (-8,-14,3.7), (13,-31,12), (0,0,2.5), (0,5,4.4), 32,30),
]

# Hipoteza wizualna. Pozycja słońca, pora dnia i barwy nie są ustaleniami
# historycznymi. Azymut, wysokość, energia, kolor słońca, kolor i moc nieba.
SWIATLO = [
    (-60, 26, 5, 0xffc28b, 0xb9d7fa, .68),
    (125, 48, 4, 0xffe0b5, 0xc7dfff, .72),
    (140, 32, 4, 0xffd69a, 0xbad7ff, .62),
    (40, 35, 4, 0xffcb98, 0xe7d2c8, .67),
    (-86, 24, 5, 0xffcd86, 0x99ccff, .83),
    (150, 47, 4, 0xffe4c2, 0xc7e4ff, .73),
    (68, 13, 1.15, 0xff7c53, 0x779add, .35),
    (48, 52, 5, 0xffd093, 0xffebda, .65),
    (-32, 42, 4.8, 0xffdeaa, 0xbddeff, .65),
    (-56, 33, 2.8, 0xffedd5, 0xaccdff, 1.05),
    (67, 55, 3.2, 0xffe7be, 0xbec9d3, .72),
    (130, 45, 5, 0xffcc88, 0xf1dbbf, .63),
    (33, 39, 4.5, 0xffe7bb, 0xb8dbff, .78),
    (130, 22, 1.8, 0xffe6c6, 0xb9c2ce, .56),
    (171, 45, 4.2, 0xffdbac, 0xc1def3, .67),
    (-48, 39, 5, 0xffdb9c, 0xc4e2ff, .79),
]


def ustaw(sc, kolekcja, slonce, rgb):
    dane = bpy.data.cameras.new('Kamera_film')
    kamera = bpy.data.objects.new('Kamera_film', dane)
    kolekcja.objects.link(kamera)
    sc.camera = kamera
    cel = bpy.data.objects.new('Cel_kamery', None)
    kolekcja.objects.link(cel)
    sledzenie = kamera.constraints.new('TRACK_TO')
    sledzenie.target = cel
    sledzenie.track_axis = 'TRACK_NEGATIVE_Z'
    sledzenie.up_axis = 'UP_Y'
    dane.dof.focus_object = cel
    dane.dof.use_dof = True
    dane.dof.aperture_blades = 8

    # Rozproszone światło otoczenia i jaśniejszy horyzont widoczny w kamerze.
    nt = sc.world.node_tree
    tlo = nt.nodes['Background']
    niebo = nt.nodes.new('ShaderNodeBackground')
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (1.85, 1.49, 1.12, 1)
    ramp.color_ramp.elements[1].position = .58
    ramp.color_ramp.elements[1].color = (.23, .47, .88, 1)
    xyz = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(nt.nodes.new('ShaderNodeTexCoord').outputs['Generated'], xyz.inputs[0])
    nt.links.new(xyz.outputs['Z'], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], niebo.inputs[0])
    mix = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(nt.nodes.new('ShaderNodeLightPath').outputs[0], mix.inputs[0])
    nt.links.new(tlo.outputs[0], mix.inputs[1])
    nt.links.new(niebo.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], nt.nodes.get('World Output').inputs[0])

    def ruch(a, b, ujecie, indeks):
        rok, p0, p1, c0, c1, l0, l1 = ujecie
        az, el, moc, kolor, nieb, sila = SWIATLO[indeks]
        for f, p, c, l in [(a,p0,c0,l0), (b,p1,c1,l1)]:
            kamera.location = p
            cel.location = c
            dane.lens = l
            dane.dof.aperture_fstop = 2.2 if rok in (1580,1789,1855) else 5.6
            kamera.keyframe_insert('location', frame=f)
            cel.keyframe_insert('location', frame=f)
            dane.keyframe_insert('lens', frame=f)
            dane.keyframe_insert('dof.aperture_fstop', frame=f)
            slonce.rotation_euler = (math.radians(90-el), 0, math.radians(az))
            slonce.data.energy = moc
            slonce.data.color = rgb(kolor)
            slonce.keyframe_insert('rotation_euler', frame=f)
            for pole in ('energy','color'):
                slonce.data.keyframe_insert(pole, frame=f)
            tlo.inputs[0].default_value = (*rgb(nieb), 1)
            tlo.inputs[1].default_value = sila
            niebo.inputs[1].default_value = sila * 1.85
            for wej in (tlo.inputs[0], tlo.inputs[1], niebo.inputs[1]):
                wej.keyframe_insert('default_value', frame=f)

    ruch(1, seg_start(0)-1, (1300, (3,-28,9), (0,-25,7), (0,0,2), (0,0,2), 33,36), 0)
    for i, ujecie in enumerate(UJECIA):
        assert ujecie[0] == EPOCHS[i]['y']
        ruch(seg_start(i), seg_start(i+1)-1, ujecie, i)
    ruch(KONIEC, TOTAL, (2026, (13,-31,12), (16,-34,14), (0,5,4.4), (0,5,4.4), 30,30), 15)
    for ob in (kamera, cel, dane, slonce, slonce.data, nt):
        anim = ob.animation_data
        for fc in anim.action.layers[0].strips[0].channelbag(anim.action_slot).fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = 'LINEAR'


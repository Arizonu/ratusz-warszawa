"""Efekty przestrzenne do filmu. Przebieg, barwy i skala są hipotezą."""
import math
import random

import bpy
from mathutils import Vector

from nakladka_os_czasu import SEG, TOTAL, seg_start


def smuga(nazwa, rodzaj, start, barwa):
    # Szum wędruje wzdłuż pionowej osi każdej smugi. Zanik ku krawędziom
    # i nieregularna maska pozwalają nakładać kilka warstw w różnych miejscach.
    material = bpy.data.materials.new(nazwa)
    nt = material.node_tree
    nt.nodes.clear()

    def node(typ, x, y):
        n = nt.nodes.new('ShaderNode' + typ)
        n.location = x, y
        return n

    def polacz(wej, wartosc):
        if isinstance(wartosc, (float, int, tuple)):
            wej.default_value = wartosc
        else:
            nt.links.new(wartosc, wej)

    def dzialanie(op, a, b, x, y, limit=False):
        n = node('Math',x,y)
        n.operation, n.use_clamp = op, limit
        polacz(n.inputs[0], a)
        polacz(n.inputs[1], b)
        return n.outputs[0]

    ogien = rodzaj == 'ogień'
    uv = node('TexCoord', -1700, 0).outputs['Generated']
    xyz = node('SeparateXYZ', -1500, 0)
    polacz(xyz.inputs[0], uv)
    x, _, z = xyz.outputs
    offset = node('VectorMath',-1460,350)
    offset.operation = 'ADD'
    polacz(offset.inputs[0], uv)
    for f, h in [(start,0), (start+SEG,-4.8 if ogien else -1.32)]:
        offset.inputs[1].default_value = (-.15*h,0,h)
        offset.inputs[1].keyframe_insert('default_value', frame=f)
    szum = node('TexNoise',-1220,395)
    polacz(szum.inputs['Vector'], offset.outputs[0])
    szum.inputs['Scale'].default_value = 5.2 if ogien else 3.6
    szum.inputs['Detail'].default_value = 5.
    szum.inputs['Roughness'].default_value = .615
    szum.inputs['Distortion'].default_value = .29
    los = dzialanie('SUBTRACT',szum.outputs[0],.49,-990,392)
    odchyl = dzialanie('MULTIPLY',los,2.4,-805,386)
    dx = dzialanie('SUBTRACT',x,.5,-1270,0)
    xx = dzialanie('MULTIPLY',dx,dx,-1080,0)
    profil = dzialanie('MULTIPLY',xx,5.5,-875,0)
    if ogien:
        wysokosc = dzialanie('MULTIPLY',z,1.34,-840,-260)
    else:
        dz = dzialanie('SUBTRACT',z,.5,-1260,-285)
        zz = dzialanie('MULTIPLY',dz,dz,-1060,-285)
        wysokosc = dzialanie('MULTIPLY',zz,5.5,-850,-285)
    brzeg = dzialanie('ADD',profil,wysokosc,-635,0)
    rdzen = dzialanie('SUBTRACT',1.,brzeg,-445,0)
    sila = dzialanie('ADD',rdzen,odchyl,-220,0,True)
    krawedz = dzialanie('MULTIPLY',rdzen,8.,-220,-225,True)
    krycie = dzialanie('MULTIPLY',sila,krawedz,0,-160)
    if ogien:
        stopa = dzialanie('MULTIPLY',z,11.,-220,-450,True)
        krycie = dzialanie('MULTIPLY',krycie,stopa,186,-320)
        kolor = node('ValToRGB',0,330)
        paleta = kolor.color_ramp
        paleta.elements[0].color = (.32,.006,.0001,1)
        paleta.elements[1].color = (1,.56,.056,1)
        paleta.elements.new(.56).color = (1,.087,.001,1)
        polacz(kolor.inputs[0], sila)
        barwa = kolor.outputs[0]
    else:
        krycie = dzialanie('MULTIPLY',krycie,.43 if rodzaj == 'pył' else .92,200,-250)
    emisja = node('Emission',370,270)
    polacz(emisja.inputs[0],barwa)
    emisja.inputs[1].default_value = 6 if ogien else 1
    mieszaj = node('MixShader',630,0)
    polacz(mieszaj.inputs[0],krycie)
    polacz(mieszaj.inputs[1],node('BsdfTransparent',360,40).outputs[0])
    polacz(mieszaj.inputs[2],emisja.outputs[0])
    polacz(node('OutputMaterial',880,0).inputs[0],mieszaj.outputs[0])
    return material


def efekty(MB, collection, form_part, mat, rgb):
    kol = collection('Żywioły – hipoteza wizualna')
    rng = random.Random(1749)
    pi, sin, cos = math.pi, math.sin, math.cos
    start = seg_start(6)

    def efekt(ob, rok, do, zrodlo):
        ob['źródło'] = zrodlo
        return form_part(ob.name, rok, do, ob, cert='hip')

    pozar = 'Żaryn 1953 za Kurierem Polskim 1749, nr 672'
    pyl = 'Żaryn 1953 – rozbiórka, pył jest hipotezą'
    wojna = 'EPOCHS 1944, Ciborowski 1969 – dym jest hipotezą'
    woda = 'EPOCHS 1855 i dziś, Pela 2001, Zwierz 2014 – układ strumieni jest hipotezą'
    plomien = smuga('Płomień','ogień',start,None)
    dym = smuga('Dym z wieży','dym',start,(.018,.014,.021,1))
    kurz = smuga('Pył ceglany','pył',seg_start(11),(.65,.39,.2,1))
    popiol = smuga('Dym nad ruinami','dym',seg_start(13),(.088,.09,.094,1))

    def pasmo(pozycja, szer, wys, kat, material, od, do, opis, dryf=0):
        m = MB()
        m._add([(-szer/2,0,0),(szer/2,0,0),(szer/2+dryf,0,wys),(-szer/2+dryf,0,wys)],
               [(0,1,2,3)],material)
        ob = m.build(material.name,kol,pozycja,kat)
        ob.visible_shadow = ob.visible_diffuse = ob.visible_glossy = False
        efekt(ob,od,do,opis)

    for x,y,z,r in [(0,8.4,26,3.8), (0,8.4,30,2.95), (-3,1,11,4), (3,1,10.7,4.6)]:
        for i in range(5):
            a = i*2*pi/5
            pasmo((x+r*.82*cos(a),y+r*.78*sin(a),z-rng.random()),
                  r*rng.uniform(1,1.65),rng.uniform(6,12),.82+rng.uniform(-.45,.45),
                  plomien,1749,1750,pozar,rng.uniform(-1,1))
        for j in range(3):
            pasmo((x-2+j*2,y+2,z+2+j*5),11+j*2,16+j*3,.74,dym,1749,1750,pozar,5+j)
        l = bpy.data.lights.new('Łuna','POINT')
        l.shadow_soft_size = 2.
        l.color = rgb(0xff631e)
        ob = bpy.data.objects.new('Łuna',l)
        kol.objects.link(ob)
        ob.location = (x+2.7,y-3.1,z+1.6)
        efekt(ob,1749,1750,pozar)
        for f in range(start,start+SEG+4,4):
            l.energy = rng.uniform(3400,7800)
            l.keyframe_insert('energy', frame=f)
        iskry = MB()
        zar = mat('Żar',0xff7a19).node_tree.nodes['Principled BSDF']
        zar.inputs['Emission Color'].default_value = (1,.162,.003,1)
        zar.inputs['Emission Strength'].default_value = 9.
        for j in range(75):
            iskry.cyl((rng.uniform(-5,5),rng.uniform(-4,4),rng.uniform(.1,10)),
                      .035, .01, rng.uniform(.06,.22), 5, mat('Żar',0xff7a19))
        ob = iskry.build('Iskry',kol,(x,y,z))
        efekt(ob,1749,1750,pozar)
        for j in range(10):
            ob.location = (x+j*.42,y,z+j*.78)
            ob.keyframe_insert('location',frame=start+j*24)

    for j in range(12):
        pasmo((rng.uniform(-8,8),rng.uniform(-3,6),-.75),5,3.9,.13,kurz,1817,1855,pyl,1.7)
        pasmo((-24+j*5,rng.uniform(28,38),-.6),13,rng.uniform(9,24),-.49,popiol,1944,1953,wojna,6)

    # Paraboliczne strugi i rozchodzące się kręgi na powierzchni basenu.
    struga = mat('Wodotrysk',0x86cddd,.16,.34)
    bsdf = struga.node_tree.nodes['Principled BSDF']
    bsdf.inputs['Emission Color'].default_value = (.22,.51,.73,1)
    bsdf.inputs['Emission Strength'].default_value = .42
    for od, do, a, b in [(1855,1928,seg_start(12),seg_start(13)), (2000,3000,seg_start(15),TOTAL)]:
        m = MB()
        for i in range(10):
            kat = i*2*pi/10
            kier = Vector((cos(kat),sin(kat),0))
            for j in range(25):
                t = j/24
                p = kier*(1.02+2*t)+Vector((0,0,1.04+4.4*t-4.5*t*t))
                if j:
                    v = p-poprz
                    m.cyl(poprz,.038-.017*t,.038-.017*t,v.length+.009,7,struga,v.to_track_quat('Z','Y').to_euler())
                poprz = p
            kregi = MB()
            for r in (.19,.34):
                kregi.lathe((0,0,0),[(r-.017,0),(r,.014),(r+.017,0)],32,struga)
            ob = kregi.build('Kręgi na wodzie',kol,kier*3.02+Vector((0,0,.948)))
            efekt(ob,od,do,woda)
            for j, f in enumerate(range(a-i,b+18,10)):
                s = 1.21 if j%2 else .65
                ob.scale = (s,s,1.)
                ob.keyframe_insert('scale',frame=f)
        efekt(m.build('Strugi fontanny',kol),od,do,woda)


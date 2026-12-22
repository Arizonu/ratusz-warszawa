"""Montaż i napisy filmu. Generator pakuje plansze do pliku .blend."""
import base64
import json
import os
import subprocess
import tempfile

import bpy

FPS = 24
INTRO, SEG, OUTRO = 144, 216, 288

# Skróty kart EPOCHS. Przy 1794 pomijamy rozbieżną w źródłach datę dzienną.
KARTY = [
    (1300, 'ok. 1300', 'Lokacja miasta i wytyczenie Rynku',
     'Rynek wytyczono jako plac o wymiarach około 90 × 73 m.'),
    (1429, '1429', 'Gotycki ratusz: pierwsza wzmianka',
     '13 listopada księgi ławnicze odnotowały wizytę interesantów w ratuszu.'),
    (1580, '1580', 'Zegar z lancknechtami i przebudowa de Ralii',
     'Już w 1545 r. mistrz Paweł z Przemyśla zawiesił na wieży nowy zegar.'),
    (1607, '1607', 'Wielki pożar i nowe kamienice',
     'Pożar wybuchł między kramami i strawił 22 kamienice rynkowe.'),
    (1621, '1621', 'Hełm baniasty z gankiem (1620–1621)',
     'Włoscy murarze otynkowali wieżę i umieścili na niej cztery smocze głowy.'),
    (1701, '1701', 'Kramy Tylmana z Gameren',
     'Wokół ratusza stanął murowany budynek z 36 sklepami i czterema wejściami.'),
    (1749, '1749', 'Pożar ratusza',
     'Piorun podpalił wieżę, a kupcy z trudem ratowali towary z kramów.'),
    (1764, '1764', 'Ratusz barokowy i hołd miast',
     'Na hołd miast urządzono na Rynku „salę ogrodową” z arkadami i tronem.'),
    (1781, '1781', 'Przebudowa wczesnoklasycystyczna',
     'Dłuższe elewacje otrzymały ryzality z tympanonami i pilastry.'),
    (1789, '1789', 'Czarna procesja',
     '2 grudnia 289 przedstawicieli miast w czarnych strojach ruszyło karetami na Zamek.'),
    (1794, '1794', 'Ratusz w czasie insurekcji',
     'W maju przed ratuszem stracono przywódców Targowicy.'),
    (1817, '1817', 'Rozbiórka ratusza',
     '27 lipca ekipa Michała Różyckiego zaczęła rozbiórkę ratusza.'),
    (1855, '1855', 'Wodociąg i Syrenka Hegla',
     'Pośrodku placu ustawiono wodotrysk z Syrenką dłuta Konstantego Hegla.'),
    (1944, '1944', 'Zniszczenie Starego Miasta',
     'Po stłumieniu Powstania Warszawskiego Niemcy wysadzali kamienice Starego Miasta.'),
    (1953, '1953', 'Odbudowa 1948–1953',
     'Kamienice odbudowano w formie z XVII–XVIII w., ale ratusza nie odtworzono.'),
    (2026, 'dziś', 'Rynek dzisiaj',
     'Na środku Rynku stoi kopia Syrenki, a oryginał jest w Muzeum Warszawy.'),
]
EPOCHS = [dict(y=y, lab=lab, title=t, sub=sub) for y, lab, t, sub in KARTY]


def seg_start(i):
    return INTRO + 1 + i * SEG


KONIEC = seg_start(len(EPOCHS))
TOTAL = KONIEC - 1 + OUTRO
FRAME_1781 = seg_start(8) + SEG // 2

# Windows GDI+ zapewnia kerning, polskie znaki i antyaliasing bez instalacji
# bibliotek w Pythonie Blendera. Po wygenerowaniu filmu fonty nie są potrzebne.
SKLAD = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$karty = Get-Content -Raw -Encoding UTF8 karty.json | ConvertFrom-Json
$krem = '#fff6e3'
$zloto = '#ffbd68'
$papier = '#eee3d1'
function Napis($tekst, $x, $y, $rozmiar, $barwa, $styl='Regular', $srodek=$false) {
    $font = [Drawing.Font]::new('Georgia', [single]$rozmiar, $styl, 'Pixel')
    $pedzel = [Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml($barwa))
    $format = [Drawing.StringFormat]::GenericTypographic.Clone()
    if ($srodek) { $format.Alignment = 'Center' }
    $w = $g.MeasureString($tekst, $font, 4000, $format).Width
    if ($w -gt 1720) { throw "Zbyt dlugi napis $tekst" }
    $g.DrawString($tekst, $font, $pedzel, [Drawing.PointF]::new($x,$y), $format)
    $pedzel.Dispose()
    $format.Dispose()
    $font.Dispose()
}
function Linia($x1, $y1, $x2, $y2) {
    $g.DrawLine($p, $x1, $y1, $x2, $y2)
}
function Rozeta($x,$y) {
    foreach ($s in @(-1,1)) {
        Linia ($x+18*$s) $y ($x+160*$s) $y
        Linia ($x+10*$s) $y $x ($y-10)
        Linia ($x+10*$s) $y $x ($y+10)
    }
}
$p = [Drawing.Pen]::new([Drawing.ColorTranslator]::FromHtml($zloto), 2)
for ($n = 0; $n -le 17; $n++) {
    $b = [Drawing.Bitmap]::new(1920,1080)
    $g = [Drawing.Graphics]::FromImage($b)
    $g.SmoothingMode = 'AntiAlias'
    $g.TextRenderingHint = 'AntiAliasGridFit'
    if ($n -eq 0) {
        $g.Clear([Drawing.Color]::FromArgb(176,9,16,24))
        Rozeta 960 358
        Napis 'Ratusz Starej Warszawy' 960 414 116 $krem 'Regular' $true
        Napis '1429–1817' 960 595 69 $zloto 'Italic' $true
        Rozeta 960 740
    } elseif ($n -eq 17) {
        $g.Clear([Drawing.Color]::FromArgb(247,10,19,29))
        Rozeta 960 124
        Napis 'Źródła i rekonstrukcja' 960 165 78 $krem 'Regular' $true
        Napis 'Żaryn 1953     ·     Pela 2001     ·     Zwierz 2014' 960 314 48 $zloto 'Italic' $true
        Napis 'Bystroń 1977   ·   Zahorski 1967   ·   Zienkowska 2004   ·   Ciborowski 1969' 960 407 34 $papier 'Regular' $true
        Napis 'Norblin 1794   ·   Pawlikowska-Piechotka i Tryzno 2015   ·   UNESCO, nr 30' 960 464 34 $papier 'Regular' $true
        Rozeta 960 578
        Napis 'Stopnie pewności modelu' 960 628 45 $krem 'Regular' $true
        Napis 'src  —  ze źródła          prob  —  prawdopodobne          hip  —  hipoteza' 960 717 36 $zloto 'Regular' $true
        Napis 'Wygląd, liczba i rozmieszczenie postaci, stroje, światło oraz przebieg efektów' 960 827 33 $papier 'Italic' $true
        Napis 'są hipotezami, podobnie jak część detali architektury.' 960 877 33 $papier 'Italic' $true
    } else {
        $r = [Drawing.Rectangle]::new(0,594,1920,490)
        $a = [Drawing.Color]::FromArgb(0,6,12,20)
        $z = [Drawing.Color]::FromArgb(252,6,12,20)
        $tlo = [Drawing.Drawing2D.LinearGradientBrush]::new($r,$a,$z,90.0)
        $tlo.SetSigmaBellShape(1.0,1.0)
        $g.FillRectangle($tlo,$r)
        $tlo.Dispose()
        $k = $karty[$n-1]
        Napis $k.lab 112 730 68 $zloto 'Bold'
        Linia 112 822 228 822
        Napis $k.title 110 844 57 $krem
        Napis $k.sub 112 935 36 $papier
    }
    $b.Save((Join-Path $PWD "$n.png"),[Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose()
    $b.Dispose()
}
$p.Dispose()
"""


def plansze():
    with tempfile.TemporaryDirectory() as katalog:
        with open(os.path.join(katalog, 'karty.json'), 'w', encoding='utf8') as plik:
            json.dump(EPOCHS, plik, ensure_ascii=False)
        kod = base64.b64encode(SKLAD.encode('utf-16-le')).decode()
        subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', kod],
                       cwd=katalog, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        for i in range(len(EPOCHS) + 2):
            obraz = bpy.data.images.load(os.path.join(katalog, f'{i}.png'))
            obraz.name = f'Plansza {i:02d}'
            obraz.pack()
            yield obraz


def montaz(sc):
    g = bpy.data.node_groups.new('Film – napisy i przejścia', 'CompositorNodeTree')
    sc.compositor_effects.new('Film').node_group = g
    g.interface.new_socket(name='Image', in_out='OUTPUT', socket_type='NodeSocketColor')

    def node(typ, x, y=0):
        n = g.nodes.new(typ)
        n.location = x, y
        return n

    def klucz(socket, f, val):
        socket.default_value = val
        socket.keyframe_insert('default_value', frame=f)

    obraz = node('CompositorNodeRLayers', 0)
    blask = node('CompositorNodeGlare', 240)
    blask.inputs['Type'].default_value = 'Fog Glow'
    blask.inputs['Threshold'].default_value = 1.65
    blask.inputs['Strength'].default_value = .32
    blask.inputs['Size'].default_value = .65
    g.links.new(obraz.outputs['Image'], blask.inputs[0])
    poczatki = [1] + [seg_start(i) for i in range(len(EPOCHS))] + [KONIEC]
    for i, img in enumerate(plansze()):
        y = 520 * i - 9800
        karta = node('CompositorNodeImage', -500, y)
        karta.image = img
        if not i:
            tekst = karta.outputs[0]
            continue
        przelacz = node('CompositorNodeSwitch', -200, y)
        g.links.new(tekst, przelacz.inputs['Off'])
        g.links.new(karta.outputs[0], przelacz.inputs['On'])
        klucz(przelacz.inputs['Switch'], poczatki[i] - 1, False)
        klucz(przelacz.inputs['Switch'], poczatki[i], True)
        tekst = przelacz.outputs[0]
    skala = node('CompositorNodeScale', 0, -650)
    skala.inputs['Type'].default_value = 'Render Size'
    g.links.new(tekst, skala.inputs[0])
    jasnosc = node('CompositorNodeExposure', 245, -650)
    jasnosc.inputs['Exposure'].default_value = 1.05
    g.links.new(skala.outputs[0], jasnosc.inputs[0])
    napisy = node('CompositorNodeAlphaOver', 510)
    g.links.new(blask.outputs[0], napisy.inputs['Background'])
    g.links.new(jasnosc.outputs[0], napisy.inputs['Foreground'])
    miks = node('ShaderNodeMix', 750)
    miks.data_type = 'RGBA'
    miks.inputs[7].default_value = (.002, .004, .008, 1)
    g.links.new(napisy.outputs[0], miks.inputs[6])
    g.links.new(miks.outputs[2], node('NodeGroupOutput', 1000).inputs[0])
    # Ściemnienie maskuje cięcie między dwoma położeniami kamery.
    for a, b in zip(poczatki, poczatki[1:] + [TOTAL + 1]):
        for f, v in [(a, 1.), (a+13, 0.), (b-15, 0.), (b-1, 1.)]:
            klucz(miks.inputs[0], f, v)
        for f, v in [(a, 0.), (a+25, 1.), (b-27, 1.), (b-1, 0.)]:
            klucz(napisy.inputs['Factor'], f, v)
    sc.render.use_compositing = True
    sc.render.compositor_device = 'GPU'


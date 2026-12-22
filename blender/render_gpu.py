"""Blender 5.3 w tle, w katalogu projektu.

Test wybranych klatek: blender -b ratusz_warszawa.blend -P render_gpu.py -- --test 1549 2197
Gotowy montaż: blender -b ratusz_warszawa.blend -P render_gpu.py -- --film
Bez opcji skrypt tylko sprawdza urządzenie i ustawienia.
"""
import os
import sys
import time

import bpy


def konfiguracja(sc):
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'GPU'
    sc.cycles.samples = 8
    sc.cycles.use_denoising = True
    sc.cycles.denoiser = 'OPTIX'
    sc.cycles.max_bounces = 2
    sc.cycles.diffuse_bounces = 1
    sc.cycles.glossy_bounces = 1
    sc.cycles.transparent_max_bounces = 12
    sc.cycles.use_animated_seed = False
    sc.cycles.sample_clamp_indirect = 4
    sc.camera = bpy.data.objects['Kamera_film']
    r = sc.render
    r.use_persistent_data = True
    r.resolution_x, r.resolution_y = 1920, 1080
    r.resolution_percentage = 100
    r.fps, r.fps_base = 24, 1
    r.image_settings.media_type = 'VIDEO'
    r.image_settings.file_format = 'FFMPEG'
    r.ffmpeg.format = 'MPEG4'
    r.ffmpeg.codec = 'H264'
    r.ffmpeg.constant_rate_factor = 'HIGH'
    r.ffmpeg.ffmpeg_preset = 'GOOD'
    r.ffmpeg.use_autosplit = False
    r.filepath = '//film_ratusz_kinowy.mp4'


def optix():
    prefs = bpy.context.preferences.addons['cycles'].preferences
    prefs.compute_device_type = 'OPTIX'
    prefs.get_devices()
    for d in prefs.devices:
        d.use = d.type == 'OPTIX'
    aktywne = [d.name for d in prefs.devices if d.use]
    if not aktywne:
        raise RuntimeError('Brak urządzenia OptiX. Sprawdź sterownik NVIDIA.')
    print('Cycles / OptiX', aktywne, flush=True)


def test(sc, numery):
    if not 1 <= len(numery) <= 6 or any(not sc.frame_start <= f <= sc.frame_end for f in numery):
        raise ValueError('Wybierz od jednej do sześciu klatek z zakresu filmu.')
    r = sc.render
    r.image_settings.media_type = 'IMAGE'
    r.image_settings.file_format = 'PNG'
    r.image_settings.color_mode = 'RGB'
    r.image_settings.compression = 15
    folder = bpy.path.abspath('//test_klatki')
    os.makedirs(folder, exist_ok=True)
    czasy = []
    for f in numery:
        t = time.perf_counter()
        sc.frame_set(f)
        r.filepath = os.path.join(folder, f'test_{f:05d}.png')
        bpy.ops.render.render(write_still=True)
        czasy.append(time.perf_counter() - t)
        print(f'KLATKA {f} razem z zapisem {czasy[-1]:.3f} s', flush=True)
    if len(czasy) > 1:
        srednia = sum(czasy[1:]) / (len(czasy) - 1)
        czas = czasy[0] + srednia * (sc.frame_end - sc.frame_start)
        print(f'Po rozgrzaniu {srednia:.3f} s/kl., szacunek {czas/60:.1f} min')


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    scena = bpy.context.scene
    optix()
    konfiguracja(scena)
    print('Zakres', scena.frame_start, scena.frame_end, scena.render.frame_path())
    if args[:1] == ['--test']:
        test(scena, list(map(int, args[1:])))
    elif args == ['--film']:
        bpy.ops.render.render(animation=True)
    elif args:
        raise ValueError('Użyj --test NUMERY albo --film.')


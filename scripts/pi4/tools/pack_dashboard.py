"""Préparer hors ligne les portraits privés du propriétaire. Pillow sur le poste de préparation seulement."""
import argparse
from pathlib import Path


def pack(frames, dest):
    from PIL import Image
    dest.mkdir(mode=0o700, exist_ok=False)
    for name, stem in [('muse', 'anim'), ('hermit', 'hermit')]:
        for state in ('idle', 'working', 'making', 'milestone'):
            source = frames / f'{stem}_{state}_s400'
            images = []
            for i in range(1, 97):
                with Image.open(source / f'f_{i:03}.jpg') as frame:
                    if frame.format != 'JPEG' or frame.size != (400, 400):
                        raise ValueError('format source')
                    small = frame.convert('RGB').resize((240, 240), Image.Resampling.LANCZOS)
                    small.info.clear()
                    images.append(small)
            if state == 'idle':
                images[0].save(dest / f'{name}-portrait.webp', quality=87)
            output = dest / f'{name}-{state}.webp'
            images[0].save(output, save_all=True, append_images=images[1:], duration=[83, 83, 84]*32,
                           loop=0, quality=75, method=4)
            with Image.open(output) as image:
                if output.stat().st_size > 1536*1024 or not image.is_animated or image.info['loop'] != 0:
                    raise ValueError('animation hors budget')
                total = 0
                for frame_no in range(image.n_frames):
                    image.seek(frame_no)
                    image.load()
                    total += image.info['duration']
                if total != 8000:
                    raise ValueError('durée incorrecte')
                print(output.name, image.n_frames, total, output.stat().st_size)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('frames', type=Path)
    parser.add_argument('dest', type=Path)
    args = parser.parse_args()
    pack(args.frames, args.dest)

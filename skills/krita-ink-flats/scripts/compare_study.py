"""Compare an aligned illustration and guide; optionally check the native Krita export."""
import argparse
import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import xml.etree.ElementTree as ET

from PIL import Image, ImageChops, ImageCms, ImageColor, ImageOps, ImageStat


def srgb(path, matte):
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source)
        rgba = image.convert('RGBA')
        if 'icc_profile' in image.info:
            profile = ImageCms.ImageCmsProfile(BytesIO(image.info['icc_profile']))
            colors = image.convert('RGB') if image.mode in ('RGBA', 'P') else image
            rgb = ImageCms.profileToProfile(colors, profile, ImageCms.createProfile('sRGB'), outputMode='RGB')
        else:
            rgb = rgba.convert('RGB')
        alpha = rgba.getchannel('A')
        if alpha.getextrema()[0] != 255:
            if matte is None:
                raise ValueError('Choose the shared background with --matte for a transparent image')
            background = Image.new('RGB', rgb.size, ImageColor.getrgb(matte))
            return Image.composite(rgb, background, alpha)
        return rgb


def native_export(kra, png):
    with ZipFile(kra) as bundle, Image.open(png) as supplied:
        if supplied.format != 'PNG':
            raise ValueError('--kra expects the corresponding PNG export')
        with Image.open(BytesIO(bundle.read('mergedimage.png'))) as merged:
            same = merged.size == supplied.size and merged.convert('RGBA').tobytes() == supplied.convert('RGBA').tobytes()
        nodes = [n for n in ET.fromstring(bundle.read('maindoc.xml')).iter()
                 if n.tag.rsplit('}', 1)[-1] == 'layer' and n.get('nodetype') == 'paintlayer']
    return {'matches_png': same, 'paint_layers': len(nodes)}


def compare(guide_path, painting_path, space, regions, matte):
    guide = srgb(guide_path, matte)
    painting = srgb(painting_path, matte)
    factor = min(guide.size) / min(painting.size)
    if any(abs(a - b * factor) > 1 for a, b in zip(guide.size, painting.size)):
        raise ValueError('The two frames have different aspect ratios; compare matching compositions')
    scaled = painting.resize(guide.size, Image.Resampling.LANCZOS)
    difference = ImageChops.difference(guide, scaled)
    w, h = space or guide.size
    if min(w, h) <= 0:
        raise ValueError('Layout dimensions must be positive')
    boxes = {'full': (0, 0, guide.width, guide.height)}
    for label, *coordinates in regions:
        x, y, right, bottom = map(float, coordinates)
        if not (0 <= x < right <= w and 0 <= y < bottom <= h) or label in boxes:
            raise ValueError(f'Invalid or duplicate region: {label}')
        box = (round(x*guide.width/w), round(y*guide.height/h),
               round(right*guide.width/w), round(bottom*guide.height/h))
        if box[2] <= box[0] or box[3] <= box[1]:
            raise ValueError(f'Region is smaller than a pixel in the reference: {label}')
        boxes[label] = box
    scores = {}
    for label, box in boxes.items():
        means = ImageStat.Stat(difference.crop(box)).mean
        scores[label] = round(100 * sum(means) / (3 * 255), 5)
    return {'reference_size': guide.size, 'painting_size': painting.size,
            'reference_pixel_boxes': boxes, 'mean_absolute_srgb_error_percent': scores}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('guide', type=Path)
    cli.add_argument('painting', type=Path)
    cli.add_argument('--kra', type=Path, help='Compare the saved native composite with the supplied PNG')
    cli.add_argument('--space', nargs=2, type=int, metavar=('WIDTH','HEIGHT'), help='Units of the region coordinates')
    cli.add_argument('--region', nargs=5, action='append', default=[], metavar=('NAME','X','Y','RIGHT','BOTTOM'))
    cli.add_argument('--matte', help='Shared sRGB background, for example #ffffff')
    args = cli.parse_args()
    result = compare(args.guide, args.painting, args.space, args.region, args.matte)
    if args.kra:
        result['native_export'] = native_export(args.kra, args.painting)
    print(json.dumps(result, indent=2))
    if args.kra and not result['native_export']['matches_png']:
        cli.exit(1, 'The supplied PNG differs from the saved Krita composite.\n')


if __name__ == '__main__':
    main()

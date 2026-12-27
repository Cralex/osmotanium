"""The web converter's Python side, run by worker.js in Pyodide.

convert() runs the converter on a disk image the page mounted and says which player the data
needs; package() zips the data with that player into a folder ready for ScummVM.
"""
import hashlib
import os
import shutil
import struct
import time
import zipfile

from osmoconv import export, games, version

OUT = '/tmp/osmo-out'
DATA = ('osmo.dat', 'osmoimg.dat', 'osmomov.dat', 'audio.vox')

_ex = None


def convert(image, fonts=(), hypercard=(), fix_quirks=False):
    """Convert the image; returns the edition's id ('cd', 'spelunx1'...: games.py)."""
    global _ex
    t = time.time()
    print(f'Osmotanium {version.describe()}')
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    ex = export.Exporter(image, list(fonts), list(hypercard), fix_quirks)
    print('Reading the game...')
    ex.run()
    print('Writing the data...')
    ex.write(OUT)
    ex.report()
    print(f'Converted in {time.time() - t:.0f} s')
    _ex = ex
    return ex.edition()


def folder(edition):
    """The game folder's name for an edition: 'Cosmic Osmo (CD)', 'Spelunx 1.0'..."""
    return games.edition_by_id(edition).folder


def package(edition, player_zip, out_zip, hashes=False):
    """Zip the converted data with the player from player_zip (a release zip) into out_zip,
    inside one folder named for the edition. Returns {name: sha256} when hashes is set."""
    folder_name = folder(edition)
    t = time.time()
    sums = {}
    with zipfile.ZipFile(out_zip, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        with zipfile.ZipFile(player_zip) as p:
            for name in p.namelist():
                data = p.read(name)
                z.writestr(f'{folder_name}/{name}', data)
                if hashes:
                    sums[name] = hashlib.sha256(data).hexdigest()
        for name in DATA:
            path = os.path.join(OUT, name)
            z.write(path, f'{folder_name}/{name}')
            if hashes:
                with open(path, 'rb') as f:
                    data = f.read()
                sums[name] = hashlib.sha256(data).hexdigest()
                if name == 'osmo.dat':   # without the header, which names the converter's version
                    n = struct.unpack('<i', data[8:12])[0]
                    sums['osmo.dat body'] = hashlib.sha256(data[12 + n:]).hexdigest()
    print(f'Packed in {time.time() - t:.0f} s: {os.path.getsize(out_zip) / 1e6:.0f} MB')
    shutil.rmtree(OUT)
    return sums

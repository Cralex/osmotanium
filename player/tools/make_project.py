"""Generate an AGS 3.5.1 project from the editor's 'Empty Game' template.

Usage: make_project.py <AGS Templates dir> <out dir> <game name> <global script .asc> [--clip NAME[=FILE.wav] ...]

A clip given without a file gets a one-second silent placeholder WAV; the real sounds
are supplied at run time through the converter-written audio.vox.

Sets the resolution to 512x342, adds one blank room (room 1, from crm.py) that the
player character starts in, and adds WAV audio clips bundled into audio.vox.
"""
import argparse
import os
import re
import shutil
import sys
import wave

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'converter'))
import crm                      # noqa: E402
import wfn                      # noqa: E402
from osmoconv import clib       # noqa: E402

WIDTH, HEIGHT = 512, 342


def clip_xml(index, name, src):
    return f"""<AudioClip>
              <ID>{index - 1}</ID>
              <SourceFileName xml:space="preserve">{src}</SourceFileName>
              <ScriptName>{name}</ScriptName>
              <Index>{index}</Index>
              <Type>3</Type>
              <BundlingType>InSeparateVOX</BundlingType>
              <FileType>WAV</FileType>
              <DefaultVolume>-1</DefaultVolume>
              <DefaultPriority>Inherit</DefaultPriority>
              <DefaultRepeat>Inherit</DefaultRepeat>
              <FileLastModifiedDate>2026-01-01 00:00:00Z</FileLastModifiedDate>
            </AudioClip>"""


def script_entry(name, key):
    def one(ext, header):
        return f"""
              <Script>
                <FileName>{name}.{ext}</FileName>
                <Name>{name}</Name>
                <Description />
                <Author />
                <Version />
                <Key>{key}</Key>
                <IsHeader>{header}</IsHeader>
              </Script>"""
    return f"""
          <ScriptAndHeader>
            <ScriptAndHeader_Header>{one('ash', 'True')}
            </ScriptAndHeader_Header>
            <ScriptAndHeader_Script>{one('asc', 'False')}
            </ScriptAndHeader_Script>
          </ScriptAndHeader>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('templates')
    ap.add_argument('out')
    ap.add_argument('name')
    ap.add_argument('script')
    ap.add_argument('--clip', action='append', default=[])
    ap.add_argument('--nibble-font', action='store_true', help='add font 3: the 4x1 pixel-pattern font (wfn.py)')
    ap.add_argument('--clip-slots', type=int, default=0, help='add N placeholder clips aSlot1..N (filled from audio.vox)')
    ap.add_argument('--module', action='append', default=[], help='script module NAME: NAME.ash/.asc from --src')
    ap.add_argument('--src', default='.', help='folder holding module sources')
    ap.add_argument('--vmspec-header', action='store_true', help='add module OsmoDefs generated from vmspec.py')
    ap.add_argument('--define', action='append', default=[], help='#define NAME (or NAME=text, a string) in OsmoDefs.ash (needs --vmspec-header)')
    ap.add_argument('--title', help='game name shown by ScummVM and the setup (AGS keeps 50 characters)')
    ap.add_argument('--guid', help='the game\'s GUID (each game needs its own)')
    ap.add_argument('--unique-id', type=int, help='the game\'s unique ID')
    ap.add_argument('--save-folder', help='save game folder name')
    ap.add_argument('--description', help='game description')
    ap.add_argument('--no-debug', action='store_true', help='build with debug mode off (no warnings.log)')
    a = ap.parse_args()

    tpl = clib.read(open(os.path.join(a.templates, 'Empty Game.agt'), 'rb').read())
    if os.path.exists(a.out):
        shutil.rmtree(a.out)
    os.makedirs(os.path.join(a.out, 'AudioCache'))
    for fn, data in tpl.items():
        if fn not in ('template.txt', 'Game.agf', 'GlobalScript.asc'):
            open(os.path.join(a.out, fn), 'wb').write(data)

    agf = tpl['Game.agf'].decode('cp1251')
    agf = agf.replace('<CustomResolution>320,200</CustomResolution>',
                      f'<CustomResolution>{WIDTH},{HEIGHT}</CustomResolution>')
    agf = re.sub(r'(<GameFileName xml:space="preserve">)[^<]*', r'\g<1>' + a.name, agf)
    agf = re.sub(r'(<GameName xml:space="preserve">)[^<]*', r'\g<1>' + a.name, agf)
    agf = re.sub(r'(<SaveGameFolderName xml:space="preserve">)[^<]*', r'\g<1>' + a.name, agf)
    # The game's own identity: the template's GUID and unique ID are shared by every game made
    # from it, and the setup program's title says "Empty Game Setup".
    def xml(t):
        return t.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    if a.title:
        if len(a.title) > 50:
            raise SystemExit('--title: AGS keeps 50 characters')
        agf = re.sub(r'(<GameName xml:space="preserve">)[^<]*', lambda m: m.group(1) + xml(a.title), agf)
        agf = re.sub(r'(<TitleText xml:space="preserve">)[^<]*', lambda m: m.group(1) + xml(a.title) + ' Setup', agf)
    if a.guid:
        agf = re.sub(r'<GUIDAsString>[^<]*</GUIDAsString>', '<GUIDAsString>{' + a.guid + '}</GUIDAsString>', agf)
    if a.unique_id:
        agf = re.sub(r'<UniqueID>\d+</UniqueID>', f'<UniqueID>{a.unique_id}</UniqueID>', agf)
    if a.save_folder:
        agf = re.sub(r'(<SaveGameFolderName xml:space="preserve">)[^<]*', lambda m: m.group(1) + xml(a.save_folder), agf)
    if a.no_debug:
        agf = agf.replace('<DebugMode>True</DebugMode>', '<DebugMode>False</DebugMode>', 1)
    if a.description:
        agf = agf.replace('<Description />', f'<Description xml:space="preserve">{xml(a.description)}</Description>', 1)
        agf = agf.replace('<DeveloperName />', '<DeveloperName xml:space="preserve">Osmotanium</DeveloperName>', 1)
        agf = agf.replace('<ReleaseDate>2018-01-01</ReleaseDate>', '<ReleaseDate>2026-12-03</ReleaseDate>', 1)
    agf = agf.replace('<UnloadedRooms />', """<UnloadedRooms>
          <UnloadedRoom>
            <Number>1</Number>
            <Description IsNull="True" />
          </UnloadedRoom>
        </UnloadedRooms>""", 1)
    agf = agf.replace('<StartingRoom>-1</StartingRoom>', '<StartingRoom>1</StartingRoom>', 1)

    clips = []
    specs = list(a.clip) + [f'aSlot{n}' for n in range(1, a.clip_slots + 1)]
    for i, spec in enumerate(specs, 1):
        name, _, path = spec.partition('=')
        cache = os.path.join(a.out, 'AudioCache', f'au{i:06X}.wav')
        if path:
            shutil.copy(path, cache)
        else:
            with wave.open(cache, 'wb') as w:
                w.setnchannels(1)
                w.setsampwidth(1)
                w.setframerate(22050)
                w.writeframes(b'\x80' * (22050 if not name.startswith('aSlot') else 16))
        clips.append(clip_xml(i, name, os.path.basename(path) if path else f'{name}.wav'))
    if clips:
        # put the clips into the 'Sounds' folder (first empty <AudioClips /> after its Name)
        i = agf.index('<AudioClipFolder Name="Sounds">')
        j = agf.index('<AudioClips />', i)
        agf = agf[:j] + '<AudioClips>\n            ' + '\n            '.join(clips) + '\n          </AudioClips>' + agf[j + len('<AudioClips />'):]
    agf = agf.replace('<AudioIndexer>0</AudioIndexer>', f'<AudioIndexer>{len(clips)}</AudioIndexer>')

    if a.nibble_font:
        open(os.path.join(a.out, 'AGSFNT3.WFN'), 'wb').write(wfn.nibble_font())
        font = """<Font>
        <ID>3</ID>
        <PointSize>0</PointSize>
        <Name xml:space="preserve">Pixels</Name>
        <OutlineFont>0</OutlineFont>
        <OutlineStyle>None</OutlineStyle>
        <SourceFilename />
        <SizeMultiplier>1</SizeMultiplier>
        <VerticalOffset>0</VerticalOffset>
        <LineSpacing>0</LineSpacing>
      </Font>"""
        i = agf.rindex('</Font>') + len('</Font>')
        agf = agf[:i] + '\n      ' + font + agf[i:]
    modules = []
    if a.vmspec_header:
        from osmoconv import vmspec, version
        defs = vmspec.ags_header() + ''.join(
            f'\n#define {d.partition("=")[0]} "{d.partition("=")[2]}"' if '=' in d else f'\n#define {d} 1'
            for d in a.define)
        # the release (and commit, between releases) and the data version this player reads
        defs += f'\n#define OSMO_VERSION "{version.describe()}"\n#define DATA_VERSION {version.DATA_VERSION}'
        open(os.path.join(a.out, 'OsmoDefs.ash'), 'w', newline='\r\n').write(defs + '\n')
        open(os.path.join(a.out, 'OsmoDefs.asc'), 'w', newline='\r\n').write('// constants only\n')
        modules.append('OsmoDefs')
    for m in a.module:
        for ext in ('ash', 'asc'):
            shutil.copy(os.path.join(a.src, f'{m}.{ext}'), os.path.join(a.out, f'{m}.{ext}'))
        modules.append(m)
    if modules:
        entries = ''.join(script_entry(m, 7000 + i) for i, m in enumerate(modules))
        anchor = agf.index('<ScriptAndHeaders>') + len('<ScriptAndHeaders>')
        agf = agf[:anchor] + entries + agf[anchor:]
    open(os.path.join(a.out, 'Game.agf'), 'w', encoding='cp1251', newline='\r\n').write(agf.replace('\r\n', '\n'))
    shutil.copy(a.script, os.path.join(a.out, 'GlobalScript.asc'))
    open(os.path.join(a.out, 'room1.crm'), 'wb').write(crm.build(WIDTH, HEIGHT))
    open(os.path.join(a.out, 'room1.asc'), 'w').write('// room 1: everything is driven from GlobalScript\n')
    print('project written to', a.out)


if __name__ == '__main__':
    main()

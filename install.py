import argparse
import bz2
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import winreg
import zipfile

GAME = 'The Complex Expedition'
PROJECT = 'TheComplexExpedition'
BUILD = '23971430'
TV_HASH = 'bb6fc74ee3fb9f883508bd4dbc86a6cbb58c636dbfa02ea75d4ccc938631f7ce'
BASE_PAK = f'{PROJECT}-Windows.pak'
ARCHIVE = Path(__file__).with_name('patch-data.zip')
TOOLS = {
    'repak': (
        'https://github.com/trumank/repak/releases/download/v0.2.3/repak_cli-x86_64-pc-windows-msvc.zip',
        '6720d602144d75df477a99d5bedb6ea780997546afc335901d4937cafeaa73fa',
    ),
    'retoc': (
        'https://github.com/trumank/retoc/releases/download/v0.1.5/retoc_cli-x86_64-pc-windows-msvc.zip',
        'cc036b06ad3bdcf7003690b00d82719980c374e48a95bf0654f9959148d263aa',
    ),
}
EXISTING_MOD = ('ComplexExpedition_zhCN_P.pak',) + tuple(
    f'{PROJECT}_zhCN_{kind}_P.{ext}' for kind in ('Voices','Signs') for ext in ('pak','ucas','utoc')
)
STATE = f'{PROJECT}/ZhCNBackup/installed.json'
MOVIE = f'{PROJECT}/Content/Movies/TVscene2.mp4'
BACKUP = f'{PROJECT}/ZhCNBackup/TVscene2.original.mp4'


def digest(path):
    with Path(path).open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest() if hasattr(hashlib, 'file_digest') else hash_stream(file)


def hash_stream(file):
    value=hashlib.sha256()
    for block in iter(lambda: file.read(1024*1024), b''):
        value.update(block)
    return value.hexdigest()


def run(*command, cwd=None):
    subprocess.run([str(arg) for arg in command], cwd=cwd, check=True)


def check_closed():
    active=subprocess.check_output(['tasklist','/FO','CSV','/NH'])
    if f'{PROJECT}-Win64-Shipping.exe'.lower().encode('ascii') in active.lower():
        raise RuntimeError('请先退出游戏。')


def find_game():
    steam=None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam') as key:
            steam=Path(winreg.QueryValueEx(key,'SteamPath')[0])
    except OSError:
        pass
    candidates=[Path.cwd(),Path(__file__).parent]
    if steam:
        libraries=[steam]
        vdf=steam/'steamapps/libraryfolders.vdf'
        if vdf.exists():
            matches=re.findall(r'"path"\s+"([^"]+)"',vdf.read_text(encoding='utf-8-sig'))
            libraries.extend(Path(path.replace('\\'*2,'\\')) for path in matches)
        candidates.extend(base/'steamapps/common'/GAME for base in libraries)
    return next((p for p in candidates if (p/PROJECT/'Content/Paks'/BASE_PAK).is_file()),None)


def get_tool(name,directory):
    url,sha=TOOLS[name]
    archive=directory/f'{name}.zip'
    print(f'下载 {name} ……',flush=True)
    req=urllib.request.Request(url,headers={'User-Agent':'The-Complex-Expedition-zh-CN'})
    with urllib.request.urlopen(req,timeout=70) as response, archive.open('wb') as file:
        shutil.copyfileobj(response,file)
    if digest(archive)!=sha:
        raise RuntimeError(f'{name} 的下载文件校验失败。')
    exe=directory/f'{name}.exe'
    with zipfile.ZipFile(archive) as z:
        exe.write_bytes(z.read(exe.name))
    return exe


def find_ffmpeg(path):
    if path:
        return Path(path).resolve()
    executable=shutil.which('ffmpeg')
    if executable:
        return Path(executable)
    try:
        import imageio_ffmpeg
        return Path(imageio_ffmpeg.get_ffmpeg_exe())
    except (ImportError,RuntimeError):
        raise RuntimeError('请安装带 libass 和 libx264 的 FFmpeg，或加 --no-tv 只安装界面、剧情字幕与标牌。') from None


def from_signed_magnitude(data,offset):
    value=struct.unpack_from('<Q',data,offset)[0]
    lo=value & ((1<<63)-1)
    return -lo if value>>63 else lo


def apply_delta(old,delta):
    if delta[:8]!=b'BSDIFF40':
        raise ValueError('未知的差分文件格式。')
    n,m,size=[from_signed_magnitude(delta,i) for i in (8,16,24)]
    if min(n,m,size)<0 or n+m+32>len(delta):
        raise ValueError('差分文件大小无效。')
    control=bz2.decompress(delta[32:32+n])
    diffs=bz2.decompress(delta[32+n:32+n+m])
    extra=bz2.decompress(delta[32+n+m:])
    old_at=diff_at=extra_at=0
    output=bytearray()
    for offset in range(0,len(control),24):
        add,copy,seek=[from_signed_magnitude(control,offset+i) for i in (0,8,16)]
        if min(add,copy)<0 or len(output)+add+copy>size:
            raise ValueError('差分文件指令无效。')
        difference=diffs[diff_at:diff_at+add]
        remainder=extra[extra_at:extra_at+copy]
        if len(difference)!=add or len(remainder)!=copy:
            raise ValueError('差分文件不完整。')
        if 0<=old_at and old_at+add<=len(old):
            output.extend((a+b)&255 for a,b in zip(old[old_at:old_at+add],difference))
        else:
            output.extend((v+(old[i] if 0<=i<len(old) else 0))&255
                          for i,v in enumerate(difference,old_at))
        output.extend(remainder)
        old_at+=add+seek
        diff_at+=add
        extra_at+=copy
    if len(output)!=size:
        raise ValueError('差分结果长度错误。')
    return bytes(output)


def place_group(package,plans,sources,work):
    for plan in plans:
        name=Path(plan['path'])
        group=plan['group']
        source=sources[group]/name
        data=source.read_bytes()
        if hashlib.sha256(data).hexdigest()!=plan['original']:
            raise RuntimeError(f'Steam 原版文件与支持版本不符：{name.as_posix()}')
        if plan['delta']:
            data=apply_delta(data,package.read(plan['delta']))
        if hashlib.sha256(data).hexdigest()!=plan['output']:
            raise RuntimeError(f'生成文件校验失败：{name.as_posix()}')
        output=work/group/name
        output.parent.mkdir(parents=True,exist_ok=True)
        output.write_bytes(data)


def load_state(root):
    state=root/STATE
    return json.loads(state.read_text(encoding='utf8')) if state.exists() else {}


def commit_changes(root,work,items):
    previous=work/'rollback'
    previous.mkdir()
    undo=[]
    try:
        for index,(source,destination) in enumerate(items):
            current=root/destination
            current.parent.mkdir(parents=True,exist_ok=True)
            old=previous/str(index) if current.exists() else None
            if old:
                os.replace(current,old)
            undo.append((current,old))
            if source is not None:
                os.replace(source,current)
    except OSError:
        for current,old in reversed(undo):
            if old:
                os.replace(old,current)
            else:
                current.unlink(missing_ok=True)
        raise


def install(root,work,options):
    base=root/PROJECT/'Content/Paks'
    if not (base/BASE_PAK).is_file():
        raise RuntimeError('选中的路径不是游戏安装目录。')
    if not ARCHIVE.is_file():
        raise RuntimeError('缺少补丁数据。请从 GitHub Releases 下载并完整解压发行版 ZIP。')
    ffmpeg=None if options.no_tv else find_ffmpeg(options.ffmpeg)
    state=load_state(root)
    stock_movie=None
    if not options.no_tv:
        for path in [root/BACKUP,root/MOVIE]:
            if path.is_file() and digest(path)==TV_HASH:
                stock_movie=path
                break
        if stock_movie is None:
            raise RuntimeError('找不到原版电视录像。请用 Steam 验证游戏文件，或加 --no-tv 跳过电视字幕。')

    repak=get_tool('repak',work)
    retoc=get_tool('retoc',work)
    originals=work/'original-containers'
    originals.mkdir()
    for name in [f'{PROJECT}-Windows.utoc',f'{PROJECT}-Windows.ucas','global.utoc','global.ucas']:
        try:
            os.link(base/name,originals/name)
        except OSError:
            shutil.copy2(base/name,originals/name)

    folder=work/'built'
    folder.mkdir()
    with zipfile.ZipFile(ARCHIVE) as package:
        plans=json.loads(package.read('manifest.json'))
        wanted=sorted({f"/{Path(p['path']).stem}." for p in plans if p['group']!='fonts'})
        filters=[value for stem in wanted for value in ('-f',stem)]
        collect=work/'legacy'
        print('从 Steam 原版资源读取配音和标牌……',flush=True)
        run(retoc,'to-legacy',originals,collect,'--no-shaders','--no-script-objects',*filters)
        stock_fonts=work/'stock-fonts'
        fonts=[p['path'] for p in plans if p['group']=='fonts']
        donor='Engine/Content/Slate/Fonts/DroidSansFallback.ttf'
        includes=[value for name in [*fonts,donor] for value in ('-i',name)]
        run(repak,'unpack','-o',stock_fonts,*includes,base/BASE_PAK)
        place_group(package,plans,{'fonts':stock_fonts,'signs':collect,'voices':collect},work)
        for name in package.namelist():
            if name.startswith('static/'):
                to=work/'fonts'/name.removeprefix('static/')
                to.parent.mkdir(parents=True,exist_ok=True)
                to.write_bytes(package.read(name))
        for group,kind in [('voices','Voices'),('signs','Signs')]:
            toc=folder/f'{PROJECT}_zhCN_{kind}_P.utoc'
            run(retoc,'to-zen','--version','UE5_2',work/group,toc)
            run(retoc,'verify',toc)
        run(repak,'pack','--version','V11',work/'fonts',folder/EXISTING_MOD[0])
        if not options.no_tv:
            print('生成带中文字幕的电视录像，音频直接保留……',flush=True)
            (work/'TVscene2.ass').write_bytes(package.read('TVscene2.ass'))
            fontdir=work/'tv-font'
            fontdir.mkdir()
            shutil.copy2(stock_fonts/donor,fontdir)
            run(ffmpeg,'-hide_banner','-nostdin','-loglevel','error','-y','-i',stock_movie,
                '-map','0:v:0','-map','0:a:0','-vf','ass=TVscene2.ass:fontsdir=tv-font',
                '-c:v','libx264','-profile:v','main','-level:v','3.1','-preset','fast',
                '-crf','17','-pix_fmt','yuv420p','-video_track_timescale','15360',
                '-c:a','copy','-movflags','+faststart',folder/'TVscene2.mp4',cwd=work)

    game_paks=f'{PROJECT}/Content/Paks/'
    items=[(folder/name,game_paks+name) for name in EXISTING_MOD]
    if not options.no_tv:
        if not (root/BACKUP).exists():
            copy=work/'original-tv.mp4'
            shutil.copy2(stock_movie,copy)
            items.insert(0,(copy,BACKUP))
        items.append((folder/'TVscene2.mp4',MOVIE))
    files={relative:digest(item) for item,relative in items if relative!=BACKUP}
    if options.no_tv and MOVIE in state:
        files[MOVIE]=state[MOVIE]
    metadata=work/'installed.json'
    metadata.write_text(json.dumps(files,indent=2),encoding='utf8')
    check_closed()
    commit_changes(root,work,[*items,(metadata,STATE)])
    print('安装完成。现在可以从 Steam 正常启动。')


def uninstall(root,work):
    files=load_state(root)
    if not files:
        raise RuntimeError('没有找到由此安装器记录的补丁。')
    removals=[]
    for relative,expected in files.items():
        permitted={f'{PROJECT}/Content/Paks/{name}' for name in EXISTING_MOD}|{MOVIE}
        if relative not in permitted:
            raise RuntimeError('安装记录中有未知路径。')
        path=root/relative
        if not path.exists() or digest(path)!=expected:
            continue
        replacement=None
        if relative==MOVIE:
            backup=root/BACKUP
            if not backup.is_file() or digest(backup)!=TV_HASH:
                raise RuntimeError('原版录像备份校验失败。')
            replacement=work/'restore-tv.mp4'
            shutil.copy2(backup,replacement)
        removals.append((replacement,relative))
    commit_changes(root,work,[*removals,(None,STATE)])
    print('已卸载与安装记录匹配的汉化文件。')


def main():
    parser=argparse.ArgumentParser(description=f'{GAME} 简体中文，Steam Build {BUILD}')
    parser.add_argument('game',nargs='?',type=Path)
    parser.add_argument('--no-tv',action='store_true')
    parser.add_argument('--ffmpeg',type=Path)
    parser.add_argument('--uninstall',action='store_true')
    args=parser.parse_args()
    root=args.game or find_game()
    if not root:
        typed=input('未找到 Steam 安装。请粘贴游戏安装目录：').strip().strip('"')
        root=Path(typed)
    root=root.resolve()
    value=str(root)
    if not value.startswith('\\\\?\\'):
        root=Path('\\\\?\\UNC\\'+value[2:] if value.startswith('\\\\') else '\\\\?\\'+value)
    if not (root/PROJECT/'Content/Paks'/BASE_PAK).is_file():
        raise RuntimeError('选中的路径不是游戏安装目录。')
    check_closed()
    with tempfile.TemporaryDirectory(prefix='.zh-',dir=root,ignore_cleanup_errors=True) as scratch:
        if args.uninstall:
            uninstall(root,Path(scratch))
        else:
            install(root,Path(scratch),args)
    if Path(scratch).exists():
        print(f'临时目录仍被占用：{scratch}',file=sys.stderr)


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError,zipfile.BadZipFile) as error:
        print(f'操作失败：{error}',file=sys.stderr)
        sys.exit(1)

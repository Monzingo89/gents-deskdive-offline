"""Create source setup ZIPs from tracked files; never include local weights or runtime."""
import subprocess
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parent
files = subprocess.check_output(["git","-C",str(root),"ls-files","-z"]).decode().split("\0")
launch = {"mac":"Start-Gents-Mac.command","windows":"Start-Gents-Windows.ps1","linux":"Start-Gents-Linux.sh"}
out=root/"dist";out.mkdir(exist_ok=True)
for osname, launcher in launch.items():
    archive=out/f"gents-offline-studio-{osname}-source.zip"
    with ZipFile(archive,"w",compression=ZIP_DEFLATED,compresslevel=6) as zipped:
        for name in files:
            if not name or (name.startswith("Start-Gents-") and name!=launcher):
                continue
            f=root/name
            if f.is_symlink() or not f.is_file() or f.stat().st_size>25*1024*1024:
                raise ValueError("Unexpected package file: "+name)
            zipped.write(f,"Gents-Offline-Studio/"+name)
        zipped.writestr("Gents-Offline-Studio/PACKAGE-PLATFORM.txt",
                       f"{osname} source/setup distribution, not native installer. See README.\n")
    with ZipFile(archive) as z:
        assert z.testzip() is None and f"Gents-Offline-Studio/{launcher}" in z.namelist()
    print(archive.name,archive.stat().st_size)

# -*- mode: python ; coding: utf-8 -*-
# macOS build of Harmonia (step 5 of MAC_PORT_PLAN.md). Run from the repository root:
#   python -m PyInstaller --noconfirm --clean Harmonia-mac.spec
# Harmonia.spec is the Windows one and is rewritten by Build_Portable_Exe.bat.
from pathlib import Path
import shutil
import sys

from PyInstaller.utils.hooks import collect_all

root = Path(SPECPATH)
sys.path.insert(0, str(root))
from app.assets import ensure_runtime_manifest, generate_emblem_ico  # noqa: E402

pack = root / "assets" / "mythic_pack"
ensure_runtime_manifest(pack)
generate_emblem_ico(pack)

# the same read-only files Build_Portable_Exe.bat stages
stage = root / "build" / "_mac_assets"
shutil.rmtree(stage, ignore_errors=True)
(stage / "mythic_pack").mkdir(parents=True)
for name in ("default_bg.png", "harmonia.ico", "harmonia_logo.png"):
    shutil.copy2(root / "assets" / name, stage / name)
names = ["harmonia_emblem", "harmonia_emblem_alpha"]
for chip in ("1_ismenia", "2_sparti", "3_concord", "4_amphisbaena", "5_elysium"):
    names += [f"icon_stage_{chip}", f"icon_stage_{chip}_alpha"]
for name in [f"{n}.png" for n in names] + ["harmonia.ico", "runtime_manifest.json", "manifest.json"]:
    if (pack / name).is_file():
        shutil.copy2(pack / name, stage / "mythic_pack" / name)

datas = [(str(stage), "assets")]
binaries = []
hiddenimports = ["_cffi_backend"]
for package in ("cffi", "miniaudio", "tinytag"):
    collected = collect_all(package)
    datas += collected[0]
    binaries += collected[1]
    hiddenimports += collected[2]

a = Analysis(
    [str(root / "app" / "main.py")],
    pathex=[str(root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Harmonia",
    console=False,
    upx=False,
    icon=[str(pack / "harmonia.ico")],  # PyInstaller converts it on a Mac, using Pillow
)
coll = COLLECT(exe, a.binaries, a.datas, name="Harmonia", upx=False)
if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Harmonia.app",
        icon=str(pack / "harmonia.ico"),
        bundle_identifier="com.talariaspark.harmonia",
        info_plist={
            "NSMicrophoneUsageDescription": "Harmonia draws visuals from the audio input you choose.",
            "NSHighResolutionCapable": True,
        },
    )

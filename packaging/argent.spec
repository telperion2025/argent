# Builds Argent.app: pyinstaller packaging/argent.spec
from pathlib import Path
import re

ROOT = Path(SPECPATH).parent
VERSION = re.search(r'__version__ = "(.+)"',
                    (ROOT / "argent" / "__init__.py").read_text()).group(1)

a = Analysis(
    [str(ROOT / "packaging" / "launch.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "manuals"), "manuals"),
           (str(ROOT / "screenshots"), "screenshots"),
           (str(ROOT / "LICENSE"), ".")],
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="Argent", console=False,
          icon=str(ROOT / "packaging" / "icon.png"))
coll = COLLECT(exe, a.binaries, a.datas, name="Argent")
app = BUNDLE(
    coll,
    name="Argent.app",
    icon=str(ROOT / "packaging" / "icon.png"),
    bundle_identifier="io.github.telperion2025.argent",
    version=VERSION,
    info_plist={
        "LSMinimumSystemVersion": "12.0",
        "NSHighResolutionCapable": True,
        "LSApplicationCategoryType": "public.app-category.finance",
        "NSHumanReadableCopyright": "MIT License",
        # Argent files open with a double-click
        "UTExportedTypeDeclarations": [{
            "UTTypeIdentifier": "io.github.telperion2025.argent.money",
            "UTTypeDescription": "Argent file",
            "UTTypeConformsTo": ["public.data"],
            "UTTypeTagSpecification": {"public.filename-extension": ["money"]},
        }],
        "CFBundleDocumentTypes": [{
            "CFBundleTypeName": "Argent file",
            "CFBundleTypeRole": "Editor",
            "LSHandlerRank": "Owner",
            "LSItemContentTypes": ["io.github.telperion2025.argent.money"],
        }],
    },
)

# PyInstaller build spec for Javad & Amir for Windows (x64)
# Build on Windows:
#   pyinstaller --noconfirm packaging/javad-and-amir-windows.spec

block_cipher = None

a = Analysis(
    ["../windows/app.py"],
    pathex=[".."],
    binaries=[],
    datas=[
        ("../assets/javad-and-amir.ico", "assets"),
        ("../assets/javad-and-amir.svg", "assets"),
        ("../supabase/migrations", "supabase/migrations"),
    ],
    hiddenimports=[
        "keyring.backends.Windows",
        "sqlite3",
        "psutil",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["gi", "cairo"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="JavadAndAmir",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    icon="../assets/javad-and-amir.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="JavadAndAmir",
)

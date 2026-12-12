# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['desktop_launcher.py'],
    pathex=['core', '.'],
    binaries=[],
    datas=[('clients/web_ui/dist', 'web_dist'), ('products', 'products')],
    hiddenimports=['parsa_core', 'parsa_core.app', 'parsa_core.copilot', 'parsa_core.copilot.engine', 'products.pack_fire_smoke', 'products.pack_fire_smoke.pack', 'products.pack_fire_smoke.detector', 'products.pack_fire_smoke.physics', 'products.pack_fire_smoke.zones', 'products.pack_fire_smoke.blackbox', 'products.pack_fire_smoke.simulator', 'products.pack_fire_smoke.alerts', 'uvicorn.logging', 'uvicorn.loops.auto', 'uvicorn.protocols.http.auto', 'uvicorn.lifespan.on'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='PARSA_AI',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets/parsa_fire.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='PARSA_AI',
)

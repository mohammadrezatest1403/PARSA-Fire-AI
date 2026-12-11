# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['desktop_launcher.py'],
    pathex=['core', '.'],
    binaries=[],
    datas=[('clients/web_ui/dist', 'web_dist'), ('products', 'products')],
    hiddenimports=['parsa_core', 'parsa_core.app', 'products.pack_vision_qa', 'products.pack_vision_qa.pack', 'products.pack_vision_qa.annotator', 'products.pack_vision_qa.yolo_onnx', 'products.pack_vision_qa.labels_fa', 'uvicorn.logging', 'uvicorn.loops.auto', 'uvicorn.protocols.http.auto', 'uvicorn.lifespan.on'],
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

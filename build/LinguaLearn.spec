# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['E:/traeproject/LinguaLearn/app.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('E:/traeproject/LinguaLearn/templates', 'templates'),
        ('E:/traeproject/LinguaLearn/static', 'static'),
        ('E:/traeproject/LinguaLearn/data/wordlists', 'data/wordlists'),
    ],
    hiddenimports=[
        'data.listening_materials', 'data.reading_passages', 'data.writing_topics',
        'data.listening_resources', 'data.import_wordlists',
        'data.listening_pack1', 'data.listening_pack2', 'data.listening_pack3', 'data.listening_pack4',
        'data.reading_pack1', 'data.reading_pack2', 'data.reading_pack3', 'data.reading_pack4',
        'data.writing_pack1', 'data.writing_pack2', 'data.writing_pack3', 'data.writing_pack4',
        'services.grammar', 'services.ai_writer', 'services.ai_tutor', 'services.ai_runtime',
        'services.secure_store', 'services.ai_explain', 'services.ai_coach',
        'services.ai_content', 'services.fsrs', 'services.word_definition',
        'services.tts', 'services.report',
        'edge_tts', 'aiohttp', 'certifi',
        'webview', 'webview.platforms.winforms', 'webview.platforms.edgechromium',
        'clr', 'clr_loader',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PIL', 'numpy', 'tkinter', 'pytest', 'matplotlib', 'pygame'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='LinguaLearn',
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
    icon=['E:/traeproject/LinguaLearn/static/icons/app.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='LinguaLearn',
)

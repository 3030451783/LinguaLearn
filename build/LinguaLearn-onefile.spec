# -*- mode: python ; coding: utf-8 -*-

# 单文件打包：输出 release\LinguaLearn.exe，双击即可运行
# 听力音频（static/audio，约 66MB）不打进 exe，改为运行时从同级 audio 目录读取，
# 构建时由 build\package.ps1 复制到 release\audio。
import os

_BASE = 'E:/traeproject/LinguaLearn'
_STATIC = os.path.join(_BASE, 'static')
_AUDIO_ROOT = os.path.join(_STATIC, 'audio')

_static_files = []
for _root, _dirs, _files in os.walk(_STATIC):
    _dirs[:] = [d for d in _dirs if os.path.join(_root, d) != _AUDIO_ROOT]
    for _f in _files:
        _src = os.path.join(_root, _f)
        _rel = os.path.relpath(_src, _STATIC)
        _static_files.append((_src, os.path.dirname(os.path.join('static', _rel))))

a = Analysis(
    ['E:/traeproject/LinguaLearn/app.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('E:/traeproject/LinguaLearn/templates', 'templates'),
        *_static_files,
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
    a.binaries,
    a.datas,
    [],
    name='LinguaLearn',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['E:/traeproject/LinguaLearn/static/icons/app.ico'],
)

a = Analysis(["flipper.py"], pathex=[], binaries=[], datas=[("config.example.json", "."), ("captures", "captures"), ("scripts", "scripts")], hiddenimports=["serial", "serial.tools.list_ports"], hookspath=[], runtime_hooks=[], excludes=[], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="killsis-flipper", debug=False, strip=False, upx=True, console=True)

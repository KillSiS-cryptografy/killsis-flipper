@echo off
python -m pip install --upgrade pyinstaller pyserial
python -m PyInstaller --noconfirm killsis-flipper.spec
copy /Y config.example.json dist\config.json
xcopy /E /I /Y captures dist\captures
xcopy /E /I /Y scripts dist\scripts
echo Done: dist\killsis-flipper.exe

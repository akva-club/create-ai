@echo off
rem Starts ComfyUI with LTX-Video and the video worker. Close both windows to stop.
setlocal
if "%COMFYUI_HOME%"=="" set COMFYUI_HOME=H:\LTX-Video-ComfyUI\ComfyUI_windows_portable
start "ComfyUI" /D "%COMFYUI_HOME%" "%COMFYUI_HOME%\python_embeded\python.exe" -s ComfyUI\main.py --windows-standalone-build --listen 127.0.0.1 --port 8188 --disable-auto-launch
"%COMFYUI_HOME%\python_embeded\python.exe" -I "%~dp0worker.py"

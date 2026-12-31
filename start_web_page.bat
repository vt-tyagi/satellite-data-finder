@echo off
rem Starts the satellite data finder page. Close this window to stop it.
cd /d "%~dp0"
rem open the browser after 5 seconds, when the page is ready
start "" /min cmd /c "timeout /t 5 /nobreak >nul & start http://localhost:8501"
set my_python=python
if exist ..\.venv\Scripts\python.exe set my_python=..\.venv\Scripts\python.exe
rem only this computer can open the page (address localhost)
%my_python% -m streamlit run web_page.py --server.port 8501 --server.address localhost
pause

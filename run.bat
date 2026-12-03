@echo off
setlocal
cd /d "%~dp0"

if not exist "venv\Scripts\activate.bat" (
    echo [ERROR] venv not found. Create it first:
    echo   python -m venv venv
    echo   venv\Scripts\activate
    echo   pip install -r requirements.txt
    pause
    exit /b 1
)
call "venv\Scripts\activate.bat"

:menu
echo.
echo ======== Instagram Downloader ========
echo  1. Everything (posts + stories + highlights)
echo  2. Posts only
echo  3. Stories + highlights only
echo  4. Single post (URL)
echo  0. Exit
echo ======================================
set "choice="
set /p "choice=Enter a number (Enter = 1): "
if "%choice%"=="" set "choice=1"
if "%choice%"=="1" goto all
if "%choice%"=="2" goto posts
if "%choice%"=="3" goto stories
if "%choice%"=="4" goto single
if "%choice%"=="0" goto end
echo Invalid choice.
goto menu

:all
set "acct="
set /p "acct=Account name or profile URL: "
if "%acct%"=="" goto menu
python download_user.py "%acct%"
if errorlevel 1 goto done
python download_stories.py "%acct%"
goto done

:posts
set "acct="
set /p "acct=Account name or profile URL: "
if "%acct%"=="" goto menu
python download_user.py "%acct%"
goto done

:stories
set "acct="
set /p "acct=Account name or profile URL: "
if "%acct%"=="" goto menu
python download_stories.py "%acct%"
goto done

:single
set "url="
set /p "url=Post URL: "
if "%url%"=="" goto menu
python download_post.py "%url%"
goto done

:done
echo.
pause
goto menu

:end
endlocal

@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
set "PATH=%CD%\.tools;%PATH%"

echo [1/3] 准备 Python 环境…
where.exe uv.exe >nul 2>&1
if errorlevel 1 (
    call :download uv.whl https://files.pythonhosted.org/packages/b2/00/73abae6cafcdb868d42b2c71bf12c9c2eb06a8d229a09569760c41b7948d/uv-0.13.0-py3-none-win_amd64.whl 0367b4e0ae4dcef32da4aa2ad2f3853b6ad81d50c187abe50d343d892b8fea21 || goto failed
    tar.exe -xf .tools\uv.whl -C .tools --strip-components 2 uv-0.13.0.data/scripts/uv.exe || goto failed
    del .tools\uv.whl
)
uv.exe sync --directory backend --frozen --python 3.11 || goto failed

echo [2/3] 检查前端页面…
if exist "frontend\dist\index.html" goto launch
node.exe -e "const [m,n]=process.versions.node.split('.').map(Number); process.exit(m>22 || (m===22 && n>=13) ? 0 : 1)" >nul 2>&1
if errorlevel 1 (
    call :download node.zip https://nodejs.org/dist/v24.24.0/node-v24.24.0-win-x64.zip 97cde0e6f2bfc44422cdb37ea507ca06f257b8bd70852ee532d44684e46561fc || goto failed
    tar.exe -xf .tools\node.zip -C .tools --strip-components 1 node-v24.24.0-win-x64/node.exe || goto failed
    del .tools\node.zip
)
set "pnpm=call pnpm"
call pnpm --version 2>nul | findstr.exe /b /l "11." >nul
if errorlevel 1 (
    call :download pnpm.tgz https://registry.npmjs.org/pnpm/-/pnpm-11.25.0.tgz 33dd0748f27e7916c4f1c8b6943461983e3453b06bbda6312a6280130b4881e5 || goto failed
    tar.exe -xf .tools\pnpm.tgz -C .tools || goto failed
    del .tools\pnpm.tgz
    set "pnpm=node.exe .tools\package\bin\pnpm.mjs"
)
%pnpm% --dir frontend install --frozen-lockfile || goto failed
%pnpm% --dir frontend build || goto failed

:launch
echo [3/3] 正在打开星盘研选…
"backend\.venv\Scripts\python.exe" backend\launch.py %* || goto failed
popd
exit /b 0

:download
if not exist .tools mkdir .tools
if exist ".tools\%~1" (
    call :verify %~1 %~3
    if not errorlevel 1 exit /b 0
)
echo 正在下载 %~1，首次启动需要联网，请稍候…
curl.exe --fail --location --retry 2 --connect-timeout 30 --progress-bar --output ".tools\%~1" "%~2" || exit /b 1
call :verify %~1 %~3
if errorlevel 1 (
    echo %~1 校验失败，已停止安装。
    exit /b 1
)
exit /b 0

:verify
certutil.exe -hashfile ".tools\%~1" SHA256 | findstr.exe /i /x /l "%~2" >nul
exit /b %errorlevel%

:failed
echo 启动失败。请查看上方错误和 README.md 中的常见问题。
popd
pause
exit /b 1

@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo  推送 aba-sqp-analyzer 到 GitHub
echo  仓库: https://github.com/John-Z-jt/aba-sqp-analyzer
echo ============================================
echo.

REM 首次运行会弹 GitHub 登录窗口，用浏览器登录即可（需输入一次认证）
git remote remove origin 2>nul
git remote add origin https://github.com/John-Z-jt/aba-sqp-analyzer.git

echo 正在推送...
git -c http.version=HTTP/1.1 push -u origin main

echo.
if %errorlevel% equ 0 (
    echo 推送成功！
    echo 下一步：打开 https://github.com/John-Z-jt/aba-sqp-analyzer
    echo 仓库默认是私有的，去 Settings 改为 Public（如果需要公开）
) else (
    echo 推送失败。常见原因：
    echo   1. 网络无法访问 GitHub（需要代理/VPN）
    echo   2. GitHub 上还没有这个仓库——先去 github.com/new 建一个空仓库
    echo      名称填 aba-sqp-analyzer，不要勾选 README/license（保持空）
    echo   3. 认证失败——重新运行，确保浏览器登录的是 John-Z-jt 账号
)

echo.
pause

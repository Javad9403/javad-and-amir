# Windows Installation Guide (Javad & Amir for Windows)

## Status
The Windows Edition (`windows/app.py`, PySide6/Qt6), multi-size icon (`assets/javad-and-amir.ico`), PyInstaller spec (`packaging/javad-and-amir-windows.spec`), Inno Setup installer (`packaging/javad-and-amir.iss`), and automated GitHub Actions build workflow (`.github/workflows/build-windows.yml`) are **prepared in this repository**.

> Note: Windows builds and runtime tests have **not** been executed from this Debian Linux host. Run the GitHub Actions workflow on `windows-latest` (or build on a Windows 10/11 x64 PC) to produce and verify the final installer and portable zip.

## Option A — Download Automated Build (Recommended for Amir)
1. Push this repository to GitHub and trigger **Actions → Build Windows Edition (Javad & Amir)**.
2. Download the `Javad-and-Amir-Windows-x64` artifact containing:
   - `JavadAndAmir-Setup-v2.0.0-x64.exe` (installer)
   - `JavadAndAmir-Portable-v2.0.0-x64.zip` (portable edition)
3. Run the installer (per-user install, no admin required) and launch **Javad & Amir**.

## Option B — Run from Source on Windows 10/11
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-windows.txt
python windows/app.py
```

## First-Run Setup for Amir
1. Install [Git](https://git-scm.com/download/win) and [GitHub CLI](https://cli.github.com/), then run `gh auth login`.
2. Open **Settings → General & Sync** and enter the shared Supabase Project URL and public `anon` key.
3. All data is stored independently in `%LOCALAPPDATA%\javad-command-center\`. Amir's app does **not** depend on Javad's Linux PC being online.

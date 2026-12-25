# Build & Release Documentation

## Linux Release
No compilation step is required on Debian 12 GNOME:
```bash
./scripts/install.sh
```

## Windows Release (Automated CI)
[`.github/workflows/build-windows.yml`](../.github/workflows/build-windows.yml) runs on `windows-latest`:
1. Installs Python 3.11 + `requirements-windows.txt`.
2. Runs `py_compile windows/app.py` and `unittest tests/test_v2.py`.
3. Builds portable bundle via `pyinstaller --noconfirm packaging/javad-and-amir-windows.spec`.
4. Packages `dist/JavadAndAmir-Portable-v2.0.0-x64.zip`.
5. Builds installer `dist/JavadAndAmir-Setup-v2.0.0-x64.exe` with Inno Setup (`packaging/javad-and-amir.iss`).
6. Uploads both artifacts as `Javad-and-Amir-Windows-x64`.

## Release Checklist
- Verify `tests/` passes on Linux and Windows CI.
- Verify no credentials or `.env` files are tracked in Git.
- Verify `supabase/migrations/001_ja_workspace.sql` matches `jcc/supabase_client.py`.

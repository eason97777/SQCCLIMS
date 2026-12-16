# SQCCLIMS Packaging Notes

## Source Release

Run the frontend build, then use `python scripts/release.py check` to test a disposable staged bundle. On Windows, `packaging/build-source-release.ps1 -ReleaseRoot <empty-directory>` prepares a fresh source folder. It refuses an occupied destination and includes the backend app package. Do not use the live installation as a staging folder.

For the two versioned Windows installers, follow the [candidate and release checklist](installer/README_INSTALLER.md). The old standalone EXE route below is a separate local tool and does not create a reviewed installer release.

## EXE Release

Install build dependencies on the build computer:

```powershell
cd D:\BaiduSyncdisk\Code\SQCCLIMS
python -m pip install -r requirements.txt
```

Build:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File packaging\build-exe.ps1
```

This copies the executable runtime package to:

```text
F:\soft\SQCCLIMS
```

## Runtime Data

Business data is stored outside the app package:

```text
F:\soft\SQCCLIMSData
```

Do not overwrite this directory during updates.

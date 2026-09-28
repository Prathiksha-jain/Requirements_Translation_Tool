# Complete Windows transfer package

This archive includes the complete project snapshot: application, tests, docs,
Qwen and MADLAD model files, bundled Python 3.11, installed runtime and build
packages, local build tools, datasets, and historical evaluation evidence.
It includes local_data, which is internal project material; transfer it only to
an approved internal computer/storage location.

## Start on the other computer

1. Use **64-bit Windows 10/11**, preferably with 32 GB RAM as on the original
   laptop. This is a CPU package; no GPU or model HTTP server is required.
2. Allow roughly **120 GB free space** if storing both ZIP and extracted files.
   Use NTFS or exFAT for transfer; FAT32 cannot hold a file this large.
3. Extract the entire ZIP to a short local path, for example `C:\IAST`.
   Do not run from inside the ZIP. Use a ZIP64-capable extractor.
4. In the extracted `Requirements_Translator` folder, double-click
   **START_IAST.cmd**. Keep its terminal window open.
5. Open **http://127.0.0.1:8000**. Choose languages, paste text, and click
   **Translate Locally**. First load and CPU translation can take a while.
6. Press Ctrl+C in the terminal to stop. TEST_IAST.cmd runs normal offline tests.

No pip installation, model download, cloud account, API key or internet connection
is needed for the included prototype runtime. The launcher explicitly uses the
bundled Python and installed runtime packages from this extracted folder, bypassing
old absolute paths in virtual-environment launchers. Do not use copied
`.venv\Scripts\python.exe`, activation scripts or pip launchers on the new system.
The copied build environments/tools are historical material, not guaranteed to be
relocatable build installations. The launcher is for the application runtime.

This bundle cannot run unchanged on macOS, Linux or Windows ARM. Native dependency
compatibility must still be checked on the destination CPU/Windows installation.
If a native DLL is missing, have IT check the x64 Microsoft Visual C++ runtime;
do not download arbitrary DLL files. No security-setting changes are required.

The local Qwen model and its provenance manifest must stay together. Do not change
model files. The application verifies them at load. If port 8000 is already in use,
stop the other instance or edit the launcher's port and use that port in the browser.
This prototype has no authentication: keep the supplied localhost binding.

## Scope and known limitations

All outputs require engineering review. Some structured Japanese/Hindi engineering
cases are safely rejected; successful token integrity is not semantic validation.
See docs/PROTOTYPE_ACCEPTANCE.md for actual tested outcomes. No document parsing,
OCR, final glossary, history or production deployment is included.

Existing historical files may mention paths from the original laptop; they are
retained unchanged as requested. There was no .env file at packaging time.
Model-cache file links are stored as ordinary files with their exact target
contents so Windows extraction does not require symbolic-link privileges. Original
link targets are recorded in the manifest; source links are not modified.
Manual prototype entries are not automatically persisted by the application.

## Integrity

TRANSFER_MANIFEST.json inside the archive lists every packaged file's size and
SHA-256. The companion .zip.sha256 file checks the whole ZIP after transfer:

```powershell
Get-FileHash .\IAST-Requirements-Translator-FULL-Windows-x64.zip -Algorithm SHA256
```

Compare that hash with the companion file before extraction. The packaging report
records the ZIP CRC validation and relocation smoke check. Transfer output files
themselves are excluded from their own archive to avoid recursive packaging.

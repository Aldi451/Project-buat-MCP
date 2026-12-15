# Changelog

## 2026-12-15

- Fixed the Windows `run.bat` launcher to use the project virtual environment instead of system Python.
- Added the `web` optional dependency group for Starlette and Uvicorn; the launcher installs it only when the console cannot be imported.
- Updated the Windows setup instructions to match the virtual-environment workflow.
- Validation: 4 targeted console tests passed; the local console returned HTTP 200.

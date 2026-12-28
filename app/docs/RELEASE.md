# ZONES release guide

## Candidate delivery

ZONES is built for Windows and MT4. Version 1.0.1 is an unpublished development candidate, not a stable claim. The old 1.0.0 GitHub prod release (April 24, 2026) points to commit d838863eee301ccfea8938865831dfb687037e78 and has a recorded SHA-256 checksum; this does not establish current source, code signing or functional acceptance. Do not republish or promote that installer.

Work on a feature branch and integrate into dev after review. Only the owner may promote reviewed and CI-passing code to master; release packaging must not deploy or publish packages/images automatically.

## Build on clean Windows

Use Python 3.12, Git LFS, and Inno Setup 6 for installer builds. Check out the exact reviewed commit, resolve LFS assets, and verify the checkout is clean. The build uses app/src/version.py as the sole release version; override must match.

```powershell
git lfs pull
python scripts/release_manifest.py check-assets
.\scripts\build_release.ps1
```

For a ZIP-only candidate (no installer), explicitly pass -SkipInstaller. The Windows Actions workflow **Verify Windows release candidate (no publish)** is manually dispatched; it builds candidate artifacts, never a GitHub release or PyPI publication. If Inno Setup is missing, a requested installer build fails. -SkipTests is for packaging troubleshooting only; its manifest records skipped tests and cannot be approved.

PyInstaller starts app/ZONES.py, installs runtime dependencies and bundles the required local logo/icon. The current source EA and its websocket include and ZigZag indicator are staged from app/MQL4. No tracked older EX4, application secrets, unknown bridge DLL or user preset is copied. MetaEditor compilation is part of acceptance, not claimed by the Python build.

## Files and provenance

Expected outputs (X.Y.Z is the source version):

- dist\ZONES-vX.Y.Z\app\ZONES\ZONES.exe plus its runtime
- dist\ZONES-vX.Y.Z\docs\ and dist\ZONES-vX.Y.Z\MQL4\
- dist\ZONES-vX.Y.Z\release-manifest.json (source commit, candidate status, staged file sizes and SHA-256)
- dist\ZONES-vX.Y.Z\installer\ZONES-Setup-X.Y.Z.exe when installer requested
- dist\ZONES-vX.Y.Z.zip
- dist\ZONES-vX.Y.Z-artifacts.json (exact archive and installer size/hash, source version and commit).

The manifests are generated from bytes on disk. They record candidate status, not automated approval, code-signature evidence, independent review or proof of successful trades. Verify artifact hashes again after signing; signing changes file bytes. If an installer is signed, regenerate staging manifest/archive and detached artifact hashes before the release review. Never edit a hash to make an unrelated artifact look valid.

## Acceptance before publication

- Required Python CI on exact release commit (Windows and Linux), no failed or skipped mandatory tests; dependency and secret review.
- Verify staging contents/manifest against the exact commit; scan installer and bundle for sensitive files and malware. Use a trusted Windows code-signing identity and verify Authenticode after signing.
- On a clean Windows machine, install and uninstall the package, run the launcher, check logs, loopback ports, GUI assets and retained data. Run the ZIP separately.
- Compile the current EA and indicator in MetaEditor. Attach to a demo account and verify read-only market data, exact symbol/account, controlled command acknowledgement, reconnect/restart recovery and broker-position reconciliation. No live funds in these release tests.
- Independently review security and applicable trading permissions. Clarify license/distribution rights: the repository contains multiple license documents, which are retained unchanged.

After explicit owner approval, publish immutable versioned assets and release notes; supply exact URLs, version, SHA-256 and byte size to the TradeAdviser download catalog. A matching candidate manifest is necessary but not sufficient. Catalog entries must be explicitly approved. Remove withdrawn versions from the catalog; never silently replace bytes at the same version URL.

The existing Dockerfile derives from a historical tag and has not passed current MT4 end-to-end review; it is not a supported customer installer or hosting target.

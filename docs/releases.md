# Release packaging

Build from an immutable Git commit and an inspected, committed frontend.
Installation scripts and launchers use the same hash-checked ZIP and release-slot
manager. They do not update from a moving branch head.

## Application ZIP

```sh
python -m tools.build_release --source-commit COMMIT --release-id RELEASE_ID \
  --frontend-sha256 ACCEPTED_FRONTEND_DIGEST --output dist/CatLabel-release.zip
```

The builder reads committed Git blobs, excluding dirty/untracked files. Its
allowlist includes the runtime source, bootstrap/probe helpers, bundled frontend,
licensing, README and public Markdown guides. Private plans and review evidence
are excluded even if present in the selected commit. It also writes a SHA-256 sidecar.

The frontend digest hashes sorted full `frontend/dist/` paths, a NUL separator,
each file's ASCII SHA-256 and a newline. Compare the exact files with the tested
build before accepting that digest. Preserve the accepted archive during release
publication.

## Windows launcher

`build_launcher.ps1 -ReleaseId RELEASE_ID -FrontendSha256 ACCEPTED_FRONTEND_DIGEST`
builds the selected ZIP, then packages it with the PyInstaller version locked in
`launcher-requirements.lock`. Build it on Windows.

## Linux AppImage

Use Linux x86_64 with Python 3.11, Git, GNU binutils and the `file` utility,
plus the pinned launcher requirements:

```sh
python -m pip install --require-hashes --requirement launcher-requirements.lock
python -m tools.build_appimage --source-commit COMMIT --release-id RELEASE_ID \
  --frontend-sha256 ACCEPTED_FRONTEND_DIGEST \
  --output dist/CatLabel-RELEASE_ID-x86_64.AppImage
```

The builder freezes the committed launcher into an AppDir, embeds the same verified
release ZIP and creates a type-2 AppImage. AppImage tool and runtime downloads have
separate pinned URLs, sizes and SHA-256 values in `tools/appimage_tool.json`;
`--runtime-file` prevents a moving latest-runtime download. `--cache-dir` selects a
build-tool cache. Supplied `--appimagetool` and `--runtime-file` paths must match the
same pins.

The AppImage stores runtime environments, releases and projects in a writable
user installation root. It is a bootstrap launcher rather than a full offline
runtime bundle. Build on an older supported Linux userland, and verify the frozen
launcher's shared-library requirements before advertising a compatibility floor.
Check both ordinary/FUSE launch and extract-and-run as appropriate to the host.

## Release assets workflow

The **Release assets** workflow on GitHub builds both launchers and tries them.
Dispatch it with the immutable commit, the release ID, the accepted frontend digest
and the SHA-256 of the application ZIP built locally. On Windows and Linux it

- builds the ZIP again and stops if it differs from the accepted one. The ZIP is
  stored without compression, so its bytes are the same on every system;
- builds the launcher, and on Linux compares `frontend/dist` with a fresh build;
- runs `python -m tools.rehearse_release`: a new installation with every default
  add-on, start and quit, then the published release, the update to the new one,
  the rollback and the update again.

It also runs the installation script with every add-on on macOS and Linux ARM64.
Download the two `release-assets` artifacts only after all jobs have passed.

Publish the launchers, the ZIP and their checksum sidecars, and no build logs,
private acceptance reports or diagnostic directories.

## Publication

Keep the application ZIP, Windows launcher and Linux AppImage tied to the same
commit, release ID and frontend digest. Publish their checksum sidecars and a
`SHA256SUMS` file alongside the binaries. The portable application ZIP contains
runtime files and public guides; GitHub's separate source archives contain the
full development tree.

Create the release against the inspected commit after native packaging checks
and the repository gates pass. Use direct links to each asset in the release
notes, and verify the downloaded public bytes against the accepted checksums.
Native installation checks do not establish Bluetooth or physical print behavior
on the runner's operating system.

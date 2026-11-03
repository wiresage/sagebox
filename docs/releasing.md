# Releasing

A release is a version tag. Pushing it builds the installers on Windows, macOS and Linux, checks each one by installing it and running the self-test, and publishes them to this repository's GitHub Releases. Nothing goes to PyPI or any other public registry.

## Cut a release

1. Make sure `master` is green: the CI run of its last commit passed on all three systems, and [PROGRESS.md](../PROGRESS.md) is current.
2. Pick the version. Conventional Commits say how big the change is: `fix` is a patch, `feat` a minor, a breaking change a major. A pre-release carries a suffix: `1.2.3-alpha.1`, `-beta.1`, `-rc.1`. The CI job "GitVersion" computes the version from the history and shows it in its summary.
3. Tag and push (the tag is the single source of the version):

```bash
git switch master && git pull
git tag -a v0.1.0-alpha.2 -m "SageBox 0.1.0-alpha.2"
git push origin v0.1.0-alpha.2
```

4. Watch the run: `gh run watch --repo wiresage/sagebox`. A tag with a suffix becomes a pre-release; a tag without one is a normal release.
5. Check the release page: four installers and `SHA256SUMS`. The notes are generated from the commits since the previous tag.

## What the workflow does

`.github/workflows/release.yml`:

1. **Version.** Reads the tag (or the `version` input of a manual run), checks its shape and writes the PEP 440 form (`0.1.0a1`) for the Python metadata.
2. **Installer, per system.** Stamps the version into `pyproject.toml` (so `sagebox --version` and the About page are right), installs the dependencies from the lock file, builds the web UI, bundles the skills, freezes the app with PyInstaller, runs the frozen self-test, builds the installer, then installs it and runs the self-test of the installed copy (Windows: silent install and uninstall; macOS: mount the dmg; Linux: `apt` for the `.deb`, and the AppImage).
3. **Publish** (tags only). Downloads the artifacts, writes `SHA256SUMS` and runs `gh release create`.

The version in `pyproject.toml` stays `0.0.0` in git; only the build stamps it.

## Other ways to run it

- **Manual run** (Actions tab, "Release", Run workflow, optional version): builds everything and keeps the installers as artifacts for 14 days. It never publishes.
- **Changes under `packaging/`** on `master` build the installers too, so a broken spec or script shows up before a release.

## Cost

The organization is on the GitHub Free plan: 2,000 minutes a month for private repositories, Windows counted twice and macOS ten times. A full run is roughly 200 billed minutes, so about ten a month. Making the repository public removes the limit. That is why the installers are not built on every push.

## When something goes wrong

- **One system failed.** Re-run only the failed job from the run page (`gh run rerun --failed <id>`). A queued macOS runner can take a while; waiting costs no minutes.
- **A bad release is out.** Delete it and the tag, fix, and tag again with the next number: `gh release delete v0.1.0-alpha.2 --cleanup-tag --yes`. Do not reuse a version that anyone may have downloaded.
- **The self-test fails in CI but not on your machine.** Run the Linux build in the container (`packaging/linux/rehearse.sh`, see [packaging.md](packaging.md)) or download the artifact of a manual run and run `sagebox-cli self-test` from it.
- **Signing.** Not set up yet; see [packaging.md](packaging.md).

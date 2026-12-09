# facet v0.8.3

Patch release:

- Add OpenSSF Scorecard workflow (#18) and OpenSSF Best Practices passing badge (#20)
- Harden supply chain with SHA-pinned GitHub Actions, frozen `uv.lock` and `package-lock.json` installs, keyless Cosign OIDC signing, build provenance attestations, and immutable draft-then-publish GitHub Releases (#19)
- Add Atheris fuzzing harness (`fuzz/fuzz_facet.py`) with corpus regression tests (`tests/test_fuzz_corpus.py`), `pip-audit` and `npm audit` CI checks, and `open3d` headless CI fixes (#19)
- Bump Atlas check pin to 1.28.0 (#17)

# Releasing

Publishing a GitHub release starts `release.yml`, which puts the package on PyPI. The
`pypi` environment has the maintainer as required reviewer, so the last job waits until
they approve it in the Actions tab.

## 🔄 What `release.yml` does

```mermaid
flowchart LR
  R[GitHub release published] --> C1{commit on main?}
  C1 -- no --> X[stop]
  C1 -- yes --> C2[ruff · mypy · pytest]
  C2 --> B1{tag = package version?}
  B1 -- no --> X
  B1 -- yes --> B2[build with pinned tools]
  B2 --> B3[check the package, install it, run it]
  B3 --> A[maintainer approves]
  A --> P[publish to PyPI]
```

| Job | Steps |
|---|---|
| `check` | the released commit must be on `main`; lint, types and tests on it |
| `build` | tag must be `v` + the package version; pinned build tools; check, install and run the wheel |
| `publish` | `pypi` environment (waits for approval), trusted publishing, action pinned by commit |

What is published on PyPI cannot be taken back or replaced.

## 🔧 One-time setup

1. **PyPI.** Under *Publishing*, add a trusted publisher for GitHub:

   | Field | Value |
   |---|---|
   | PyPI project name | `mobile-journeys` |
   | Owner | `msr2604` |
   | Repository name | `mobile-journeys` |
   | Workflow name | `release.yml` |
   | Environment name | `pypi` |

   No password or token is stored. PyPI trusts that workflow in this repository.
2. **The `pypi` environment.** Create it in the repository's *Settings → Environments*.
3. **Zenodo (optional).** Switch the repository on at <https://zenodo.org> to give each
   release a DOI. Only releases made afterwards are archived.

## 🚀 Each release

1. `make version V=0.2.2` writes the version in `src/journey/__init__.py`, `CITATION.cff`
   and the README's citation, and adds a `CHANGELOG.md` heading.
2. Fill in the changelog. Commit all of it in one commit, on `main`. A test fails when the
   version differs between files.
3. `make check`, then push.
4. On GitHub: *Releases → Draft a new release*, tag `v0.2.2`, publish.
5. With Zenodo on, put the new DOI in `CITATION.cff` and the README's citation. Until then,
   `make version` cites the all-versions DOI (10.5281/zenodo.24921515).

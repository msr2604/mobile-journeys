# Releasing

How a version of mobile-journeys gets out, and the one-time setup behind it. Most of it
is automatic; the steps marked **you** need a maintainer's own account and cannot be done
by a workflow.

## One-time setup

1. **You: PyPI.** Create an account at <https://pypi.org>. Under *Publishing*, add a
   pending publisher for GitHub with these values:

   | Field | Value |
   |---|---|
   | PyPI project name | `mobile-journeys` |
   | Owner | `msr2604` |
   | Repository name | `mobile-journeys` |
   | Workflow name | `release.yml` |
   | Environment name | `pypi` |

   No password or token is stored anywhere: PyPI trusts that workflow in this repository.
   The name is not reserved until the first release is published.
2. **You: the `pypi` environment.** In the repository's *Settings → Environments*, create
   an environment named `pypi`. Add yourself as a required reviewer: then a release is
   published only after you approve it, and what is published can never be taken back or
   replaced. The workflow tests the released commit itself before it builds anything.
3. **You: an archive that gives each release a DOI (optional).** Sign in to
   <https://zenodo.org> with GitHub and switch the repository on there. Do this *before*
   the first release: only releases made afterwards are archived. The repository must be
   public for it.
4. **You: the traffic token (optional).** GitHub keeps a repository's views and clones
   for 14 days. The `traffic` workflow saves them daily to the `traffic` branch. It needs
   a token it can read them with:
   - *Settings → Developer settings → Personal access tokens → Fine-grained tokens →
     Generate new token*
   - Repository access: only `mobile-journeys`
   - Repository permissions: **Administration: Read-only** (nothing else)
   - Save it as the repository secret **`TRAFFIC_TOKEN`** (*Settings → Secrets and
     variables → Actions*)

   Without the secret the workflow runs, says the token is not set, and saves nothing.

## Each release

1. Set the version in `src/journey/__init__.py` (`__version__`), in `CITATION.cff`
   (`version`, `date-released`) and in the citation entry in `README.md`, and give
   `CHANGELOG.md` a section for it. A test fails when the four disagree.
2. `make check`, then commit and push. CI also builds the package and checks what is in
   it.
3. **You:** on GitHub, *Releases → Draft a new release*, with the tag `v` plus the version
   (`v0.1.0`), and publish it.
4. The `release` workflow checks that the tag matches the version, builds the package and
   publishes it to PyPI.
5. If Zenodo is switched on, it archives the release and gives it a DOI. Add that DOI to
   `CITATION.cff` (`doi:`) and the DOI and PyPI badges to the README.

# Rules for coding agents

These rules apply to every change in this repository.

## 1. Test all changes

- Add or update tests for every change in behavior. A bug fix needs a test that fails without the fix.
- Before calling a change done, run all of these. They must pass:

  ```sh
  uv run python -m unittest discover -s tests
  uv run ruff check .
  uv run ruff format --check .
  ```

- For changes in `web/`, run these there as well: `npm run lint`, `npm test`, `npm run build` and then `npm run e2e`, which
  uses the app in a real browser.
- Try changes to pages in a browser too. For changes to packaging, build the download and start the program.
- Never test on a real inventory. Use `--data-dir` with a temporary folder, or a copy.
- Say plainly what was not tested.

## 2. Update the changelog with each feature change

- In the same change, describe it under `## [Unreleased]` in `CHANGELOG.md`, in words a user of the app understands.
- Use the headings `Added`, `Changed`, `Deprecated`, `Removed`, `Fixed` and `Security`.
- Leave out changes that users do not notice, such as refactoring.
- Do not edit the sections of released versions.

## 3. Change the version only when the user asks for it

- Work out the new number from what is under `[Unreleased]`, using [Semantic Versioning](https://semver.org/):
  - **Major** if something that worked before no longer does, such as a removed feature or option, or an inventory that
    cannot be upgraded.
  - **Minor** if anything was added, or changed without breaking what worked before.
  - **Patch** if there are only fixes.
- Set `__version__` in `src/component_inventory/__init__.py`. It is the only place that holds the version.
- Rename `[Unreleased]` to the new version, and add an empty `## [Unreleased]` above it.
- Committing, tagging and publishing are separate steps. Do them only when the user asks.

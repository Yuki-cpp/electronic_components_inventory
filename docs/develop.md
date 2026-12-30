# Develop

You need [uv](https://docs.astral.sh/uv/) and [Node.js](https://nodejs.org) 22.12 or newer.

```sh
uv sync
cd web && npm ci && npm run build && cd ..
uv run component-inventory --data-dir ./dev-data
```

To see changes to the interface at once, start the app with `--port 5000` and run `npm run dev` in `web/`.
`uv run python web/e2e/server.py 5000` starts it with made-up parts, suppliers and the password “made-up password”.

Run all of these before a change is done:

```sh
uv run python -m unittest discover -s tests
uv run ruff check . && uv run ruff format --check .
cd web
npm run lint
npm test
npm run build
npm run e2e
```

The last one uses every page in Microsoft Edge, with made-up data. Set `BROWSER_CHANNEL=chrome` to use Chrome instead.

## Screenshots

The screenshots of the documentation are taken from the same made-up data, so they can be taken again after a change:

```sh
cd web
npm run build
npm run screenshots
```

This runs `e2e/screenshots.take.ts`, which sets up a power budget, tags, photos and a file of parts, and saves each page to
`docs/screenshots`. Look at the pictures before you commit them, because a change to a page can leave one showing the wrong
thing.

## Build

Build the downloads for the system you are on, in `dist/`:

```sh
uv run --python 3.12.16 --managed-python --group build python packaging/build.py
```

This builds the interface too. Use the newest Python 3.12 here and in `release.yml`, because the downloads include its OpenSSL. If uv does not know that
version, update uv. The license texts of the libraries that come with Python are in `packaging/licenses/`.

The app has two parts:

- `src/component_inventory` is the program, in Python with Flask and SQLite. `api/` answers the interface with JSON, the
  other modules do the work, and `auth.py` guards every request. `database.py` upgrades the database at the start.
- `web/` is the interface, in TypeScript with React, Tailwind CSS and [shadcn/ui](https://ui.shadcn.com). `src/pages/`
  holds the pages. It is built into `src/component_inventory/static`, which is not in Git.

[AGENT.md](../AGENT.md) has the rules for tests, the changelog and version numbers. Coding agents must follow them, and they
are a good guide for people too.

Build and check the Docker image, on a computer with Docker and with port 8765 free:

```sh
docker build -t ghcr.io/yuki-cpp/electronic_components_inventory .
python3 packaging/docker/check.py
```

Each push to `main` is tested too. If it passes, GitHub Actions offers it as the Docker image `unstable`.

## Release

Only the maintainer creates and publishes releases. GitHub Actions adds the downloads and offers the Docker image.

1. Set the version as described in [AGENT.md](../AGENT.md), and get that change onto `main`.
2. On GitHub, draft a release with a new tag such as `v1.0.0` on `main`, and write its notes. Nothing runs while it is a
   draft.
3. Publish it. GitHub Actions checks that the tag matches the version, tests the app, builds both downloads and adds them
   to that release. It also offers the Docker image of that version. This takes a few minutes, and the release has no
   downloads until it is done.
4. Only after the very first release: GitHub keeps a new image private. Open it under **Packages** in your profile, then
   **Package settings > Change visibility**, and make it public.

If the run fails, the release stays published without all of its downloads. The **Actions** tab shows why:

- **A passing problem**, such as a network error: choose **Re-run all jobs**. Files from the first attempt are replaced.
- **A wrong tag or a problem in the code:** delete the release and its tag, fix the problem on `main`, and release again.

Keep GitHub's "release immutability" setting off, because it blocks adding files to a published release.

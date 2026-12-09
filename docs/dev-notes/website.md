# Website (9 December 2026)

`site/` holds the project's landing page: one HTML file with its styles inline, an icon, a link-preview image and three open-licence fonts. `.github/workflows/pages.yml` publishes the folder to GitHub Pages when `site/` changes on `main`.

## Decisions

- **Nothing loads from another site.** No hosted fonts, scripts, analytics or trackers. A tool about private data should not make its visitors call third parties. `tests/test_site.py` fails if the page starts to.
- **Fonts are files in the repository.** Inter, Space Grotesk and JetBrains Mono, Latin subsets, each with its SIL Open Font Licence text beside it.
- **The numbers are the development benchmark** and the page says so, with the known limit beside them. No held-out result is claimed.
- **Charts and the diagram are drawn in HTML and SVG**, so they stay sharp at any size and need no image files.
- **The only script is the copy button** for the install commands.

## Before the first deploy

GitHub Pages has to be switched on once in the repository settings, with "GitHub Actions" as the source. Until then the Website workflow fails at the deploy step.

The link-preview address in `index.html` assumes the page is served at `https://shizoqua.github.io/leakdiff/`. Change it if a custom domain is added.

## Not yet done

- The workflow has not run on GitHub at the time of this commit.
- There is no light version of the page.

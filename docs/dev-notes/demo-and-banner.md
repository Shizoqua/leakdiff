# Simpler website demo and a moving README banner

## What changed

- The website demo is two panels joined by one arrow, in place of four stages. Panel 1, "A small change", shows what the support assistant reads before and after top_k goes from 2 to 3, and the rule that the support role must never see R02. Panel 2, "Before release", shows the usual answer test passing and LeakDiff blocking.
- The records in the demo are solid blocks with a darker slab underneath. R02 and the block result use one clay red, `#a63d3d`.
- The demo plays on its own while it is on screen, pauses when it is scrolled away or the tab is hidden, and carries on from where it stopped. Pause holds it; Replay starts it again from the beginning.
- The moving background in the hero runs about 30% slower, and R02 there is drawn in the same red.
- The README banner is an SVG that moves: records travel along three lanes, and a gate stops R02, R05, R06 and R08 in turn. `tools/make_banner_svg.py` builds it from the site's own fonts, with all text drawn as outlines. The PNG stays as the still version.
- The downloads badge is removed from the README.

## Decisions

- Every claim in the demo follows the real `leakdiff demo`: each question reads the refunds policy and R01 at top_k 2, R02 is added at top_k 3, the labels forbid R02 for the support role, R02 reaches the model on all 3 questions, and compare exits 1.
- The banner names only records (R codes) as blocked, because a block always names a record.
- The banner tool needs fontTools, brotli and uharfbuzz to run. They are build tools only; LeakDiff still has no runtime dependencies.

## Checks

- `tests/test_site.py`: the banner exists, has a still version, holds no text that needs a font, and is the image the README shows.
- Checked in a browser on a phone and a desktop: no sideways scroll, no console errors, the demo pauses off screen and carries on when it returns, the reduced-motion version is complete and still, and the page reads in full with JavaScript turned off.

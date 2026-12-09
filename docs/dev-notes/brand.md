# Brand and website rebuild

## What changed

- `site/index.html` is rebuilt in a new identity: a night-blue ground, one glowing colour per stage (baseline blue, candidate violet, labels amber, verdict rose), and Bricolage Grotesque headings.
- The hero has a moving background drawn on a canvas. Record codes travel towards the model; a gate stops `R02`. It pauses when it is off screen or the tab is hidden, and people who have asked for less motion get one still frame.
- The four stage panels follow the real `leakdiff demo` for question Q1: the refunds policy and customer record R01 at top_k 2, and HR record R02 added at top_k 3.
- The page has a phone layout. Tables stack below 720 pixels and nothing scrolls sideways.
- `tools/build_site_docs.py` gives the tutorial page the same look.
- The README opens with a banner, badges in the brand colours and a row of links.
- The README demo recording uses the new colours (`tools/make_demo_svg.py`).
- Space Grotesk is replaced by Bricolage Grotesque in `site/assets/fonts/`, with its licence.

## Decisions

- The page still loads nothing from other sites. Fonts and images are files in `site/assets/`.
- The numbers on the page are unchanged and still labelled as a development benchmark, not a held-out study.
- The section that compares kinds of check describes what each one looks at. It makes no claim about any named tool.
- The banner and social preview are PNG files rendered from the same drawing as the logo. The logo files are SVG with the name as outlines, and a test checks they contain no text that needs a font.

## Checks

- `tests/test_site.py`: nothing loaded from elsewhere, every referenced file exists, font licences present, the description and demo command are on the page, the phone layout and reduced-motion rules are present, README images and brand files exist.
- `tests/test_readme_demo.py`: the recording still matches the real demo output.
- Checked in a browser at nine widths from 320 to 1920 pixels, on both pages: no sideways scroll, no clipped text, no console errors, no dead in-page links.
- Checked by script: the stages replay, the copy button copies the four commands without the prompts, the background moves on screen and stops off screen, the skip link is the first tab stop, the reduced-motion version is still and complete, and the page reads in full with JavaScript turned off.
- Text contrast is at least 4.5 to 1 against its background, including the text on the verdict bar and the numbered badges.

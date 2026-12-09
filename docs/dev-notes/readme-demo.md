# README demo animation (9 December 2026)

The README now opens with an animated recording of `leakdiff demo`, in a light and a dark version (`docs/assets/demo-light.svg`, `docs/assets/demo-dark.svg`).

## How it is made

`tools/make_demo_svg.py` reads the saved output of `leakdiff demo` and writes both files. It uses only the standard library. It shows lines the command printed: the three intro lines, the report heading, the exit-code line, the settings line, the findings table cut down to the `model_input` rows and five columns, and the result line. Nothing is typed by hand.

```bash
leakdiff demo > demo.txt
python tools/make_demo_svg.py demo.txt docs/assets
```

## How it is kept honest

`tests/test_readme_demo.py` runs the demo, builds both files again and compares them with the committed ones. If the demo output changes, the test fails until the files are rebuilt. If an expected line is missing, the script stops with an error.

## Limits

- The files use the reader's own monospace font, since an image in a README can't load one. Each line is fitted to a fixed width, so the table stays aligned.
- Readers who ask their system for reduced motion see the final frame, without animation.
- The picture uses relative paths. A PyPI page would need absolute addresses.

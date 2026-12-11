# LeakDiff brand files

The mark is a capital D cut into three bands. A piece of the middle band has slipped out to the right: a record leaving a place it should have stayed in.

| File | Use it on |
| --- | --- |
| `leakdiff-logo-on-dark.svg` | Dark backgrounds. Mark and name. |
| `leakdiff-logo-on-light.svg` | Light backgrounds. Mark and name. |
| `leakdiff-mark-on-dark.svg` | Dark backgrounds, where there is no room for the name. |
| `leakdiff-mark-on-light.svg` | Light backgrounds, where there is no room for the name. |
| `leakdiff-icon.svg` | App icons and browser tabs. The mark on a navy tile. |
| `leakdiff-banner.svg` | The top of the README. A moving illustration of the CI check: records travel along three lanes, and the check blocks the candidate change that carries a forbidden one. Built by `tools/make_banner_svg.py`. |
| `leakdiff-banner.png` | The same banner as a still picture, for places that cannot show an animation. 3200 by 1240 pixels. |

The name is drawn as outlines, so the files look the same on every machine.

## Colours

| Name | Hex | Used for |
| --- | --- | --- |
| Night | `#070919` | Page background |
| Navy | `#0b0e24` | Panels, and the mark on light backgrounds |
| Ink | `#f1f3fa` | Text, and the mark on dark backgrounds |
| Blue | `#3b7bff` | The baseline run |
| Violet | `#7c5cff` | The candidate run |
| Amber | `#f5a524` | Labels, and the incomplete result |
| Green | `#22d39a` | The pass result |
| Rose | `#ff4d7e` | The block result, and the slipped piece of the mark |
| Gold | `#ffbf46` | The end of the rose to gold blend |

Colour never carries a result on its own. A result always has its word beside it: pass, block or incomplete.

## Type

Headings use Bricolage Grotesque 800. Body text uses Inter. Code uses JetBrains Mono. All three are under the SIL Open Font License and ship in `site/assets/fonts/` with their licences.

## Please do not

- Recolour the mark, or put the slipped piece back in line.
- Stretch it, tilt it or add effects.
- Place it on a busy photograph. Give it clear space of at least half its height on every side.

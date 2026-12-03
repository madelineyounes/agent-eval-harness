# Pomona visual identity

## Name and wordmark

| Name | How it reads |
| --- | --- |
| **Pomona** | Short enough for the wordmark. Pair it with “evaluation harness for coding agents and PR reviews” when readers are new to the project. |
| Pomona Eval | Explains the category in the name, with a more technical tone. |
| Pomona Bench | Suggests a fixed benchmark suite and gives less weight to replay and run history. |

Use **Pomona** as the display name. The dashboard wordmark pairs a Georgia serif with a hooked pruning blade and a clay handle. The knife is decorative. Use the written name as the accessible label.

## Public-domain artwork references

Ovid's story pairs Pomona, the Roman goddess of fruit, with Vertumnus. These collections mark their images as public domain.

- **Hendrick Goltzius, 1613.** The painting shows the pruning knife in Pomona's hand. Use it as a reference for the curved blade and as a source for a larger editorial illustration. [Rijksmuseum collection record](https://www.rijksmuseum.nl/en/collection/object/Vertumnus-and-Pomona--8abec3f775869264302ac24acaeb2ee6)
- **Moyses van Wtenbrouck, 1600–1647.** The etching records Pomona with the knife and offers a black-and-white print reference. [Rijksmuseum collection record](https://www.rijksmuseum.nl/en/collection/object/Vertumnus-probeert-Pomona-te-verleiden--9f78a9fea706f54e258e3b3e7de20705)
- **Antonio Tempesta, 1606.** This etching from an illustrated edition of Ovid suits a page or cover where the image can be read at a larger size. The Met provides an image download. [Metropolitan Museum of Art collection record](https://www.metmuseum.org/art/collection/search/401157)

## Color and typography

| Role | Color |
| --- | --- |
| Paper and panel | `#F7F1E7`, `#FFFAF3` |
| Ink and secondary text | `#30251F`, `#67564B` |
| Clay accent | `#8B402B` |
| Pass and improvement text | `#35533D` |
| Failure and regression text | `#8B372E` |
| Incomplete comparison text | `#775019` |
| Chart marks for pass, fail, and error | `#517557`, `#A14335`, `#8B5C23` |

Use Georgia for headings and the wordmark, the system sans-serif for tables and controls, and a system monospace for case identifiers and captured evidence. Fonts and styles are available offline.

Secondary text on cream measures 6.21:1. Pass, failure, and incomplete labels measure 7.07:1, 6.28:1, and 5.86:1 on their badge backgrounds. The weakest chart-mark contrast against its track is 3.77:1. Pair chart colors with labels, counts, or signed values so the result can be read by color, text, or position. [W3C text contrast guidance](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) · [W3C non-text contrast guidance](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html)

In dark mode, the same badge pairings measure 6.28:1, 6.73:1, and 6.99:1. The weakest chart-mark contrast on the dark track is 3.45:1.

Choose **System**, **Light**, or **Dark** in the dashboard header. Both palettes use a faint paper grain. The standalone HTML embeds the grain and theme controls.

## Preview the dashboard

Run the preview from the repository root after installing the harness requirements.

```sh
python examples/pomona-preview/render.py
```

Open `artifacts/pomona-preview.html` in a browser. The synthetic preview shows a review regression with the failing evidence expanded, a passing coding suite with no baseline, and a skipped docs suite. The metrics table shows the current and baseline denominators. On narrow screens, scroll the tables horizontally to see the remaining columns.

![Pomona preview with suite outcomes, a historical regression, and failing case evidence](pomona-preview.png)

[View the same synthetic report in dark mode](pomona-preview-dark.jpg).

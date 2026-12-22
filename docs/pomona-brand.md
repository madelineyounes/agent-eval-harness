# Pomona visual identity

## Name and wordmark

| Name | How it reads |
| --- | --- |
| **Pomona** | Short enough for the wordmark. Pair it with “evaluation harness for coding agents and PR reviews” when readers are new to the project. |
| Pomona Eval | Explains the category in the name, with a more technical tone. |
| Pomona Bench | Suggests a fixed benchmark suite and gives less weight to replay and run history. |

Use **Pomona** as the display name. The logo is decorative. Use the written name as the accessible label.

## Logo

![Pomona logo: a hooked pruning knife with a dark blade and a pink handle](pomona-logo.png)

The logo is the hooked knife Pomona prunes her orchard with. It is printed in the same two inks as the [Arachne](https://github.com/madelineyounes/agent-sdlc) logo.

| File | Use it for |
| --- | --- |
| [logo-ink.svg](../agent_eval/dashboard_assets/logo-ink.svg) and [logo-pink.svg](../agent_eval/dashboard_assets/logo-pink.svg) | The two print layers, used as CSS masks so each mat can color them. Use them at 80 px or wider. |
| [icon.svg](../agent_eval/dashboard_assets/icon.svg) | The flat version, for the browser tab, the header, and other small sizes. |
| [pomona-logo.png](pomona-logo.png) | Documents and listings that need one flat image with a transparent background. |

## Reuse dashboard assets

Use the display name **Pomona** and the short description "evaluation harness for coding agents and PR reviews" in app listings, release notes, CLI help, and first introductions. Let surrounding text establish the name on pages where the wordmark is already visible.

The [dashboard stylesheet](../agent_eval/dashboard.css) defines the palettes, typography, and print effects. The [theme script](../agent_eval/dashboard_theme.js) applies the saved mat before the page paints. The fonts, textures, and logo are in [dashboard_assets](../agent_eval/dashboard_assets), and the [dashboard renderer](../agent_eval/dashboard.py) embeds them for offline use. Embedding adds about 300 KB to each report.

Keep `agent_eval`, the GitHub repository slug, CLI flags, workflow selectors and job IDs, artifact paths, archive markers, and persisted fields stable when changing display text.

## Public-domain artwork references

Ovid's story pairs Pomona, the Roman goddess of fruit, with Vertumnus. These collections mark their images as public domain.

- **Hendrick Goltzius, 1613.** The painting shows the pruning knife in Pomona's hand. Use it as a reference for the curved blade and as a source for a larger editorial illustration. [Rijksmuseum collection record](https://www.rijksmuseum.nl/en/collection/object/Vertumnus-and-Pomona--8abec3f775869264302ac24acaeb2ee6)
- **Moyses van Wtenbrouck, 1600–1647.** The etching records Pomona with the knife and offers a black-and-white print reference. [Rijksmuseum collection record](https://www.rijksmuseum.nl/en/collection/object/Vertumnus-probeert-Pomona-te-verleiden--9f78a9fea706f54e258e3b3e7de20705)
- **Antonio Tempesta, 1606.** This etching from an illustrated edition of Ovid suits a page or cover where the image can be read at a larger size. The Met provides an image download. [Metropolitan Museum of Art collection record](https://www.metmuseum.org/art/collection/search/401157)

## Color and typography

The dashboard uses Arachne's look: a paper sheet on a cutting mat, printed in two inks that are slightly out of line. The palettes, textures, and fonts come from [Arachne's stylesheet](https://github.com/madelineyounes/agent-sdlc/blob/main/web/theme.css). Copy changes across by hand when that file changes.

| Mat | Mat color | Sheet | Ink | Second ink |
| --- | --- | --- | --- | --- |
| **Green** (default) | `#2E6A56` | `#F2EEDC` | `#0F4D43` | `#FF48B0` |
| **Black** | `#1E1F22` | `#F4F1EA` | `#1A1A1A` | `#F65058` |
| **Blue** | `#1F4F8F` | `#F1EFE8` | `#1D3F8F` | `#FF6C2F` |
| **Cream** | `#E6DBC2` | `#FBF6EA` | `#6A1F2B` | `#00838A` |
| **Dark** | `#151618` | `#232428` | `#F6EFDF` | `#F65058` |

Dark is specific to Pomona. Arachne keeps a light sheet on every mat.

| Outcome | Light sheets | Dark |
| --- | --- | --- |
| Pass and improvement | `#00636A` | `#7FD0CF` |
| Failure and regression | `#B8003F` | `#FF9DB4` |
| Error and incomplete comparison | `#FFE34D` | `#FFE34D` |

Use Fraunces for headings and the wordmark, Source Serif 4 for text and tables, and a system monospace for case identifiers and captured evidence. Both fonts use the [SIL Open Font License](../agent_eval/dashboard_assets/FONT-LICENSES.txt).

The lowest text contrast on any mat is 4.79:1, for secondary text on table headers. Failure bars carry a dot pattern, and every chart has labels, counts, or signed values, so results can be read without color. The dashboard drops its textures when the system asks for more contrast. [W3C text contrast guidance](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)

## Preview the dashboard

Run the preview from the repository root after installing the harness requirements.

```sh
python examples/pomona-preview/render.py
```

Open `artifacts/pomona-preview.html` in a browser. The synthetic preview shows a review regression with the failing evidence expanded, a passing coding suite with no baseline, and a skipped docs suite. The metrics table shows the current and baseline denominators. Use **Metric catalog** to inspect the definition behind each listed metric. On narrow screens, scroll the tables horizontally to see the remaining columns.

![Pomona preview with suite outcomes, a historical regression, and failing case evidence](pomona-preview.png)

[View the same synthetic report on the Dark mat](pomona-preview-dark.jpg).

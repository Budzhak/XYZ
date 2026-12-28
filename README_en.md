<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/logo_dark.png">
  <img src="docs/img/logo_light.png" width="120" alt="XYZ — db BIM design">
</picture>

# XYZ — pyRevit extension for MEP designers

[Русский](README.md) · **English**

[![Release](https://img.shields.io/github/v/release/Budzhak/XYZ?label=release)](https://github.com/Budzhak/XYZ/releases)
[![License](https://img.shields.io/github/license/Budzhak/XYZ)](LICENSE)
[![Revit](https://img.shields.io/badge/Revit-2025-186BFF)](#compatibility)
[![pyRevit](https://img.shields.io/badge/pyRevit-6.1%20%7C%207.0-E15A2B)](#compatibility)
[![Telegram](https://img.shields.io/badge/Telegram-@xyz__for__revit-26A5E4?logo=telegram&logoColor=white)](https://t.me/xyz_for_revit)

So that Revit routine doesn't spoil your mood, use XYZ.

MEP tools for Revit: tags, schematics, plenum families, fabrication sketches, quantities and naming, schedules and sheet export. English and Russian UI.

</div>

![All 46 commands on the seven panels of the XYZ tab](docs/img/ribbon-pdf201-en_us.png)

### [PDF Export 2.0](docs/Кнопки/PDF%20вектор.md)

The **Publish** panel now offers **Raster** (default), **Hybrid** and **Vector** in one dialog. Previously called Vector PDF, the command can also rasterize individual sheets in a set. Raster is usually fastest for the first export of a complex plan. For repeat exports with cached links, try Hybrid at 300 dpi. Choose 600 dpi for fine detail.

On a test sheet with two views and an IFC link, the first hybrid export at 600 dpi took **1 min 20 s**, down from **6 min 58 s**. File size fell from **48.2 MB to 5.36 MB**. Raster took **21 s** and produced a **1.02 MB** file. With cached link images the same sheet in Hybrid mode took **28 s** at 600 dpi and **20 s** at 300 dpi. Results vary by model and hardware.

## Contents

- [Features](#features)
- [Compatibility](#compatibility)
- [Installation](#installation)
- [Updating](#updating)
- [Buttons](#buttons)
- [General rules](#general-rules)
- [What's new](#whats-new)
- [Troubleshooting](#troubleshooting)
- [License](#license)
- [Feedback](#feedback)

## Features

The **XYZ** tab in Revit has 46 commands across seven panels.

| Panel | Purpose |
|---|---|
| **Inspect** | identify selected elements, inspect filters, filter by type and mark elements |
| **Model** | routing alignment, plenums, air handling units, sketches, links, 3D views, quantities, names, volumes and air balance |
| **Explode** | exploded views by connections |
| **Annotate** | tags and leaders, numbering, refrigerant runs and untagged pipe runs |
| **Publish** | sheet contents, renumbering, PDF export in three modes and symbol legends |
| **Exchange** | schedules ⇄ Excel, schedule formatting, screen recording |
| **New Year** | show or hide holiday decorations on the ribbon |

Hover over a button to see its tooltip. Button titles and tooltips are available in English and Russian; pyRevit shows them in its own UI language. Command windows and the detailed button docs (`docs/Кнопки`) are in Russian for now.

## Compatibility

| | Tested on |
|---|---|
| Revit | **2025.4** |
| pyRevit | **6.1.0**, **7.0.0** (7.0.0.26278), **7.1.0** (7.1.0.26319) |
| UI language | English, Russian (follows pyRevit) |
| Templates | ADSK shared parameters, our own `db_*` parameters |

> [!IMPORTANT]
> Other Revit and pyRevit versions have not been tested.

> [!WARNING]
> The tools were written for specific projects and templates (ADSK shared parameters and our own `db_*` parameters). Before bulk changes — do a trial run and save the model.

## Installation

### 1. pyRevIt 7.1.0 (recommended)

Close Revit, download and run the installer — pyRevit **7.1.0** (7.1.0.26319):
- [pyRevit_7.1.0.26319_signed.exe](https://github.com/pyrevitlabs/pyRevIt/releases/download/v7.1.0.26319%2B1907/pyRevit_7.1.0.26319_signed.exe) — regular per-user install;
- [pyRevit_7.1.0.26319_admin_signed.exe](https://github.com/pyrevitlabs/pyRevIt/releases/download/v7.1.0.26319%2B1907/pyRevit_7.1.0.26319_admin_signed.exe) — all-users install;
- all files of this version — on the [7.1.0 release page](https://github.com/pyrevitlabs/pyRevIt/releases/tag/v7.1.0.26319%2B1907).

Older versions, if 7.1.0 does not fit:
- [pyRevit_6.1.0.26047_signed.exe](https://github.com/pyrevitlabs/pyRevit/releases/download/v6.1.0.26047%2B2255/pyRevit_6.1.0.26047_signed.exe) — regular per-user install;
- all files of this version — on the [6.1.0 release page](https://github.com/pyrevitlabs/pyRevit/releases/tag/v6.1.0.26047%2B2255).

Start Revit — the **pyRevit** tab appears on the ribbon.

### 2. XYZ — from the pyRevIt extension list

**In pyRevIt 7.1.0 XYZ is listed in the extension catalogue — install it from there with one click.** No Git URL to paste, no ZIP archive to download, no console commands.

1. Start Revit.
2. On the ribbon: **pyRevIt → Extensions**.
3. Find **XYZ** in the list and click **Install Extension**.
4. Done — the **XYZ** tab appears on the ribbon. If Revit was already open, **pyRevit → Reload** is enough.

> [!NOTE]
> If you installed XYZ manually before, close Revit and delete the old folder `%APPDATA%\pyRevIt\Extensions\XYZ.extension` first — otherwise you get two XYZ tabs.

**For pyRevIt 6.1.0 and 7.0.0 (if 7.1.0 is not there yet)** — the old way, from the Git URL:


1. Close Revit.
2. Press **Win + R**, type `cmd`, press Enter.
3. Run:
   ```
   pyrevit extend ui XYZ https://github.com/Budzhak/XYZ.git
   ```
4. Start Revit — the **XYZ** tab appears.

> [!NOTE]
> XYZ will be listed in pyRevit's extension catalogue (pyRevit → **Extensions**) starting with **pyRevit 7.1** — then it can be installed from there with one **Install Extension** click. Until then, use the Git URL as above.

**Fallback — manually (older pyRevIt versions):** download the [v1.0 release](https://github.com/Budzhak/XYZ/releases/tag/v1.0) archive or, at the top of this page, **Code → Download ZIP**; unpack it into `%APPDATA%\pyRevit\Extensions\`, rename the folder (`XYZ-main` or `XYZ-1.0`) to `XYZ.extension`, then pyRevit → **Reload**.

### 3. Tab position

**Position the XYZ tab.** Right-click the **db** logo beside the tab name. Choose the first or last position, After Insert, or After another tab. Choose **Leave position to Revit** to stop automatic moves. Changes take effect immediately and are saved per user.

New installations place XYZ after **Insert**. A previously saved `"tab_after_insert": false` keeps Revit in control until you make a choice. If your chosen tab is hidden, XYZ waits for it to reappear.

### 4. PDF Export (optional)

PDF optimisation runs in a separate Python 3 ([python.org](https://www.python.org/downloads/windows/)) with:
```
py -m pip install --user pikepdf pillow shapely numpy
```
Without them, sheets are exported by Revit as is, without optimisation.

## Updating

pyRevit → **Update** — pyRevit downloads new versions of installed extensions (including XYZ) and reloads itself. If you installed manually, download the ZIP again and replace the folder, then Reload.

Changes are listed in [Releases](https://github.com/Budzhak/XYZ/releases) and in [What's new](#whats-new).

## Buttons

Links lead to the detailed docs (in Russian), **▶** — to a short animation.

### Inspect

| | Button | What it does | |
|:-:|---|---|:-:|
| <img src="docs/img/icons_bg/Распознать.png" width="32"> | [Identify](docs/Кнопки/Распознать.md) | lists the selection grouped by type, with previews | [▶](docs/img/gif/Распознать.gif) |
| <img src="docs/img/icons_bg/Идентификация%20фильтра.png" width="32"> | [Which Filter](docs/Кнопки/Идентификация%20фильтра.md) | which view filters (including link filters) affect the selected element and their rules; switch a filter off from the window | [▶](docs/img/gif/Идентификация%20фильтра.gif) |
| <img src="docs/img/icons_bg/Зафильтровать%20тип%20элемента.png" width="32"> | [Filter by Type](docs/Кнопки/Зафильтровать%20тип%20элемента.md) | a visibility filter for the type of the selected element, applied to the active view | |
| <img src="docs/img/icons_bg/Пометить.png" width="32"> | [Mark](docs/Кнопки/Пометить.md) | writes a mark into a parameter and creates a schedule filtered by it | [▶](docs/img/gif/Пометить.gif) |

### Model

| | Button | What it does | |
|:-:|---|---|:-:|
| <img src="docs/img/icons_bg/Равнение.png" width="32"> | [MEP Align](docs/Кнопки/Равнение.md) | pipes, ducts, cable trays: onto the reference axis, to its elevation, plumb risers | |
| <img src="docs/img/icons_bg/Пленум.png" width="32"> | [Plenum](docs/Кнопки/Пленум.md) | plenum box family with branch connections | [▶](docs/img/gif/Пленум.gif) |
| <img src="XYZ.tab/Model.panel/VentUst.pushbutton/icon.png" width="32"> | **ПВУ** | Build a supply, exhaust or combined air handling unit from sections, preview it in 3D and create an RFA family. | |
| <img src="docs/img/icons_bg/Эскиз.png" width="32"> | [Fabrication Sketch](docs/Кнопки/Эскиз.md) | a fabrication sketch of a family in a legend view: views, axonometry, Revit dimensions, openings, notes | [▶](docs/img/gif/Эскиз.gif) |
| <img src="docs/img/icons_bg/Как%20у%20тебя.png" width="32"> | [Replace by Sample](docs/Кнопки/Как%20у%20тебя.md) | replaces an element with the type of a sample element | |
| <img src="docs/img/icons_bg/Прозрачные%20связи.png" width="32"> | [Link Transparency](docs/Кнопки/Прозрачные%20связи.md) | transparency slider for linked models (via view filters) | [▶](docs/img/gif/Прозрачные%20связи.gif) |
| <img src="docs/img/icons_bg/Беспорядочные%20связи.png" width="32"> | [Link Parameters](docs/Кнопки/Беспорядочные%20связи.md) | adds IFC/RVT link parameters to the project so view filters can use them | [▶](docs/img/gif/Беспорядочные%20связи.gif) |
| <img src="docs/img/icons_bg/Масштаб%203D.png" width="32"> | [3D Scale](docs/Кнопки/Масштаб%203D.md) | writes «( 1 : N)» into 3D view titles on sheets | [▶](docs/img/gif/Масштаб%203D.gif) |
| <img src="docs/img/icons_bg/Cut3D.png" width="32"> | [Crop 3D](docs/Кнопки/Подрезать%203D.md) | top and bottom of a 3D section box by levels with offsets, like a view range | [▶](docs/img/gif/Подрезать%203D.gif) |
| <img src="docs/img/icons_bg/Количество.png" width="32"> | [Quantities](docs/Кнопки/Количество.md) | quantities with allowances by rules (category + condition → how to count → allowance), with a before/after preview | |
| <img src="docs/img/icons_bg/Наименования.png" width="32"> | [Naming](docs/Кнопки/Наименования.md) | fills name, section and sort-key parameters from rule templates, with a before/after preview | [▶](docs/img/gif/Наименования.gif) |
| <img src="docs/img/icons_bg/Объёмы.png" width="32"> | [Space Volumes](docs/Кнопки/Объёмы.md) | masses from MEP spaces, view colouring by a parameter, legends with totals | [▶](docs/img/gif/Объёмы.gif) |
| <img src="XYZ.tab/Model.panel/AirBal.pushbutton/icon.png" width="32"> | **Air Balance** | Compare supply and exhaust flows at air terminals with the design values for each space. Review imbalances and transfer air through doors. | |
| <img src="XYZ.tab/Model.panel/RoofFrame.pushbutton/icon.png" width="32"> | [Frame](docs/roof-frames/README.md) | Plan a support frame for indoor or rooftop equipment, edit parts in 3D and create an illustrated schedule. The dialog and guide are in Russian. | |

### Explode

| | Button | What it does | |
|:-:|---|---|:-:|
| <img src="docs/img/icons_bg/Вдребезги.png" width="32"> | [Exploded View](docs/Кнопки/Вдребезги.md) | exploded view of the selection by its connections | [▶](docs/img/gif/Вдребезги.gif) |

### Annotate

| | Button | What it does | |
|:-:|---|---|:-:|
| <img src="docs/img/icons_bg/По%20красоте.png" width="32"> | [Tag Tools](docs/Кнопки/По%20красоте.md) | tag alignment, tag columns, tag reset, elevation marks on exploded views; experimental modes ask for confirmation | |
| | 11 small buttons | Column, Center Leader, Even Spacing, Reset Tags, Reverse, Align Vertical, Align Horizontal, Measure Spacing, Merge Tags, Click Numbering, Clockwise Numbering — Tag Tools commands without the menu; also on the «Modify \| …» tab | |
| | Leaders | Tag with Leader, Leader Length and Axis Leader | |
| <img src="docs/img/icons_bg/Прямая%20выноска.png" width="32"> | [Straight Leader](docs/Кнопки/Прямая%20выноска.md) | click a tag, then where it should go — the leader becomes straight and slides along the pipe | [▶](docs/img/gif/Прямая%20выноска.gif) |
| <img src="docs/img/icons_bg/Марки%20без%20наездов.png" width="32"> | [Declutter Tags](docs/Кнопки/Марки%20без%20наездов.md) | **new** · moves tags (all in the view or the selected ones) so the text does not overlap pipes, equipment or other tags; stray leader ends snap back to the element; tag columns and elbowed leaders are left alone; Shift+click — preview only | |
| <img src="docs/img/icons_bg/Участки%20фреона.png" width="32"> | [Refrigerant Runs](docs/Кнопки/Участки%20фреона.md) | refrigerant liquid-line segments on a 3D scheme: number, size, elbows, height difference, length; a schedule per system | [▶](docs/img/gif/Участки%20фреона.gif) |
| <img src="docs/img/icons_bg/Безымянные.png" width="32"> | [Untagged Runs](docs/Кнопки/Безымянные.md) | pipe runs without a tag on the view; «Show» selects and zooms to the whole run, «◀ / ▶» — next one | |

### Publish

| | Button | What it does | |
|:-:|---|---|:-:|
| <img src="docs/img/icons_bg/Опись%20листов.png" width="32"> | [Sheet Contents](docs/Кнопки/Опись%20листов.md) | sheet contents → Excel | [▶](docs/img/gif/Опись%20листов.gif) |
| <img src="docs/img/icons_bg/По%20порядку.png" width="32"> | [Renumber Sheets](docs/Кнопки/По%20порядку.md) | sheet numbers in order within Project Browser groups, with a preview | [▶](docs/img/gif/По%20порядку.gif) |
| <img src="docs/img/icons_bg/PdfVector.png" width="32"> | [PDF Export](docs/Кнопки/PDF%20вектор.md) | raster, hybrid and vector output with per-sheet raster options | [Preview](docs/img/pdf-export-202.png) |
| <img src="XYZ.tab/Publish.panel/Legenda.pushbutton/icon.png" width="32"> | **Symbol Legend** | Create a legend of element types visible on the selected sheets. | |

### Exchange

| | Button | What it does | |
|:-:|---|---|:-:|
| <img src="docs/img/icons_bg/Посмотреть.png" width="32"> | [Schedule to Excel](docs/Кнопки/Посмотреть.md) | schedule → Excel | [▶](docs/img/gif/Посмотреть.gif) |
| <img src="docs/img/icons_bg/Забрать.png" width="32"> | [Excel to Schedule](docs/Кнопки/Забрать.md) | Excel → Revit | |
| <img src="docs/img/icons_bg/Под%20копирку.png" width="32"> | [Copy Format](docs/Кнопки/Под%20копирку.md) | schedule formatting → other schedules with the same columns; Shift+click — column widths only | |
| <img src="docs/img/icons_bg/%D0%97%D0%B0%D0%BF%D0%B8%D1%81%D1%8C.png" width="32"> | [Screen Recorder](docs/Кнопки/Запись.md) | launches [XYZ Record](https://github.com/Budzhak/XYZ-Record) (screen + voice) from Revit; downloads it from GitHub if missing; Shift+click — program folder | |

### New Year

| | Button | What it does | |
|:-:|---|---|:-:|
| <img src="XYZ.tab/NewYear.panel/Girlyanda.pushbutton/icon.png" width="32"> | **Garland** | Toggle the lights and the animated sleigh on the XYZ tab. | |

## General rules

- **XYZ on the Modify tab** shows Identify, Which Filter, Filter by Type, MEP Align and Tag Tools when you select an element. When you select one or more Revit links, Link Transparency appears between Identify and Which Filter. Crop 3D appears in 3D views. The 18 small buttons follow the same order as in Annotate. Untagged Runs is immediately to the left of Refrigerant Runs in the bottom row.
- **Every command:** where (selection / view / model) → what (options) → before/after preview → Apply / Cancel → report. One command = one transaction, undo with **Ctrl+Z**.
- View graphics are changed with **view filters** only, never with per-element overrides.
- No network access, no bundled binaries. The model-change updater for elevation marks is off by default (`elev_marks_auto` in `xyz_settings.json`).

## What's new

| Date | What |
|---|---|
| 24.12.2026 | Right-click the **db** logo to choose where **XYZ** appears on the ribbon. The default is after **Insert**. |
| 23.12.2026 | [PDF Export 2.0](docs/Кнопки/PDF%20вектор.md) adds three modes, mixed sets and a speed or detail choice. Update with **pyRevit → Reload**. |
| 21.12.2026 | **XYZ is in the pyRevIt 7.1.0 extension list** — install with one click (pyRevIt → **Extensions** → XYZ → Install Extension): no Git URL to paste, no ZIP archive, no commands |
| 10 Nov 2026 | new button [Declutter Tags](docs/Кнопки/Марки%20без%20наездов.md); [Straight Leader](docs/Кнопки/Прямая%20выноска.md): a click beyond the segment end still gives a straight leader; [Space Volumes](docs/Кнопки/Объёмы.md): a new shared parameter shows up in the list at once |
| Nov 2026 | [Screen Recorder](docs/Кнопки/Запись.md) button (Exchange panel); pyRevit 7.0.0 support |
| 28 Oct 2026 | new button [Fabrication Sketch](docs/Кнопки/Эскиз.md) |
| 21 Oct 2026 | new buttons [Quantities](docs/Кнопки/Количество.md), [Naming](docs/Кнопки/Наименования.md), [Space Volumes](docs/Кнопки/Объёмы.md); common command workflow |
| 20 Oct 2026 | [Schedule to Excel](docs/Кнопки/Посмотреть.md) — version 3 |

All versions are on the [Releases](https://github.com/Budzhak/XYZ/releases) page; the first one is [v1.0](https://github.com/Budzhak/XYZ/releases/tag/v1.0).

## Troubleshooting

- The tab doesn't appear or buttons fail: close Revit, delete `%APPDATA%\pyRevit\Extensions\XYZ.extension` and install XYZ again as described in [Installation](#installation).
- Settings live in `%APPDATA%\pyRevit\xyz_settings.json`; deleting it resets the extension to its defaults.
- PDF Export exports without optimisation — check that Python 3 and the libraries are installed (installation step 4).

## License

[GPL-3.0](LICENSE). Some windows are based on [pyRevit](https://github.com/pyrevitlabs/pyRevit) forms (GPL-3.0).

Thanks to [Ehsan Iran-Nejad](https://github.com/eirannejad) and the [pyRevit](https://github.com/pyrevitlabs/pyRevit) team for the platform.

## Feedback

Questions, bugs and ideas — in the comments under posts in the Telegram channel [@xyz_for_revit](https://t.me/xyz_for_revit) (news, tips and button demos) or in [Issues](https://github.com/Budzhak/XYZ/issues).

> [!TIP]
> When reporting a bug, please attach a screenshot and state your Revit (and pyRevit) version.

Author — [Dmitry Budzhak](https://github.com/Budzhak).

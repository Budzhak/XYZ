<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/logo_dark.png">
  <img src="docs/img/logo_light.png" width="120" alt="XYZ — db BIM design">
</picture>

# XYZ — pyRevit extension for MEP designers

[Русский](README.md) · **English**

[![Download XYZ](https://img.shields.io/badge/XYZ-main-287744)](https://github.com/Budzhak/XYZ/archive/refs/heads/main.zip)
[![License](https://img.shields.io/github/license/Budzhak/XYZ)](LICENSE)
[![Revit](https://img.shields.io/badge/Revit-2025.4-186BFF)](#compatibility)
[![pyRevit catalogue](https://img.shields.io/badge/pyRevit%20catalogue-7.1%20%7C%207.2-E15A2B)](#compatibility)
[![Telegram](https://img.shields.io/badge/Telegram-@xyz__for__revit-26A5E4?logo=telegram&logoColor=white)](https://t.me/xyz_for_revit)

Build an air handling unit from sections, fit a support frame to selected equipment, arrange tags and export sheets to PDF.

**[Install XYZ](#installation)** · [What's new](#whats-new) · [All commands](#buttons)

</div>

![The XYZ ribbon with 48 commands across seven panels](docs/img/ribbon-48-en_us.png)

**Watch a demo** · [Air handling units](https://t.me/xyz_for_revit/51) · [Symbol Legend](https://t.me/xyz_for_revit/52) · [Wall openings](https://t.me/xyz_for_revit/53) · [Frame](https://t.me/xyz_for_revit/54)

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

The **XYZ** tab in Revit has 48 commands across seven panels.

| Panel | Purpose |
|---|---|
| **Inspect** | identify selected elements, inspect filters, filter by type and mark elements |
| **Model** | routing alignment, opening requests, plenums, air handling units, frames, sketches, links, 3D views, quantities, names, volumes and air balance |
| **Explode** | exploded views by connections |
| **Annotate** | tags and leaders, numbering, refrigerant runs and untagged pipe runs |
| **Publish** | sheet contents, renumbering, PDF export in three modes and symbol legends |
| **Exchange** | schedules ⇄ Excel, schedule formatting, screen recording |
| **New Year** | show or hide holiday decorations on the ribbon |

Hover over a command to read its tooltip. The [button list](#buttons) links to guides and demos in Russian.

## Compatibility

| Component | Versions and notes |
|---|---|
| Revit | Tested on **2025.4** |
| pyRevit catalogue | XYZ is listed in the [7.1.0](https://github.com/pyrevitlabs/pyRevit/blob/v7.1.0.26319%2B1907/extensions/extensions.json) and [7.2.0](https://github.com/pyrevitlabs/pyRevit/blob/v7.2.0.26357%2B1709/extensions/extensions.json) catalogues. |
| Command testing | Frame placement was tested on pyRevit **7.0.0**. Earlier versions of XYZ also ran on **6.1.0** and **7.1.0**. Commands have yet to be tested on **7.2.0**. |
| Language | The ribbon supports English and Russian. Some names, dialogs and tooltips are in Russian only. |
| Parameters | Some commands use ADSK and `db_*` parameters. Save the project and test on one element before making bulk changes. |

## Installation

### 1. Install pyRevit

If you already have the **pyRevit** tab, go to the next step. Otherwise save your work and close Revit. Download and run the installer for [pyRevit 7.2.0](https://github.com/pyrevitlabs/pyRevit/releases/tag/v7.2.0.26357%2B1709) or [pyRevit 7.1.0](https://github.com/pyrevitlabs/pyRevit/releases/tag/v7.1.0.26319%2B1907).

### 2. Install XYZ

Open Revit and select **pyRevit → Extensions → XYZ → Install Extension**. If the **XYZ** tab does not appear, select **pyRevit → Reload**.

<details>
<summary>If XYZ is missing from the list, including on pyRevit 6.1 and 7.0</summary>

Close Revit and choose one method. If you have an older copy of XYZ with local changes, move it outside the `Extensions` directory first.

- **Installer.** [Download the main branch ZIP](https://github.com/Budzhak/XYZ/archive/refs/heads/main.zip), extract the whole archive and run `install_xyz.bat`. Keep `install_xyz.ps1` in the same folder.
- **Manual installation.** Place the extracted `XYZ-main` folder in `%APPDATA%\pyRevit\Extensions` and rename it to `XYZ.extension`. Check that it directly contains `extension.json`.
- **pyRevit CLI.** Run `pyrevit extend ui XYZ https://github.com/Budzhak/XYZ.git`.

Start Revit and look for the **XYZ** tab.

</details>

### 3. Tab position

Right-click the **db** logo beside the tab name. Choose the first or last position, After Insert, or After another tab. Choose **Leave position to Revit** to stop automatic moves. Changes take effect immediately and are saved per user.

New installations place XYZ after **Insert**. A previously saved `"tab_after_insert": false` keeps Revit in control until you make a choice. If your chosen tab is hidden, XYZ waits for it to reappear.

### 4. PDF Export (optional)

To combine and optimise PDF sheets, install [Python 3](https://www.python.org/downloads/windows/) and run the following command.
```
py -m pip install --user pikepdf pillow shapely numpy
```
Without pikepdf, mixed sets are saved as separate PDFs. [Choosing an export mode](docs/Кнопки/PDF%20вектор.md).

<details>
<summary>PDF Export 2.0 · modes and benchmark results</summary>

The **Publish** panel now offers **Raster** (default), **Hybrid** and **Vector** in one dialog. Previously called Vector PDF, the command can also rasterize individual sheets in a set. Raster is usually fastest for the first export of a complex plan. For repeat exports with cached links, try Hybrid at 300 dpi. Choose 600 dpi for fine detail.

On a test sheet with two views and an IFC link, the first hybrid export at 600 dpi took **1 min 20 s**, down from **6 min 58 s**. File size fell from **48.2 MB to 5.36 MB**. Raster took **21 s** and produced a **1.02 MB** file. With cached link images the same sheet in Hybrid mode took **28 s** at 600 dpi and **20 s** at 300 dpi. Results vary by model and hardware.

</details>

## Updating

XYZ checks for updates at Revit startup and on **pyRevit → Reload**. Run **Reload** to update an open session. Changes to existing commands take effect on their next run. New buttons may require a second **Reload**.

To disable automatic updates, set `"auto_update": false` in `%APPDATA%\pyRevit\xyz_settings.json`.

The current build comes from [main](https://github.com/Budzhak/XYZ/tree/main). See [What's new](#whats-new), [commit history](https://github.com/Budzhak/XYZ/commits/main/) and the [update guide](docs/Обновление%20плагина.md).

## Buttons

Button names link to guides in Russian. The last column contains demos and screenshots.

### Inspect

| | Button | What it does | |
|:-:|---|---|:-:|
| <img src="docs/img/icons_bg/Распознать.png" width="32"> | [Identify](docs/Кнопки/Распознать.md) | lists the selection grouped by type, with previews | [▶](docs/img/gif/Распознать.gif) |
| <img src="docs/img/icons_bg/Идентификация%20фильтра.png" width="32"> | [Which Filter](docs/Кнопки/Идентификация%20фильтра.md) | Inspect the filters affecting an element, including linked elements. Copy graphic overrides from a filter on another view or template. | [▶](docs/img/gif/Идентификация%20фильтра.gif) |
| <img src="docs/img/icons_bg/Зафильтровать%20тип%20элемента.png" width="32"> | [Filter by Type](docs/Кнопки/Зафильтровать%20тип%20элемента.md) | a visibility filter for the type of the selected element, applied to the active view | |
| <img src="docs/img/icons_bg/Пометить.png" width="32"> | [Mark](docs/Кнопки/Пометить.md) | writes a mark into a parameter and creates a schedule filtered by it | [▶](docs/img/gif/Пометить.gif) |

### Model

| | Button | What it does | |
|:-:|---|---|:-:|
| <img src="docs/img/icons_bg/Равнение.png" width="32"> | [MEP Align](docs/Кнопки/Равнение.md) | pipes, ducts, cable trays: onto the reference axis, to its elevation, plumb risers | |
| <img src="XYZ.tab/Model.panel/WallOpenings.pushbutton/icon.png" width="32"> | **Wall openings** | Draw a box on a floor plan to create or update opening requests. Walls and linked models stay intact. Requires the `Пересечение_Стена_Прямоугольное` family. | [▶](https://t.me/xyz_for_revit/53) |
| <img src="docs/img/icons_bg/Пленум.png" width="32"> | [Plenum](docs/Кнопки/Пленум.md) | plenum box family with branch connections | [▶](docs/img/gif/Пленум.gif) |
| <img src="XYZ.tab/Model.panel/VentUst.pushbutton/icon.png" width="32"> | **ПВУ** | Build a supply, exhaust or combined air handling unit from sections, preview it in 3D and create an RFA family. | [▶](https://t.me/xyz_for_revit/51) |
| <img src="docs/img/icons_bg/Эскиз.png" width="32"> | [Fabrication Sketch](docs/Кнопки/Эскиз.md) | a fabrication sketch of a family in a legend view: views, axonometry, Revit dimensions, openings, notes | [▶](docs/img/gif/Эскиз.gif) |
| <img src="docs/img/icons_bg/Как%20у%20тебя.png" width="32"> | [Replace by Sample](docs/Кнопки/Как%20у%20тебя.md) | applies the sample type and checks port alignment, connections and dimensions | |
| <img src="docs/img/icons_bg/Прозрачные%20связи.png" width="32"> | [Link Transparency](docs/Кнопки/Прозрачные%20связи.md) | transparency slider for linked models (via view filters) | [▶](docs/img/gif/Прозрачные%20связи.gif) |
| <img src="docs/img/icons_bg/Беспорядочные%20связи.png" width="32"> | [Link Parameters](docs/Кнопки/Беспорядочные%20связи.md) | adds IFC/RVT link parameters to the project so view filters can use them | [▶](docs/img/gif/Беспорядочные%20связи.gif) |
| <img src="docs/img/icons_bg/Масштаб%203D.png" width="32"> | [3D Scale](docs/Кнопки/Масштаб%203D.md) | writes «( 1 : N)» into 3D view titles on sheets | [▶](docs/img/gif/Масштаб%203D.gif) |
| <img src="docs/img/icons_bg/Cut3D.png" width="32"> | [Crop 3D](docs/Кнопки/Подрезать%203D.md) | top and bottom of a 3D section box by levels with offsets, like a view range | [▶](docs/img/gif/Подрезать%203D.gif) |
| <img src="docs/img/icons_bg/Количество.png" width="32"> | [Quantities](docs/Кнопки/Количество.md) | quantities with allowances by rules (category + condition → how to count → allowance), with a before/after preview | |
| <img src="docs/img/icons_bg/Наименования.png" width="32"> | [Naming](docs/Кнопки/Наименования.md) | fills name, section and sort-key parameters from rule templates, with a before/after preview | [▶](docs/img/gif/Наименования.gif) |
| <img src="docs/img/icons_bg/Объёмы.png" width="32"> | [Space Volumes](docs/Кнопки/Объёмы.md) | masses from MEP spaces, view colouring by a parameter, legends with totals | [▶](docs/img/gif/Объёмы.gif) |
| <img src="XYZ.tab/Model.panel/AirBal.pushbutton/icon.png" width="32"> | **Air Balance** | Compare supply and exhaust flows at air terminals with the design values for each space. Review imbalances and transfer air through doors. | |
| <img src="XYZ.tab/Model.panel/RoofFrame.pushbutton/icon.png" width="32"> | [Frame](docs/roof-frames/README.md) | Select equipment to size a frame. If the project has no compatible db family, XYZ loads it automatically during placement. Review preliminary loads on suspended frames and wall brackets and prepare a supplier inquiry. | [▶](https://t.me/xyz_for_revit/54) |

### Explode

| | Button | What it does | |
|:-:|---|---|:-:|
| <img src="docs/img/icons_bg/Вдребезги.png" width="32"> | [Exploded View](docs/Кнопки/Вдребезги.md) | exploded view of the selection by its connections | [▶](docs/img/gif/Вдребезги.gif) |

### Annotate

| | Button | What it does | |
|:-:|---|---|:-:|
| <img src="docs/img/icons_bg/По%20красоте.png" width="32"> | [Tag Tools](docs/Кнопки/По%20красоте.md) | tag alignment, tag columns, tag reset, elevation marks on exploded views; experimental modes ask for confirmation | |
| | Tag alignment | [Column](https://t.me/xyz_for_revit/40) · [Align Horizontal](https://t.me/xyz_for_revit/38) · [Align Vertical](https://t.me/xyz_for_revit/42) · [Measure Spacing](https://t.me/xyz_for_revit/41) · [Even Spacing](https://t.me/xyz_for_revit/44) | |
| | Other tag commands | [Reset Tags](https://t.me/xyz_for_revit/45) · [Reverse](https://t.me/xyz_for_revit/43) · [Center Leader](https://t.me/xyz_for_revit/46) · [Merge Tags](https://t.me/xyz_for_revit/47) · Click Numbering · Clockwise Numbering | |
| | Leaders | Tag with Leader, Leader Length and Axis Leader | |
| <img src="docs/img/icons_bg/Прямая%20выноска.png" width="32"> | [Straight Leader](docs/Кнопки/Прямая%20выноска.md) | click a tag, then where it should go — the leader becomes straight and slides along the pipe | [▶](docs/img/gif/Прямая%20выноска.gif) |
| <img src="docs/img/icons_bg/Марки%20без%20наездов.png" width="32"> | [Declutter Tags](docs/Кнопки/Марки%20без%20наездов.md) | Move tags into free space in the view. Shift+click previews which tags will move. | [▶](https://t.me/xyz_for_revit/39) |
| <img src="docs/img/icons_bg/Участки%20фреона.png" width="32"> | [Refrigerant Runs](docs/Кнопки/Участки%20фреона.md) | refrigerant liquid-line segments on a 3D scheme: number, size, elbows, height difference, length; a schedule per system | [▶](docs/img/gif/Участки%20фреона.gif) |
| <img src="docs/img/icons_bg/Безымянные.png" width="32"> | [Untagged Runs](docs/Кнопки/Безымянные.md) | pipe runs without a tag on the view; «Show» selects and zooms to the whole run, «◀ / ▶» — next one | |

### Publish

| | Button | What it does | |
|:-:|---|---|:-:|
| <img src="docs/img/icons_bg/Опись%20листов.png" width="32"> | [Sheet Contents](docs/Кнопки/Опись%20листов.md) | sheet contents → Excel | [▶](docs/img/gif/Опись%20листов.gif) |
| <img src="docs/img/icons_bg/По%20порядку.png" width="32"> | [Renumber Sheets](docs/Кнопки/По%20порядку.md) | sheet numbers in order within Project Browser groups, with a preview | [▶](docs/img/gif/По%20порядку.gif) |
| <img src="docs/img/icons_bg/PdfVector.png" width="32"> | [PDF Export](docs/Кнопки/PDF%20вектор.md) | raster, hybrid and vector output with per-sheet raster options | [Preview](docs/img/pdf-export-202.png) |
| <img src="XYZ.tab/Publish.panel/Legenda.pushbutton/icon.png" width="32"> | **Symbol Legend** | Build a legend from selected sheets, merge rows and edit labels and samples in the preview. | [▶](https://t.me/xyz_for_revit/52) |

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
- Save your model and test a change on one element or view before editing in bulk.
- **Ctrl+Z** undoes the last model change. Exported files remain on disk.
- Experimental commands in Tag Tools ask for confirmation before running.
- XYZ contacts GitHub for updates. The db frame family is bundled with the extension.

## What's new

| Date | What |
|---|---|
| 29.12.2026 | [PDF Export 2.0.4](docs/Кнопки/PDF%20вектор.md) · Hybrid export keeps the original links on views with dimensions attached to linked geometry so dimension chains retain their segments. |
| 29.12.2026 | [PDF Export 2.0.3](docs/Кнопки/PDF%20вектор.md) · Fixed the `check_selected` error when opening the sheet picker in pyRevit 7.1 and 7.2. |
| 29.12.2026 | [Replace by Sample 1.1.1](docs/Кнопки/Как%20у%20тебя.md) · XYZ aligns equipment ports, checks connections and restores dimensions on matching faces. Removing dimensions requires confirmation. |
| 29.12.2026 | [Frame 0.5.0](docs/roof-frames/README.md) · Fixed height editing in the preview and side panel. Added an isometric overview for suspended frames, fastening forces and supplier inquiries. |
| 28.12.2026 | [Frame 0.4.8](docs/roof-frames/README.md) sizes a frame to the selection and loads the bundled db family when needed. [Demo](https://t.me/xyz_for_revit/54). |
| 25.12.2026 | [Wall openings](https://t.me/xyz_for_revit/53) creates or updates opening requests in a selected area of a floor plan. |
| 24.12.2026 | [Symbol Legend](https://t.me/xyz_for_revit/52) now supports manual row merging and section sample editing. |
| 24.12.2026 | Right-click the **db** logo to choose where **XYZ** appears on the ribbon. The default is after **Insert**. |
| 23.12.2026 | [PDF Export 2.0](docs/Кнопки/PDF%20вектор.md) adds three modes, mixed sets and a speed or detail choice. Update with **pyRevit → Reload**. |
| 21.12.2026 | Install XYZ from the pyRevit 7.1.0 extension catalogue. |
| 10 Nov 2026 | new button [Declutter Tags](docs/Кнопки/Марки%20без%20наездов.md); [Straight Leader](docs/Кнопки/Прямая%20выноска.md): a click beyond the segment end still gives a straight leader; [Space Volumes](docs/Кнопки/Объёмы.md): a new shared parameter shows up in the list at once |
| Nov 2026 | [Screen Recorder](docs/Кнопки/Запись.md) button (Exchange panel); pyRevit 7.0.0 support |
| 28 Oct 2026 | new button [Fabrication Sketch](docs/Кнопки/Эскиз.md) |
| 21 Oct 2026 | new buttons [Quantities](docs/Кнопки/Количество.md), [Naming](docs/Кнопки/Наименования.md), [Space Volumes](docs/Кнопки/Объёмы.md); common command workflow |
| 20 Oct 2026 | [Schedule to Excel](docs/Кнопки/Посмотреть.md) — version 3 |

[Changes on main](https://github.com/Budzhak/XYZ/commits/main/) · [Release archive](https://github.com/Budzhak/XYZ/releases)

## Troubleshooting

- If the tab is missing, try **pyRevit → Reload**. To reinstall, close Revit, move `XYZ.extension` outside `Extensions` and follow the [installation steps](#installation).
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

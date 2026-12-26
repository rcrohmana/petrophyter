# Petrophyter

**Desktop Petrophysics Application** — A comprehensive tool for well-log analysis and petrophysical calculations, with optional machine-learning tools that always say which values are modelled.

![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)
![PyQt6](https://img.shields.io/badge/PyQt6-6.5+-green.svg)
![License](https://img.shields.io/badge/License-Apache--2.0%20OR%20GPL--3.0-blue.svg)
![Version](https://img.shields.io/badge/Version-2.2.0_(Build_20261226)-orange.svg)

![Petrophyter main window: Data QC, Petrophysics, Log Display, Rock Typing, Diagnostics and Machine Learning open in the sub-window view of the workspace](docs/images/petrophyter-main-window.png)

## Overview

Petrophyter is a PyQt6 desktop application for loading, analyzing, visualizing, and exporting petrophysical well-log data.

Key capabilities include:

- A workspace of tool windows *(new in v2.1.0)*: open only the tools you need, one at a time in tabs or side by side as windows, with the layout remembered (see [The Window menu](docs/user-guide.md#the-window-menu))
- LAS loading, automatic curve mapping, and intelligent multi-file merging
- Multi-well projects: run every well in one click, with parameters set per project, well, and formation zone (including a, m, n, Rw, and Rsh)
- Shale-volume, porosity, water-saturation, Swirr, and permeability calculations
- Archie, Indonesian, Simandoux, Waxman-Smits, and Dual-Water saturation models
- Core-calibrated permeability and statistical core-data validation
- Machine learning *(new in v2.0.0)*: fill gaps in logs, predict permeability and rock types from core, and carry an interpretation to other wells, validated on wells the model has not seen (see [Machine learning](#machine-learning))
- Rock typing from core (RQI/FZI with k-means, or Winland R35), applied to every well through the logs, with permeability, net pay, and HCPV per rock type
- Capillary pressure import (single and multi-well) and saturation-height modelling: J-function fits per rock type, a free water level per well and zone, a second Sw (`SW_SHF`) with a residual against the resistivity Sw, and an option to use it for net pay and HCPV
- Low-resistivity low-contrast (LRLC) pay screening in the LRLC Workbench: a candidate score and flag per sample, an Rt cutoff from the selected Sw model, bulk volume water with a water-free flag and Buckles plot, and a Pickett plot whose wet-point fit can be applied to m and Rw
- Laminated sands, pyrite and clay conductivity in the LRLC Workbench: Thomas-Stieber laminar/dispersed shale split, Hagiwara laminated-sand Rt, a pyrite Rt correction from RHOB and PEF, Qv estimated from shale CEC (calibrated on core CEC), a shoulder-bed guard, a per-zone diagnosis with remedies, and pay before/after the corrections
- Variable cementation and saturation exponents (m and n per sample from porosity and Vsh, the Shell formula for carbonates, a variable-m fit to the Pickett wet points) and a radial invasion correction of Rt from deep, medium and shallow resistivity (step profile, Rmf at formation temperature)
- HCPV and configurable net-pay analysis
- Monte Carlo uncertainty on HCPV and net pay: P90/P50/P10 per field, well, and zone, with histogram, exceedance curve, and tornado
- Formation-top overlays and quality-control diagnostics
- Interactive GPU-accelerated six-track log visualization, plus a Rock Type track when rock typing is on and a Sw SHF overlay with a residual track when saturation-height modelling is on, and the Rt cutoff with shaded LRLC flags, the corrected Rt (laminated sand, pyrite, invasion) with the flushed-zone resistivity, laminar shale volume and baseline Sw when LRLC analysis is on
- Excel, CSV, and LAS export, per well or for all wells with a field summary
- JSON session save and load of the whole multi-well project
- Light and Dark application themes

## Machine learning

New in v2.0.0. The **Machine Learning** tab trains models on the wells of the project. Every tool is optional and nothing is switched on by default: a project that uses none of them calculates as before.

| Task | What the model predicts | How the analysis can use it |
|---|---|---|
| **Log imputation** | NPHI, RHOB, DT, GR or RT from the other curves, as a new curve (`NPHI_ML`) | Per well, the run reads the measured curve where it has a value and the model where it has none |
| **Permeability** | `PERM_ML` from the logs, trained on core permeability | **ML** as the primary permeability; also a permeability source for saturation-height modelling |
| **Rock type** | `ROCK_TYPE_ML` with a score, trained on core rock types | Rock-type propagation by the classifier in place of log cutoffs; core labels take precedence |
| **Interpreted property** | `VSH_ML`, `PHIE_ML`, `PHIT_ML` or `SW_ML`, trained on wells that are already interpreted | Display, QC and export only; it never feeds the analysis |

What keeps a model from being mistaken for a measurement:

- **Tested on other wells.** A model is scored on wells it was not trained on: each well left out in turn, or a blind test on wells you pick. The model card shows the score per well, the comparison with a simple baseline, the range of the training data and every warning.
- **Measured data is never overwritten.** A prediction is a new curve with a flag. A model is kept only after **Register model**, and nothing is written to a well before **Apply to wells…**.
- **Modelled samples are flagged in the results.** `ML_INPUT_FLAG` marks each sample that rests on a filled input and each one outside the range the model was trained on. The summary states how many samples and how much net pay they are.
- **Modelled samples do not calibrate the well.** The shale point, automatic Rw, Swirr and the other whole-well estimates use measured samples only. Gas, pyrite and similar detections are not evaluated on a filled input.
- **Risks are stated.** A filled GR or RT may feed the analysis only with a warning that is repeated in every run that uses it. A modelled RT is not evidence of hydrocarbon.
- **Synthetic curves are marked everywhere.** They are dashed and labelled *(ML)* on the log display. LAS descriptions start with `SYNTHETIC`, and exports name the model in the provenance block and in an **ML Models** sheet.
- **Reproducible.** A session stores the description of each model; retraining on the same data gives the same model.

Four model families are offered: gradient boosting (the default), random forest, ridge regression (not for the rock-type classifier) and nearest neighbours, all from scikit-learn. Monte Carlo uncertainty holds model outputs fixed, so the spread is understated where a result rests on a model; the Uncertainty tab says which outputs were held.

See [Machine Learning](docs/user-guide.md#machine-learning) in the User Guide for the workflow, the validation methods and the limits.

## Quick Start

### Windows installer

Download the latest `Petrophyter_Setup_*.exe` from [Releases](https://github.com/rcrohmana/petrophyter/releases/latest), run it, and launch **Petrophyter** from the Start Menu.

The installer is not code-signed, so Windows SmartScreen may show **Windows protected your PC**. Check the file against `SHA256SUMS.txt` from the same release (`Get-FileHash .\Petrophyter_Setup_*.exe -Algorithm SHA256` in PowerShell), then select **More info → Run anyway**.

### Run from source

Requires Python 3.10 or higher.

```bash
pip install -r requirements.txt
python main.py
```

On the development machine, double-click `run_petrophyter.bat` in the repository root. It launches the app in the `mldl` Conda environment.

See [Installation](docs/installation.md) for dependency versions and complete setup information.

## Basic Workflow

1. **Load data:** Use **File → Open LAS File(s)…** (`Ctrl+O`). Select several files to load several wells at once, or to merge files from the same well.
2. **Configure:** In the Parameters window (`Ctrl+P`), select calculation methods and adjust shale, matrix, fluid, and cutoff parameters.
3. **Analyze:** Run the petrophysical calculations (`F5`), or every well at once (`Ctrl+Shift+R`).
4. **Review:** Inspect logs, crossplots, diagnostics, core validation, rock types, and net-pay results.
5. **Optionally, use a model:** In the **Machine Learning** tab, train a model on the loaded wells, read its model card, register it, apply it to wells, and choose whether the analysis uses it.
6. **Export:** Save the results or session for later use.

See the [User Guide](docs/user-guide.md) for multi-LAS merging, core validation, rock typing, machine learning, session handling, and keyboard shortcuts.

## Documentation

Documentation is organized by topic so every reader can access technical and operational details directly.

| Topic | Contents |
|---|---|
| [Installation](docs/installation.md) | Prerequisites, setup, and dependency versions |
| [User Guide](docs/user-guide.md) | Data-loading and analysis workflows, core validation, rock typing, machine learning, and shortcuts |
| [Supported Data Formats](docs/data-formats.md) | LAS support and complete core/formation column requirements |
| [Calculation Methods](docs/calculation-methods.md) | Equations, models, presets, parameter ranges, net pay, and QC |
| [Visualization and Export](docs/visualization-and-export.md) | Interactive and classic plots, crossplots, and output formats |
| [Session Management](docs/session-management.md) | JSON save/load behavior and persisted parameters |
| [Troubleshooting](docs/troubleshooting.md) | Common loading and calculation problems |
| [Building the Windows Installer](docs/building-installer.md) | PyInstaller and Inno Setup build procedure |
| [Version History](docs/changelog.md) | Complete release history and project origins |
| [Licensing](docs/licensing.md) | Detailed dual-license explanation and third-party notices |

## License

Petrophyter is dual-licensed:

- Core calculation modules may be used under [Apache-2.0](LICENSE-APACHE-2.0).
- The complete application with its PyQt6 interface is distributed under [GPL-3.0](LICENSE-GPL-3.0).

See [Licensing](docs/licensing.md) for the detailed scope, commercial PyQt6 option, and third-party notices.

## Citation

Rohmana, R. C. (2026). *Petrophyter: An Application for Petrophysical Analysis* (Version 2.2.0) [Computer software]. Petrophysics TAU Research Group, Petroleum Engineering, Tanri Abeng University. Supported by GeoPangea Research Group (GPRG).

---

*Built with PyQt6 and Python*

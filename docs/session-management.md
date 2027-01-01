[Back to README](../README.md)

# Session Management

Session management was introduced in v1.1 for project continuity. Since format 2.0 a session stores the whole multi-well project; format 2.1 adds the record of how each well's tops and core data were imported, format 2.2 *(v1.8.0)* adds the rock typing definitions and settings, format 2.3 *(v1.9.0)* adds the Monte Carlo uncertainty setup, format 2.4 *(v1.10.0)* adds saturation-height data, format 2.5 *(v1.11.0)* adds the LRLC settings, format 2.6 adds the settings of the laminated-sand, pyrite, Qv, guard and diagnosis tools of the LRLC Workbench, format 2.7 *(v1.13.0)* adds variable m/n and the radial invasion step, format 2.8 *(v1.14.0)* adds the Rt deconvolution and the elastic flag, and format 2.9 *(v1.15.0)* adds the mark that the mapped RT is invasion corrected.

- **File → Save Session…** (`Ctrl+S`): write the project to the current session file (the one last saved or loaded); the first time, it asks for a file.
- **File → Save Session As…** (`Ctrl+Shift+S`): choose a new file, which becomes the current one *(v1.7.1)*.
- **File → Load Session…:** Re-open the saved wells and restore every parameter scope.
- **Version Compatibility:** Track the session format version.

A format 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8 or 2.9 session stores:

- `global_params`: the project parameters (all the values listed below);
- `zone_params`: project · zone parameters, keyed by zone name;
- `wells`: for each well its key, display name, LAS source paths (and, when merged, the merge step, gap limit and merge-rules version used for that well), curve mapping (including the optional `TVD` curve), analysis mode and formations, well parameters (`overrides`), well · zone parameters (`zone_overrides`), the tops and core file paths with the core depth unit, and the import records `tops_import` and `core_import`;
- `active_key`: the active well;
- `_app_version`: the Petrophyter version that saved the file *(v1.7.1)*.

**Format 2.2: rock typing** *(v1.8.0)*. A session is written as format **2.2** only when rock typing is used, that is, when **Enable rock typing in the analysis** is on or the project holds applied rock-type definitions. A project that never used rock typing is still written as format **2.1**, so a previous version reads it as before. A 2.2 session adds:

- `rock_types`: the applied definitions, the fit scope and method, the settings (reservoir only, minimum PHIE, core labels, overburden factors, and so on), a fingerprint of the core they were fitted on, and the fit report. The definitions are plain numbers, so the parameter hash of a loaded session is the same as before saving and wells are not marked out of date by the round trip;
- in `global_params`: `rock_typing_enabled`, `perm_primary` and `rt_log_perm` (these three are written in every session, at their defaults when rock typing is not used);
- in a well's `overrides`: `perm_primary` and `rt_log_perm` when set for that well.

Core labels used in the log are derived from the core each time, never saved. Results are not saved either, so a loaded session needs a run.

**Window layout.** The session also holds how the tool windows were laid out (the view, the open tools and the place of each window), under the key `workspace_layout`. It does not change the session format number, and a version that does not know the key (2.0.0 and older) opens the session as usual and ignores it.

**Log template and bit size.** The key `log_template` holds the template the log showed, with a copy when it is not a built-in one, so the log looks the same on another computer. A template that cannot be read gives Standard Evaluation and a warning. A well with a bit size entered by hand has `bit_size` (inches). Neither changes the session format number, and a version that does not know them ignores them.

**Opening a 2.2 session in an older version.** A 2.2 session opens in version 1.7.x (and 1.7.0): the rock typing settings and definitions are ignored without a message, the rest of the project loads normally, and a session saved again from that version no longer contains them. **Opening a newer session.** See below.

**Format 2.3: uncertainty** *(v1.9.0)*. A session is written as format **2.3** (at least) when the Monte Carlo setup is *configured*: at least one distribution is enabled on **Parameters → Uncertainty**, or any part of the setup (N, seed, sampling, ranges, modes, the m–n correlation) differs from a fresh project. *(Changed in v1.10.0: until 1.9.x only an enabled distribution counted, so a setup whose distributions were all switched off came back at the defaults after Save and Load. Now the setup is saved even with every distribution off, and loads with every distribution off and Run Uncertainty disabled until you enable one.)* A project that never changed the setup is written as 2.2 (rock typing used) or 2.1, exactly as before, and leaves no trace in the file. A 2.3 session adds the top-level key `uncertainty`:

- `n`, `seed` and `sampling` (`lhs` or `random`);
- `distributions`: for each of `a`, `m`, `n`, `rw`, `rsh`, `vsh_cutoff`, `phi_cutoff` and `sw_cutoff`, the fields `enabled`, `kind` (`triangular`, `normal` or `uniform`), `mode` (`relative` or `additive`), `low`, `mid`, `high` and `sd`. Relative offsets are stored as fractions (0.10 is +10 %);
- `correlations`: a list of `[parameter, parameter, rho]` entries, for example `["m", "n", 0.5]`; empty when the m–n correlation is 0.

The Monte Carlo **result is not saved**. The seed, N, sampling and ranges are saved, so loading the session and running **Run → Run Uncertainty…** gives the same numbers. A session from before 1.9.0 has no `uncertainty` key: it loads with the default setup (nothing enabled, N 300, seed 12345, Latin hypercube) and behaves as before. The distributions are not part of the well parameters, so changing them never marks a well out of date.

**Opening a 2.3 session in an older version.** Version 1.8.0 and older read the file with the compatible fields: the `uncertainty` key is ignored without a message, and a session saved again from that version no longer contains it.

**Format 2.4: saturation height** *(v1.10.0)*. A session is written as format **2.4** only when the project holds saturation-height content: saturation-height modelling is switched on, a fit has been applied, a well has Pc data, or a well has a fluid contact. Otherwise it is written as 2.3, 2.2 or 2.1 as before. A session is written with the highest format that any of its features needs. A 2.4 session adds:

- the top-level key `shf`: the saturation-height settings (enabled, use for pay, porosity and permeability source, fallback, rock-type source, fit weighting, minimum Pc, the fluid densities and the `σ cosθ` values) and the applied fits with their parameters, basis (`core_pc` or `log`) and number of samples and points;
- in each well: `pc_path` (the Pc file), `pc_import` (the import record: the file well name and spellings, columns, delimiter, sheet, depth unit, Pc unit and system, porosity scale) and `pc_sha256` (the fingerprint of the Pc file, in the well's `hashes` like the tops and core files), and `shf_contacts` (the datum, the typed KB, the default contact and the contact of each zone, each with its depth, fluid and optional water density).

The fits are saved with the session and the raw Pc points are not: the Pc file is read again on load. The Pc import record is replayed exactly like the tops and core records, so a manual well assignment or column choice survives; if the stored record no longer matches the file, the file is matched by well name and a note says so. A Pc file that changed since the session was saved loads with the same *hash differs* note as other files. When the Pc file is not found, the well loads with the note **Pc file not found; fits kept, plots without points**: the stored fits and contacts still apply and the run still works, only the Pc points are missing from the plots. The contacts and fits are part of the well parameters, so editing them marks the wells out of date, but loading the session does not.

**Opening a 2.4 session in an older version.** Version 1.9.x and older open the file as a 2.x session and ignore the saturation-height keys without a message: the rest of the project loads, and a session saved again from that version no longer contains the saturation-height data (the settings, fits, contacts and Pc file paths). Sessions of format 2.3 and older have no `shf` key and load with saturation-height modelling off.

**Format 2.5: LRLC** *(v1.11.0)*. A session is written as format **2.5** only when an LRLC setting is used: any LRLC setting, threshold or auxiliary curve role differs from a fresh project. From v2.1.0 the screening is always on and is not a setting: the key `lrlc` is written to every session, and a session that changes nothing else of LRLC keeps its lower format number. A session saved with LRLC off by an earlier version opens with the screening on, and its wells show as out of date until they are run (the run adds the screening columns and changes no other result). Changing only a plot option of the Pickett or Buckles tabs does not count. Otherwise the session is written as 2.4 or lower as before. A 2.5 session adds:

- the top-level key `lrlc`: the screening indicators, whether the Rt cutoff is on, the Swirr column of the movable-water flag, the thresholds and Rt correction settings at the project default and project zone levels, and the options of the Pickett and Buckles plots;
- in each well, only when set: `lrlc` (the thresholds and Rt correction settings at the well default and well zone levels) and `lrlc_curves` (the auxiliary curve roles you assigned, including **Not used**; roles left on automatic are found again from the curve names on every run and are not stored).

Results, the candidate tables and the manual wet-point boxes of the Pickett tab are not saved. The values written by **Apply m**, **Apply m and Rw** or **Apply Rw** are ordinary well and well-zone parameters and are saved with them. The LRLC settings are part of the parameter hash, so a loaded session is not marked out of date by the round trip.

**Opening a 2.5 session in an older version.** Version 1.10.x and older open the file as a 2.x session and ignore the LRLC keys without a message: the rest of the project loads, Sw and pay are computed exactly as they would be here with LRLC off or with no Rt correction step (the same values), the LRLC columns are absent, and a session saved again from that version no longer contains the LRLC settings.

**Format 2.6: laminated sands, minerals and Qv.** A session is written as format **2.6** only when the project uses one of these LRLC settings:

- a block of settings that differs from a fresh project: Thomas-Stieber, pyrite, Qv, shoulder-bed guard (the guard on, its default, does not count) or diagnosis thresholds;
- a per-zone value of the laminated-sand, pyrite or Qv tools (end-points `phi_max` and `phi_sh`, Vlam source and constant, Hagiwara limits, Sw basis, pyrite and Qv settings) at any level (project default, project zone, well default or well zone);
- the `laminated` or `pyrite` step in the Rt steps of any level;
- a mapped RT curve marked shoulder-bed corrected, saved in the well's `lrlc_curves`.

The session is written with the highest format that any of its features needs, so a 2.6 session may also hold rock typing, Monte Carlo, saturation-height and the 2.5 LRLC content. The ladder, from highest to lowest, is: 2.6 (these settings), 2.5 (LRLC enabled or configured), 2.4 (saturation height), 2.3 (uncertainty), 2.2 (rock typing), 2.1. A project that uses LRLC only for screening, the Rt cutoff, Pickett or Buckles is still written as 2.5. The 2.6 keys are inside the `lrlc` key (the new blocks `thomas_stieber`, `pyrite`, `qv`, `guard` and `diagnosis`, and the new values in `params`) and inside the `lrlc` and `lrlc_curves` keys of each well; no new top-level key is added. Results, class counts, diagnosis and the validation are not saved.

**Opening a 2.6 session in an older version.** Version 1.11.0, which writes 2.5, loads a 2.6 session as a newer minor format: the settings it does not know are dropped, with the note given below, and the laminated-sand, pyrite, Qv and guard settings are lost if the session is saved again from it. Older versions ignore all the LRLC keys, as described for 2.5. Opening a 2.5 or older session here loads with the new tools at their defaults (Thomas-Stieber and pyrite off, guard on).

**Format 2.7: variable m/n and radial invasion** *(v1.13.0)*. A session is written as format **2.7** only when the project uses one of these LRLC settings:

- a zone in variable m/n **Curve** mode, at any level (project default, project zone, well default or well zone);
- the `invasion` step in the Rt steps of any level;
- any stored value of the other variable m/n and invasion settings at any level: the m model and coefficients, the Shell confirmation, the n model and coefficients, the porosity source, the tool, diameters, exponent and RXO use, the diameter limits, the contrast and rms limits, `Rmf` and its temperature;
- a project-level `variable_mn` block (clip range, clipping warning share, fit options) or `invasion` block (Rt bounds, work chunk, iteration limit) that differs from its default.

A project that uses neither feature is written as 2.6 or lower, as before. The ladder, from highest to lowest, is now 2.7, 2.6, 2.5, 2.4, 2.3, 2.2, 2.1. The new settings are inside the `lrlc` key (the new blocks `variable_mn` and `invasion`, and the new values in `params`) and inside the `lrlc` key of each well; no new top-level key is added. Fit proposals, the plots, the header proposal and the results are not saved. The settings are part of the parameter hash, so editing them, or applying a fit, marks the wells out of date, and a loaded session is not marked out of date by the round trip.

Loading is tolerant: a setting of the wrong type returns to its default, an unknown key is dropped, and coefficients of the wrong length or with values that are not numbers return to the defaults, with a warning at the next run.

**Opening a 2.7 session in an older version.** Version 1.12.x loads a 2.7 session as a newer minor format, with the note given below, and ignores the new settings: every zone is calculated with its constant `m` and `n`. The `invasion` step is not known there; it is dropped from the Rt steps with a message, so the Sw models read the measured Rt, or the output of the other steps. A session saved again from that version no longer contains the variable m/n and invasion settings. Opening a 2.6 or older session here loads with variable m/n in Scalar mode and no invasion step.

**Format 2.8: Rt deconvolution and the elastic flag** *(v1.14.0)*. A session is written as format **2.8** only when the project uses one of these LRLC settings:

- the elastic flag switched on (the project-level `elastic` block differs from its default);
- the `decon` step in the Rt steps of any level;
- any stored value of the deconvolution settings (keys that start with `dec_`: reference curve, tool, response width and type, smoothing, edge threshold, minimum contrast and bed thickness, window and overlap, solver, smoothing weight, noise, output, change limit, misfit warning, and the boundary edits with their tolerance) or of the elastic settings (keys that start with `el_`: baseline mode and window, shale and water intervals, the Vsh and Sw limits, the trend scope and its minimums, the AI and Vp/Vs drops, and the mode) at any level.

A project that uses neither feature is written as 2.7 or lower, as before. The ladder, from highest to lowest, is now 2.8, 2.7, 2.6, 2.5, 2.4, 2.3, 2.2, 2.1. The new settings are inside the `lrlc` key (the `elastic` block, `decon` among the Rt steps and the new values in `params`) and inside the `lrlc` key of each well; no new top-level key is added. The boundary edits are lists of depths and the intervals are lists of two numbers. The proposal of the Rt deconvolution page, the reference curve data and the results are not saved. A value of the wrong type or outside its allowed range returns to its default when the session is loaded.

**Opening a 2.8 session in an older version.** Version 1.13.0 loads a 2.8 session as a newer minor format, with the note given below, and ignores the new settings. The `decon` step is not known there: it is dropped from the Rt steps with a message, so a well that used the deconvolution is calculated without it, and its Sw reads the measured Rt or the output of the other steps. The elastic flag is not computed. A session saved again from that version no longer contains the deconvolution and elastic settings. Opening a 2.7 or older session here loads with the deconvolution and the elastic flag off.

**Out of date after the upgrade.** The new settings are part of the parameter hash. A well with LRLC switched on, loaded from a session saved by v1.13.0 or older, therefore shows as out of date once; running it again gives the same numbers, because both features are off. Wells without LRLC are not affected.

**Format 2.9: the invasion-corrected mark** *(v1.15.0)*. A session is written as format **2.9** only when a well has its mapped RT marked **invasion corrected** (the check on the Overview page of the LRLC Workbench). The mark is stored as `RT_IC` in the `lrlc_curves` of that well, beside the shoulder-bed mark `RT_SBC`; no new top-level key is added. Two other settings of this version do not raise the format: the confirmation of the saturation-height fluid values (`fluids_confirmed` inside the `shf` key, written only when it is true) and the settings of the resolved-bed rule of the guard (`exclude_resolved`, `edge_ft`, `min_frac` inside the guard block, written only when they differ from their defaults). A session that uses none of them is written exactly as in v1.14.0. The ladder, from highest to lowest, is now 2.9, 2.8, 2.7, 2.6, 2.5, 2.4, 2.3, 2.2, 2.1.

**Opening a 2.9 session in an older version.** Version 1.14.0 loads a 2.9 session as a newer minor format, with the note given below, and drops the mark. It then applies the radial invasion step to that RT again. It also ignores the fluid confirmation (the badge on the Saturation-Height tab shows again) and the resolved-bed settings.

**Sessions from a newer Petrophyter.** Petrophyter refuses a session whose format major version is higher than the one it writes (3.0 or 9.0, when this version writes 2.x). It shows the message **This session was saved by a newer Petrophyter (format X.Y). Update Petrophyter to open it.** with the format of the file in place of X.Y, and changes nothing in the open project. Without this guard, such a file would be read as an old parameter-only session. Sessions of format 1.x, 2.0, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9 and 2.11 all load (2.10 is not used).

**A newer minor format** *(v1.11.0)*. A session of the same major version but a higher minor (for example 2.9 opened by a version that writes 2.8) still loads. Settings this version does not know are dropped, and the notification banner of the restore adds the note **This session was saved by a newer Petrophyter (format X.Y); settings this version does not know were not loaded.** Saving the project again writes the settings this version knows.

**Sessions from 1.7.1 and older** *(v1.7.2)*. Version 1.7.2 corrects several calculations (porosity,
Dual-Water and Waxman-Smits Sw, auto Rw, pay thickness and averages; see the
[v1.7.2 release notes](releases/v1.7.2.md)). A session saved by 1.7.1 or older, or without `_app_version`,
loads with the new defaults and a note in the load banner: "Saved by Petrophyter 1.7.1. Calculations changed
in 1.7.2 …; Run to see the corrected results." Results are never stored in a session, so every well is out of
date until you run the analysis. The corrections are not options and there is no legacy mode; the only way
back to a previous number is a setting such as **D-N combination: RMS**, which reproduces the old PHIT.
The new parameters `dn_combination`, `gas_crossover_min`, `gas_vsh_max` and `vsh_primary_method` are saved with
the other parameters; version 1.7.1 and older ignore them.

**Merged wells** *(v1.7.1)*. Each merged well keeps its own merge step and gap limit, so a project with wells merged at different steps restores each one as it was merged. Sessions saved by v1.7.0 and older stored the last merge step of the project for every merged well; such wells are merged again under the v1.7.1 rules (no edge extrapolation, resistivity interpolated in log10) with that step, and a banner note names the step and the row count. If a merged well's row count looks wrong, import it again with **Merge LAS Files**.

Loading a 2.0, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8 or 2.9 session replaces the loaded wells: the LAS, tops, core and Pc files are read again from their paths. Wells whose files are missing are skipped, and all notes appear in one banner. The wells are rebuilt in the background: the window stays responsive and the status bar shows the progress, for example `Restoring 3 of 10: BKS-03`. While it runs, opening files, Save Session, Merge LAS Files, Run Analysis and Run All Wells are unavailable ("Unavailable while a session is loading"). **New Project** or another **Load Session…** cancels the restore and leaves no partial project. If the restore fails, or every well in the file is skipped, the project that was open stays as it was and a warning banner says why *(v1.7.1)*.

**Source fingerprints** *(v1.7.2)*. When a file is loaded, Petrophyter computes its SHA-256 hash and size from the bytes it reads. The session stores them next to the paths: `source_fingerprints` for each well (one entry per LAS file, so a merged well has one per file), and `tops_sha256` and `core_sha256` for the tops and core files. Saving never reads the files again. The `sources` list is unchanged, so an older version still opens the session.

When you load a session, each file is compared with its stored hash before the well is rebuilt:

- **Same hash.** The well loads as before.
- **Changed.** The file is still read, and the banner says `a.las changed since the session was saved (hash differs); results will differ from the saved project`. The well needs a run, as every restored well does.
- **Missing.** Petrophyter asks you to locate the file (`Locate a.las…`). Pick the file where it is now. A file with the same hash loads with no note; a different file loads with the *changed* note. **Cancel** skips the file, and the well is skipped with a note, as in earlier versions. The folder you pick is tried first, without asking, for the other missing files of the same session.

A session saved by v1.7.0 or v1.7.1 has no hashes: it loads as before, with no note and no prompt.

**Import records.** When tops or core data were assigned to a well from a multi-well file, the well stores a `tops_import` or `core_import` record: the file well name and its spellings, the columns that were used, the delimiter, decimal mark and encoding that were detected, the sheet, the depth unit, the fill-down setting, the last-formation rule and, for core data, the porosity scale. Loading the session replays the record exactly, so a manual choice such as mapping the file well `BKS-1` to the loaded well `BKS-01`, a column picked by hand, or a depth unit chosen in the dialog survives. If the file no longer holds any of the stored spellings, or the replay fails, Petrophyter falls back to matching the file by well name and adds a note to the banner. A 2.0 session has no records and always matches by name. A well whose tops or core file was loaded without a well column has no record. Results are not stored, so restored wells need a run (**Run → Run All Wells**).

Project parameters include:

- Analysis mode and formations
- All VShale, porosity, water-saturation, and permeability parameters
- Archie coefficients and lithology settings
- Cutoff values
- Gas-correction settings *(v1.1)*
- Rw and Rsh values with their Auto/Manual modes *(session format 1.4)*
- Temperature settings: correction on or off, surface temperature, gradient and its Auto mode, Rw reference temperature, temperature datum depth, Rsh reference temperature, and Waxman-Smits B from temperature. Older sessions load with the datum at 0, no Rsh reference temperature, and B from temperature off, which reproduces their results.
- Merge and core settings

The current session format version is **2.9** (written only when a mapped RT is marked invasion corrected; otherwise **2.8** when the Rt deconvolution or the elastic flag of the LRLC Workbench is used, **2.7** when variable m/n curves or the radial invasion step are used, **2.6** when the laminated-sand, pyrite, Qv, guard, diagnosis or shoulder-bed settings are used, **2.5** when the LRLC analysis is used, **2.4** when the project holds saturation-height content, **2.3** when the uncertainty setup is configured, **2.2** when rock typing is used, or **2.1**). Format 2.0 and 2.1 files still load, with rock typing off, with name matching for tops and core data. Format 1.x files still load: they hold parameters only, which are applied to the project (and, when a well is loaded, to its Rw, Rsh, and GR baseline as well values), and the loaded wells stay in place. Version 1.4 added `rw_mode` and `rsh_mode` (`"auto"` or `"manual"`). Older files without them load as follows: `rw_mode` is `"auto"` when the saved Rw is 0.01 or lower and `"manual"` otherwise, and `rsh_mode` is `"auto"`.

**Lithology presets.** A named lithology preset at a well, zone, or well · zone scope now supplies a, m, and n at that scope. When an older session holds explicit a, m, and n entries equal to the preset's values at the same scope, loading removes those entries and keeps the preset, so later changes of the preset flow down. A note in the load banner reports it. Entries that differ from the preset stay explicit, and the project-level values are not touched.

**Unsaved changes** *(v1.7.1)*. An asterisk at the start of the window title marks changes since the last save or load. Closing the window, loading a session, or starting a new project with unsaved changes asks Save, Discard, or Cancel. Loading a session clears the mark; New Project clears it and forgets the current file. Loading a format 1.x session (parameters only) leaves the project unsaved with no current file, so Save asks for a new file instead of overwriting the old one. The mark and the current file are not stored in the session.

A session never restores results. After loading a 1.x session, wells whose effective parameters changed are marked out of date until you run the analysis again.

## Workflow

1. Configure all parameters as needed in the Parameters window (**Parameters → Parameters Window**).
2. Choose **File → Save Session…** (`Ctrl+S`) to export them to JSON.
3. Choose **File → Load Session…** (`Ctrl+Shift+O`) later to re-open the project, then **Run → Run All Wells** (`Ctrl+Shift+R`).

See the [User Guide](user-guide.md#sessions) for how sessions fit into the overall workflow.

**Format 2.11: machine-learning models.** A session is written as format **2.11** only when the project holds a registered model or a setting that uses one. It then stores the description of each model (task, target, features, training wells, settings, validation scores) under `ml`, and per well which filled curves the analysis takes. The trained models themselves are **not saved**: after loading, the models show **Out of date: retrain** and the load banner offers to retrain them. A project without models is still written in its 2.x format, so older versions open it as before. Format 2.10 is not used.

**Opening a 2.11 session in an older version.** Versions 1.11.0 to 1.15.0 load it as a newer minor format, with the note given above, and drop the model descriptions and the per-well choice of filled curves; versions 1.8.0 to 1.10.0 do the same without a note. The older version then runs on the measured curves alone: where a model fed the analysis (a filled curve, ML rock types, ML permeability), its results differ from those of this version. Saving the session there writes it without the models.

**Format 2.12: deviation survey, the vertically enhanced mark and the wider Monte Carlo setup.** A session is written as format **2.12** only when a well has a deviation survey, the Monte Carlo setup uses what came with this format (below), or a well marks its mapped deep curve as already vertically enhanced (`RT_VE` in the curve marks of the well; an older version ignores the mark, so its guard does not drop the Rt deconvolution). With a survey, the well then stores `deviation_survey`: the stations (measured depth in feet, inclination, azimuth), the tie-in, whether the computed TVD is used, and the name and fingerprint of the file. The stations are in the session itself, so the survey file is not needed to open it.

In the `uncertainty` key, format 2.12 adds rows of `distributions` for `rho_matrix`, `rho_fluid`, `rho_shale`, `nphi_shale`, `nphi_matrix`, `gr_min`, `gr_max` and `temp_gradient` (only those that differ from the default), `per_well` in a row whose **Per well** mark was changed, `well_draws` (`independent` or `correlated`; absent when shared) and `well_rho`. An older version ignores these, so its Monte Carlo result differs.

**Format 2.13: log conditioning.** A session is written as format **2.13** only when a well uses a step of Conditioning. The well then stores `conditioning`: `core_shift` (the shift in feet, positive deeper, and the intervals with their own), `bad_hole` (the rules that are on, their limits, the limits of zones, a chosen correction curve, and whether the statistics leave bad hole out) and `despike` (for each curve made: its name, the measured curve, the window, threshold and widest spike in feet, log10, and median or blank). These are settings, not data: the curves are made again from the LAS files, and the core is shifted again from the core file. A part that cannot be read, or whose curve is no longer in the files, is left out with a note.

**Opening a 2.13 session in an older version.** An older version loads it as a newer minor format, with the note given above, and drops the conditioning: nothing is flagged or left out, the core is at the depths of its file, and a mapping to a despiked curve such as `RHOB_DSP` is replaced by the measured curve, with a note.

**Opening a 2.12 session in an older version.** Versions 1.11.0 to 2.2.0 load it as a newer minor format, with the note given above, and drop the survey, the `RT_VE` mark and the 2.12 part of the Monte Carlo setup. A deviated well without a TVD curve is then computed on measured depth, with the deviation warning when its header or an inclination curve shows it.

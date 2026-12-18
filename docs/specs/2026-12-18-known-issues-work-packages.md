# Spec: work packages for the largest known issues

- **Date:** 2026-12-18
- **Baseline:** v1.15.0 (Build 20261115), commit `f1bf8d5`
- **Status:** draft for the owner's review
- **Source:** the *Known issues* section of `docs/releases/v1.15.0.md`

## 1. Purpose

v1.15.0 ships with a list of known issues. This spec turns the largest of them into work packages
that can be built and released one at a time. Each package states the problem, the scope, the design,
what is left out, and the criteria for calling it done.

**This spec is not tied to a version.** No package is assigned to a release number. Wherever a
package needs a version-dependent value, the text says "the release that ships this package", "the
next session format number" or `*(vX.Y.Z)*` as a placeholder. Fill these in when the package is
scheduled, not before. The packages are independent unless section 4 says otherwise, so they can ship
together, apart, or in a different order.

## 2. Packages at a glance

| ID | Package | Known issue it closes | Changes results | Size |
|---|---|---|---|---|
| P0 | Tolerance in the exponent tests | (test suite, not a known issue) | No | Very small |
| A | TVD from a deviation survey | Depth and deviation | Yes, for deviated wells without a TVD curve | Medium |
| B | Fuller uncertainty | Uncertainty, first two bullets | Yes, the Monte Carlo spread only | Medium to large |
| C | Reference verification | References | No | Small |
| D | Installer on a clean PC | Installer, first bullet | No | Small, needs a Windows PC |
| E1 | Array-induction detection for the deconvolution | Deconvolution, second bullet | No (a warning) | Small |
| E2 | Tool presets from published values | Deconvolution first bullet, invasion presets | Only where a new preset is chosen | Medium |
| E3 | A fit for `n` | LRLC corrections, variable-m bullet | Only where the fit is applied | Medium |
| E4 | Laminated check on real wells | LRLC corrections, laminated bullet | Possibly, see E4 | Medium, needs data |

Known issues not covered here stay known issues: the pressure-gradient free water level, per-rock-type
fits with per-zone definitions, the rock-typing items, Thomas-Stieber in gas zones, the step-profile
invasion model, Gassmann substitution in the elastic flag, and HCPV as a volume.

## 3. Rules for every package

These are the rules the last releases followed. A package is not done until it meets them.

1. **Existing results do not change unless the user opts in**, or the change is listed under
   *Calculation changes* in the release notes with three parts: what changed, what it changes for the
   user, which wells are affected.
2. **The golden reference cases keep their results.** A case may gain messages. A case whose numbers
   change needs a line in *Calculation changes*.
3. **Parameter hashes stay stable across the upgrade.** A new setting enters the hash only when it
   differs from its default (the rule `tests/test_params_hash_upgrade.py` pins). No well shows as out
   of date because of the upgrade alone, unless the release notes say so.
4. **The session format number rises only for sessions that use the new setting.** A session that
   does not use it is written exactly as before. The previous release must open the new format with
   its usual notice; the release notes say what that release then does without the setting.
5. **Every new message has an issue code** in `modules/issue_codes.py` with a severity and a group.
6. **Calculation modules stay free of Qt** (`modules/`); the service layer and the UI call them.
7. **Limits are stated at the control**, and each method has its entry in the Methods panel with
   equations, assumptions, limits and references. A reference that is not checked against its record
   is marked *to verify*.
8. **Documents are updated in the same change**: `docs/calculation-methods.md`, `docs/user-guide.md`,
   `docs/session-management.md` when the session changes, `docs/data-formats.md` when a file format is
   read, the changelog and the release notes. `tests/test_docs_current_ui.py` must pass.
9. **UI follows `docs/design.md`**; `tests/test_design_compliance.py` must pass.
10. **The full suite passes**, including the tests marked `slow`, on the release PC before a release.

## 4. Order and dependencies

- P0 has no dependency and unblocks a green suite on any machine. Do it first.
- A, B, C, D and E1 are independent of one another.
- B depends on A in one point only: if depth uncertainty is ever added (it is left out here), it
  needs A's TVD source.
- E2 should follow C for the references it cites, or mark them *to verify*.
- E4 needs real wells with known laminated intervals. It cannot start without the data.

A suggested order, by effect on real wells: P0, A, C, D, E1, B, E2, E3, E4. The owner decides.

---

## P0. Tolerance in the exponent tests

**Problem.** `tests/test_sw_array_exponents.py` requires the Sw from scalar exponents and from
constant arrays to be bit-identical (`np.array_equal`). With the PyPI wheel of numpy 2.5.3 on Linux,
14 of its cases fail on differences of 1 to 2 units in the last place (1.1e-16 to 2.2e-16) in the
Archie, Waxman-Smits and dual-water models. The lock file pins numpy 2.5.1, and the release
environment uses MKL builds, where the suite passes.

**Scope.** Replace the bit comparison in `_same` with a comparison that keeps the NaN pattern exact
and allows a relative difference of 1e-12 on finite values. Nothing else in the test changes.

**Out of scope.** Changing the Sw code so both paths give identical bits.

**Done when**
- the 14 cases pass with numpy 2.5.1 and 2.5.3, on Windows and on Linux;
- a deliberate error of 1e-9 in one model still fails the test (checked once by hand);
- the NaN positions are still compared exactly.

---

## A. TVD from a deviation survey

**Problem.** A deviated well needs a mapped TVD curve. Without one, heights above the free water
level and the formation temperature are computed on measured depth. Since v1.15.0 the run warns when
the header or an inclination curve reads 5 degrees or more, but it cannot compute the TVD.

**Affected code.** `resolve_tvd` and `header_deviation_degrees` in `modules/param_scopes.py`;
`_tvd_source` and its three callers in `modules/pipeline.py` (temperature, LRLC temperature,
saturation height); `modules/las_parser.py` for the inclination curve names; the Curve Mapping UI.

### Design

**A.1 Two new TVD sources**, below the existing ones in priority:

| Priority | Source | Kind | Status |
|---|---|---|---|
| 1 | A mapped TVD curve | `curve` | exists |
| 2 | The depth index when the log is on TVD | `index` | exists |
| 3 | A deviation survey imported for the well | `survey` | new |
| 4 | An inclination curve in the LAS (`DEVI`, `DEV`, `INCL`, `HDEV`, `DEVIATION`, `INCLINATION`), with an azimuth curve when one is mapped | `inclination` | new |
| 5 | Measured depth, assumed vertical | `md` | exists |

A mapped TVD curve always wins. Sources 3 and 4 are used only when the user switches the computed
TVD on for the well; the switch is off by default (rule 1). With it off and a survey or inclination
curve present, the v1.15.0 warning gains one sentence that names the switch.

**A.2 Method.** Minimum curvature between survey stations:

- dogleg `β = arccos(cos(I2 − I1) − sin I1 · sin I2 · (1 − cos(A2 − A1)))`
- ratio factor `RF = (2/β) · tan(β/2)`, and `RF = 1` when `β` is below 1e-6 rad
- `ΔTVD = (ΔMD / 2) · (cos I1 + cos I2) · RF`

Without azimuth, `A2 = A1` is assumed, so `β = |I2 − I1|`. The run says so in an info line: the TVD
is then exact for a well that turns in one vertical plane and slightly too deep otherwise.

**A.3 Tie-in.** The first station needs a TVD. Rules, in order: the tie-in the user enters (MD, TVD);
else MD = TVD = 0 at the depth reference when the survey starts at or above 100 ft MD; else the first
station is taken as vertical from surface, with a warning that names the depth.

**A.4 Sampling.** The survey TVD is interpolated to the log depths with the minimum-curvature arc
between stations, not linearly in TVD. Log samples above the first or below the last station are
extrapolated along the last inclination, counted in `extrapolated_fraction`, and warned when they are
more than 5 % of the samples (the existing field of the TVD source).

**A.5 Survey import.** A table (CSV, TXT, XLSX through `modules/table_reader.py`) with MD,
inclination and optionally azimuth. Units: depth in ft or m, following the existing depth-unit
handling; angles in degrees. Multi-well files are matched to wells by the existing well matcher. The
survey is stored in the session.

**A.6 Checks at import and at run**
- MD strictly increasing after sorting; duplicate stations dropped with a note.
- Inclination within 0 to 180 degrees, azimuth within 0 to 360; rows outside are rejected with a
  count.
- Inclination in radians or grads is suspected when the maximum is below 3.2 and the header reports a
  deviation above 5 degrees: a warning, no automatic conversion.
- A station spacing above 500 ft gives an info line, since minimum curvature then smooths real
  doglegs.
- A dogleg severity above 10 degrees per 100 ft gives a warning that names the depth: it is usually a
  bad station.

**A.7 Where the computed TVD is used.** Exactly where the TVD source is used today: saturation-height
heights, formation temperature, LRLC formation temperature. Net pay thickness, HCPV and depth
increments stay on measured depth. This is unchanged and is stated in the method text as a limit
(true vertical thickness is a separate item, section A, *Out of scope*).

**A.8 Output.** A `TVD_CALC` column in the results when the computed TVD is used, with LAS unit and
description, offered on the depth track of both log displays, and carried in the exports. The
saturation-height summary and the temperature provenance already carry `tvd_source`; they now read
*Survey (minimum curvature, N stations)* or *Inclination curve DEVI (no azimuth)*.

**A.9 Session.** The survey table, the tie-in and the switch. The next session format number, written
only for sessions where a well has a survey or the switch on (rule 4). The previous release opens it
without the survey and computes on MD with its existing deviation warning.

### Out of scope
- True vertical thickness and true stratigraphic thickness for pay and HCPV.
- Northing, easting and well-path display.
- Tops and core depths given in TVD being converted to MD (the existing TVD warnings stay).
- Survey formats of specific vendors beyond a plain table.

### Done when
- A vertical survey (all inclinations 0) gives TVD = MD to 1e-9 ft.
- A constant 30 degree survey gives `TVD = MD · cos 30°` to 1e-6 ft.
- A build-and-hold path with a published worked example matches its TVD to 0.01 ft; the reference of
  the example is in the registry.
- On the synthetic deviated well of `tests/synth_deviated.py`, the saturation-height Sw from the
  computed TVD equals the Sw from the true TVD curve to 1e-6, and differs from the MD result.
- With the switch off, every existing reference case and every existing test gives the same numbers.
- The priority table of A.1 is tested case by case, including a mapped TVD curve winning over a
  survey.
- Each check of A.6 has a test with the message text.
- A session with a survey round-trips, and the previous release's loader path (the unknown-settings
  notice) is tested.

### Open questions for the owner
1. Should the computed TVD be on by default for a new well when a survey is imported? This spec says
   off (rule 1); on is defensible because importing a survey is itself an opt-in.
2. Is the inclination-curve source (kind `inclination`) wanted in the first version, or the survey
   only?
3. Should the 5 % extrapolation limit be a setting?

---

## B. Fuller uncertainty

**Problem.** The Monte Carlo run varies `a`, `m`, `n`, `Rw`, `Rsh` and the three cutoffs. The porosity
inputs, the GR baseline, temperature and depth are held, so the P90 to P10 spread is understated. One
draw applies to every well and zone, so wells are perfectly correlated.

**Affected code.** `modules/uncertainty.py` (`PARAM_ORDER`, `BOUNDS`, `freeze_well`, `evaluate`,
`run_monte_carlo`), `services/uncertainty_service.py`, the Uncertainty tab.

**Constraint from the current design.** `freeze_well` runs the pipeline once and keeps Vsh and PHIE
per segment. Saturation parameters rerun the saturation stage; cutoffs rerun the pay flags only. A
porosity or GR parameter invalidates the frozen Vsh and PHIE, so it needs a third, more expensive
class.

### Design

**B.1 New parameters**, all off by default (rule 1: a config without them gives the same draws and
the same statistics as today, bit for bit, for the same seed).

| Parameter | Mode | Class | Notes |
|---|---|---|---|
| Matrix density | additive, g/cc | porosity | per lithology scope, as resolved |
| Fluid density | additive, g/cc | porosity | |
| Shale density point | additive, g/cc | porosity | |
| Shale neutron point | additive, v/v | porosity | |
| NPHI matrix offset | additive, v/v | porosity | |
| GR clean baseline | additive, API | shale | |
| GR shale baseline | additive, API | shale | |
| Temperature gradient | relative | saturation | acts through Rw at temperature and the LRLC terms that use it |

The gas correction stays unvaried; it is a switch, not a number. Depth stays unvaried and remains in
the list of things not varied.

**B.2 Class "porosity and shale".** For a realisation that varies any of these, the kernel recomputes
Vsh and porosity for the segment and then runs the saturation and pay stages as today. To keep the
cost bounded, the recomputation calls the same functions the pipeline calls, on the captured inputs,
never the whole pipeline. Parameters of the other classes keep their current fast path, and a run
that varies none of the new parameters does not pay for them.

**B.3 Bounds and suggested ranges.** Each new parameter gets a hard bound in `BOUNDS` and a triangular
suggested range. Proposed suggested ranges: densities ±0.02 g/cc, shale points ±0.03, NPHI matrix
±0.01, GR baselines ±10 API, temperature gradient ±15 %. These are design defaults and are stated as
such at the control.

**B.4 Per-well draws.** A project setting with three values:

- **Shared** (today): one draw applies to every well.
- **Independent**: each well has its own draw for the parameters marked "per well".
- **Correlated**: one shared draw and one per-well draw, mixed with a correlation `ρ` between 0 and 1
  that the user sets (`ρ = 1` equals Shared, `ρ = 0` equals Independent).

Which parameters are "per well" is a column in the distribution table. Default: `Rw`, `Rsh`, the GR
baselines and the shale points per well; `a`, `m`, `n`, the matrix and fluid densities and the
cutoffs shared, because they are rock and convention properties rather than well properties. The
seed derivation per well uses the well key, so adding a well does not change the draws of the others.

**B.5 Sampling.** Latin hypercube stays the default. With per-well draws the number of dimensions
grows with the number of wells; the convergence warning (`CONVERGENCE_TOLERANCE`) already covers this
and is kept. The default number of realisations follows the owner rule in the module (300, or 500
when the ten-well Simandoux run stays within 30 s); this package measures it again and records the
result in the release notes.

**B.6 Tornado.** The new parameters get their bars. The title and its limit (one parameter at a time)
stay. With per-well draws the tornado still moves a parameter for all wells together, and says so.

**B.7 Texts.** `NOT_VARIED` loses what is now varied and keeps depth, the gas correction and whatever
the LRLC chain freezes. The tab's Shared / Independent / Correlated control states its assumption in
one line.

**B.8 Session.** The new distributions and the per-well setting are stored in the uncertainty block.
The next session format number only when one of them is used (rule 4).

### Out of scope
- Depth and contact uncertainty.
- Varying the saturation-height Sw where it is used for pay.
- Varying the frozen LRLC terms (deconvolved Rt, invasion-corrected Rt, Thomas-Stieber Vlam).
- HCPV as a volume with area and its uncertainty.
- Interaction terms in the tornado (Sobol indices).

### Done when
- With all new parameters off and draws Shared, the result of every existing uncertainty test is
  unchanged for the same seed.
- For each new parameter, a realisation at offset 0 reproduces the deterministic result of the well
  to 1e-9.
- For each new parameter, a realisation at a fixed offset equals a deterministic run with that
  parameter changed by the same amount, to 1e-9. This is the test that the kernel recomputes what the
  pipeline computes.
- Independent draws give a field P90 to P10 range no wider than Shared draws on a synthetic field of
  five identical wells, and `ρ = 1` reproduces Shared exactly.
- Adding a sixth well leaves the per-well draws of the first five unchanged.
- The ten-well timing run is measured and stays within the 30 s rule at the default realisation
  count, or the default is lowered and the release notes say so.
- Cancel and progress still work during the slower class.

### Open questions for the owner
1. Are the default "per well" marks of B.4 the wanted ones?
2. Are the suggested ranges of B.3 acceptable as design defaults, or should they start empty?
3. Should temperature be in this package, or wait until it has a measured source (BHT)?

---

## C. Reference verification

**Problem.** 13 of the 41 entries in `modules/references.py` have the status *to verify*. Six are
cited by the method texts of shipped tools.

| Group | Entries |
|---|---|
| Cited by a shipped method | `simandoux1963`, `poupon1971`, `morris1967`, `crain_handbook`, `rasmus1986`, `leverett1941` |
| Listed, not cited by a method | `tolioe2016`, `gao2022`, `ipa1998`, `ongc2025`, `skelt1995`, `harrison2001`, `tudge2010` |

### Design

**C.1 What "verified" means.** An entry is verified when its authors, year, title, venue, volume,
pages and identifier (DOI, OnePetro or publisher record) are confirmed against a primary record: the
publisher's page, OnePetro, the journal's index, or the document itself. A secondary citation in
another paper is not enough. The record used is noted in the entry.

**C.2 The equation check is separate.** For the six cited entries, the equation in the method text is
also compared with the source. Where the source cannot be obtained, the bibliographic record may be
verified while the method text keeps a sentence that the formula follows a named secondary source.
This is the wording v1.15.0 already uses for the Doll response.

**C.3 Entries that cannot be verified.** After a documented attempt, an entry that is not cited by any
method is removed from the registry. An entry that is cited stays *to verify* and stays in the known
issues, with the reason.

**C.4 Outputs.** `modules/references.py`, `docs/references.bib` (regenerated by the existing export,
not edited by hand), the *(to verify)* marks in `docs/calculation-methods.md`, and the reference line
of the release notes.

### Out of scope
- Adding references for methods that are not shipped.
- Changing a calculation because a source turns out to differ. If that happens, it is a finding that
  goes to the owner as a separate change with its own *Calculation changes* entry.

### Done when
- The six cited entries are verified, or each remaining one has a written reason.
- The seven uncited entries are each verified or removed.
- The registry tests pass and the BibTeX export matches the registry.
- No method text cites an entry that the registry no longer has.

---

## D. Installer on a clean PC

**Problem.** The installer has not been tried on a PC without Anaconda for v1.14.0 or v1.15.0. The
build links numpy and scipy to Intel MKL from the Conda environment, so a missing runtime library
would show only on a machine that has no Conda.

### Design

**D.1 A written checklist**, added to `docs/building-installer.md`, run for every release on a
Windows 10 or 11 x64 machine (or virtual machine) that has never had Python or Conda:

1. Verify the SHA-256 of the installer.
2. Install, launch from the Start Menu, read the version in About.
3. Run `Petrophyter.exe --self-test --self-test-log <file>` and keep the log.
4. Load a LAS file, run the analysis, open both log displays (Interactive and Classic).
5. Export to Excel, CSV and LAS; save and reopen a session.
6. Install over the previous release and repeat steps 2 and 3.
7. Uninstall and confirm the program folder is gone.

**D.2 Record.** The release notes state the result under Installation, with the Windows version. The
known issue is removed only for a release where the checklist was run.

**D.3 Automation, as far as CI allows.** The CI job already builds with PyInstaller on
`windows-latest` and runs the self-test of the built exe. This package adds, if the runner can do it:
a second job that downloads the built artefact onto a fresh runner with no Python on `PATH` and runs
the self-test there. The hosted runners carry Python by default, so the job removes it from `PATH`
first. This does not replace D.1: the hosted runner is not a clean PC, and the CI wheels use OpenBLAS
where the release build uses MKL.

### Out of scope
- Code signing.
- Building the Inno Setup installer in CI.

### Done when
- The checklist is in the document and was run once on the current release, with the result recorded.
- The self-test log from the clean machine is kept with the release assets or its result is quoted in
  the release notes.
- The second CI job exists, or the spec is amended with the reason it could not be made.

---

## E. LRLC gaps

Four separate packages. Each can ship alone.

### E1. Array-induction detection for the deconvolution

**Problem.** Array induction curves already carry a vertical enhancement from the service company.
Deconvolving them enhances them twice, and nothing detects it.

**Design.**
- A list of mnemonic patterns for resolution-matched array curves (for example `AT10` to `AT90`,
  `AF10` to `AF90`, `AO10` to `AO90`, `RT10` to `RT90`, `M2R1` to `M2RX`, `HDRS` families), kept in
  one place with its sources. The LAS curve description and the header tool entries are also read for
  the words *array induction* and the common tool names.
- When the deep curve the deconvolution reads matches, the run gives a warning that names the curve,
  says that it is probably already enhanced, and says what to do: use a 1 ft or 2 ft array preset
  matching the curve's stated resolution, or leave the step off.
- A check on the Rt deconvolution page, **The deep curve is already vertically enhanced**, set
  automatically from the detection and editable. With it set and the shoulder-bed guard on, the guard
  drops the deconvolution in every zone, as it does for the invasion-corrected mark; with the guard
  off, the step runs with the warning.

**Changes results.** Only where the guard now drops a step that ran before. This is a calculation
change for those wells and is listed as one, unless the check is left unset by default and only the
warning ships. **Proposal:** ship the warning and the check, with the check not set automatically in
the first version.

**Done when** the pattern list is tested mnemonic by mnemonic, a non-array deep curve gives no
warning, the check round-trips in the session under rules 3 and 4, and the guard behaviour has a test
for each of its four states.

### E2. Tool presets from published values

**Problem.** The deconvolution presets are generic widths, and the invasion presets are placeholders.
Both are flagged as generic at every use.

**Design.**
- Collect vertical-resolution and radial-response values from published, citable sources (papers,
  public chart books), each with a registry entry. No value is taken from a source that cannot be
  cited.
- Add named presets next to the generic ones; the generic ones stay and stay the default.
- A preset records its source and, where the source gives a range, the range. The page shows both.
- A preset built from a *to verify* reference carries the mark.

**Out of scope.** Proprietary tool specifications. A full 2D tool response.

**Changes results.** Only where the user picks a new preset.

**Done when** every new preset has a source in the registry, the generic defaults and all existing
reference cases are unchanged, and the response-width sensitivity line works with the new presets.

**Open question.** Which tools matter for the owner's wells? The list should start from those.

### E3. A fit for `n`

**Problem.** The variable-m tool has a fit for `m` from the water leg. There is no fit for `n`, and
the `m` fit is circular with an automatic Rw.

**Design.**
- `n` cannot be fitted from logs alone. It needs a Sw that does not come from resistivity. Two
  sources are offered: core Sw (Dean-Stark or a core Sw column in the core file) and the
  saturation-height Sw where a core-based fit exists.
- The fit solves `n` from the chosen saturation model at the resolved `a`, `m`, `Rw`, on samples with
  a valid reference Sw, per zone or per rock type, with a robust loss. It reports the number of
  samples, the residual spread, and the range of Sw the samples cover.
- The fit is refused, with the reason, when fewer than 8 samples are available, when the reference Sw
  covers less than 0.2 of the Sw range, or when the reference Sw is the saturation-height Sw from a
  log-derived fit (which is circular).
- **Use fit** fills the form, as the `m` fit does; nothing is written until Apply.
- The circularity of the `m` fit with an automatic Rw gets a guard: when Rw is automatic, the fit
  page says so and offers to fix Rw at its current value for the fit.

**Changes results.** Only where the fitted `n` is applied.

**Done when** the fit recovers a known `n` on a synthetic well to 0.02 with noise at the level of the
existing variable-m tests, each refusal has a test, and the Pickett plot uses the fitted `n` where it
is applied.

### E4. Laminated check on real wells

**Problem.** The laminated-zone check of the guard was tested on synthetic wells only, and has three
stated gaps: shale beds read through noise or below the Thomas-Stieber shale Vsh stay laminated;
isolated shale beds of 3 to 5 ft in clean sand stay laminated; up to 3 ft next to a resolved shale bed
is left out of the check.

**Design.**
- **Step 1, evidence.** Run the current check on real wells with intervals of known character
  (laminated by core or image log, or resolved interbeds). Record, per zone, the class the check
  gives against the known class. No code changes in this step.
- **Step 2, decide.** Only gaps that the evidence shows to matter are worked on. Each change to the
  check is a calculation change and is listed as one.
- **Step 3, candidates**, to be confirmed by step 1: a noise-tolerant bed picker for the shale beds
  (a short median filter on Vsh before the threshold); a lower minimum bed thickness for isolated
  beds, tied to the response width; the 3 ft margin tied to the response width instead of a constant.

**Out of scope.** Changing the Thomas-Stieber model itself.

**Done when** the evidence table exists and is referred to in the method text; each accepted change
has a test on a synthetic well and at least one anonymised real interval as a reference case; the
release notes list each change with its three parts.

**Blocked on.** Real wells with known laminated intervals, which the owner supplies.

---

## 5. What this spec leaves open

1. The order of the packages and which ones share a release.
2. The answers to the open questions under A, B and E2.
3. Whether E1 sets its check automatically.
4. The data for E4.

When the owner's own spec documents are available, this spec is to be reconciled with them: where
they differ, the owner's documents win.

"""
Multi-well project state (spec docs/specs/2026-10-10-multi-well-audit-design.md §5.1).

A :class:`Project` holds any number of :class:`WellDataset` objects keyed by a
stable well key, plus the key of the *active* well. ``AppModel`` keeps its old
single-well properties (``las_data``, ``results``, ...) as a facade over the
active well, so views that only ever show one well keep working unchanged.
"""

import itertools
import json
import os
from collections import OrderedDict
from typing import Dict, Iterator, List, Optional

from PyQt6.QtCore import QObject, pyqtSignal

from modules.conditioning import shifted_core
from modules.las_utils import normalize_well_name, well_key
from modules.shf_config import shf_defaults
from modules.lrlc.config import project_lrlc_defaults
from modules.ml.config import ml_defaults
from modules.uncertainty import UncertaintyConfig


def default_curve_mapping() -> Dict[str, str]:
    return {"GR": "None", "RHOB": "None", "NPHI": "None", "DT": "None", "RT": "None",
            "TVD": "None"}


# Process-wide counter: every data replacement gets a version no other dataset
# ever had, so a reloaded well (new object, same key) never matches an old one.
_DATA_VERSIONS = itertools.count(1)


class WellDataset:
    """Everything the app knows about one well."""

    # Data-dependent results; cleared whenever the well's data is replaced.
    DERIVED_FIELDS = (
        "qc_report", "results", "summary", "merge_report", "calculated",
        "calculated_shale", "shale_method_used", "calculated_rw",
        "calculated_rsh", "calculated_C", "calculated_P", "calculated_Q",
        "run_params_hash", "error", "run_time", "last_run",
        "ml_outputs", "ml_applied",
    )

    def __init__(self, key: str = "", display_name: str = ""):
        self.key = key
        self.display_name = display_name
        self.identity: Dict = {}
        # One entry per source file: {"name", "path", "rows", "sha256", "size"} (the
        # fingerprint is taken when the file is read, P0-Hardening H3).
        self.sources: List[Dict] = []
        self.merged = False
        # How a merged well was merged: {"step", "gap_limit", "policy"} (the
        # resolved gap, never None); None for a single-file well. Saved per well
        # in sessions instead of the global merge settings (P0-Hardening H1).
        self.merge_recipe: Optional[Dict] = None

        self.las_parser = None
        self.data_version = 0
        self.las_data = None
        self.las_filename = ""
        self.formation_tops = None
        # Conditioning recipe (modules.conditioning), {} without one. An input: the shift of the
        # core, the bad-hole rule and the despiked curves are calculated from it. The columns of
        # ``las_data`` that it made are listed, so they can be made again.
        self.conditioning: Dict = {}
        self.conditioned_columns: tuple = ()
        self.core_data = None
        # Where the tops / core came from, and how they were imported (session 2.1).
        self.tops_path = None
        self.core_path = None
        self.core_depth_unit = None
        self.tops_import = None
        self.core_import = None
        # Capillary pressure data (a PcDataHandler), its file and import record. Inputs,
        # not derived: replacing the logs does not clear them.
        self.pc_data = None
        self.pc_path = None
        self.pc_import = None
        # SHA-256 of the tops / core / Pc file, taken when it was read (H3).
        self.tops_sha256 = None
        self.core_sha256 = None
        self.pc_sha256 = None
        # Saturation-height fluid contacts (an input, kept out of DERIVED_FIELDS):
        # {"datum": "TVD" | "TVDSS", "kb_ft": float | None,
        #  "default": row, "zones": {ZONE: row}} with
        # row = {"fwl": float (ft), "fluid": "oil" | "gas",
        #        "water_density": float | None (g/cc; None = project water density)}.
        self.shf_contacts: Dict = {}
        # LRLC: this well's own ladder levels ({} = nothing set, else
        # {"default": {...}, "zones": {ZONE: {...}}}) and the user's auxiliary curve
        # assignments {role: mnemonic or None}. Inputs, so kept out of DERIVED_FIELDS.
        self.lrlc: Dict = {}
        self.lrlc_curves: Dict[str, Optional[str]] = {}
        # ML: which filled curves the analysis uses, {curve type: {"model_id": str}} for NPHI,
        # RHOB and DT only. An input (saved, kept out of DERIVED_FIELDS). The predictions
        # themselves (ml_outputs, ml_applied) are derived and never saved.
        self.ml_inputs: Dict[str, dict] = {}
        # Deviation survey (modules.deviation_survey.make_record), {} without one. An input.
        self.survey: Dict = {}
        # Bit size in inches entered for this well, None without one (a BS curve comes first,
        # modules.hole_size). For the log picture and the bad-hole rule.
        self.bit_size: Optional[float] = None
        self.curve_mapping: Dict[str, str] = default_curve_mapping()
        self.analysis_mode = "Whole Well"
        self.selected_formations: List[str] = []

        # Parameter overrides (spec §4): {param: {"mode", "value", "source"}}
        # and {FORMATION: {param: entry}} for the well · zone scope.
        self.overrides: Dict[str, Dict] = {}
        self.zone_overrides: Dict[str, Dict[str, Dict]] = {}

        self.stale = False
        self.clear_derived()

    @property
    def las_data(self):
        return self._las_data

    @las_data.setter
    def las_data(self, value):
        """Replacing the data bumps ``data_version`` (UI refresh bookkeeping)."""
        self._las_data = value
        self.data_version = next(_DATA_VERSIONS)

    @property
    def core_original(self):
        """The core at the depths of its file."""
        return self._core

    @property
    def core_data(self):
        """The core at the depths in use: shifted when the well has a core depth shift.

        The shifted copy is made once per core and shift, so its identity can key a cache.
        """
        shift = self.conditioning.get("core_shift")
        if self._core is None or not shift:
            return self._core
        refs = (self._core, getattr(self._core, "data", None))
        key = json.dumps(shift, sort_keys=True)
        if (self._shifted is None or self._shifted[1] != key
                or any(a is not b for a, b in zip(self._shifted[0], refs))):
            self._shifted = (refs, key, shifted_core(self._core, shift))
        return self._shifted[2]

    @core_data.setter
    def core_data(self, value):
        """A new core comes at the depths of its file: a shift was for the one before it."""
        self._core, self._shifted = value, None
        self.conditioning = {k: v for k, v in self.conditioning.items() if k != "core_shift"}

    def clear_derived(self):
        """Forget results that were computed from the previous data."""
        self.qc_report = None
        self.results = None
        self.summary = None
        self.merge_report = None
        self.calculated = False
        self.calculated_shale = None
        self.shale_method_used = "custom"
        self.calculated_rw = None
        self.calculated_rsh = None
        self.calculated_C = None
        self.calculated_P = None
        self.calculated_Q = None
        self.run_params_hash = None
        self.error = None
        # UTC ISO time of the last successful run (P0-UI/UX U3); not saved.
        self.run_time = None
        # The last successful run's {"params", "state", "tops"} for the change summary
        # and Revert (U12); not saved, so a loaded session has none.
        self.last_run = None
        # ML predictions for this well (DEPTH + *_ML columns on the las_data rows) and, per
        # output prefix, the record of the model and options that produced them. Derived.
        self.ml_outputs = None
        self.ml_applied = {}
        self.stale = False

    @property
    def status(self) -> str:
        """One of ``empty``, ``loaded``, ``run_ok``, ``stale``, ``error``."""
        if self.error:
            return "error"
        if self.las_data is None:
            return "empty"
        if self.calculated:
            return "stale" if self.stale else "run_ok"
        return "loaded"

    @property
    def well_info(self) -> Dict:
        return dict(getattr(self.las_parser, "well_info", None) or self.identity or {})

    def __repr__(self):
        return f"WellDataset(key={self.key!r}, rows={0 if self.las_data is None else len(self.las_data)})"


def make_well_key(well_info: Optional[Dict], fallback_name: str = "") -> str:
    """Stable key for a well: ``UWI:…``/``API:…``/``WELL:…`` or ``FILE:<stem>``.

    Files without a usable identifier get a key from their file name, so they
    are never grouped with another well automatically.
    """
    key, identified = well_key(well_info or {})
    if identified:
        return key
    stem = os.path.splitext(os.path.basename(str(fallback_name or "")))[0]
    return f"FILE:{normalize_well_name(stem) or 'UNNAMED'}"


def display_name_for(well_info: Optional[Dict], fallback_name: str = "") -> str:
    """Human-readable well name: the header WELL, else the file stem."""
    name = str((well_info or {}).get("well_name") or "").strip()
    if normalize_well_name(name):
        return name
    stem = os.path.splitext(os.path.basename(str(fallback_name or "")))[0]
    return stem or "Well"


class Project(QObject):
    """Ordered collection of wells with one active well."""

    wells_changed = pyqtSignal()
    active_well_changed = pyqtSignal(str)
    well_updated = pyqtSignal(str)
    tops_changed = pyqtSignal(list)   # keys of wells whose formation tops were replaced
    pc_changed = pyqtSignal(list)     # keys of wells whose Pc data were replaced

    def __init__(self, parent=None):
        super().__init__(parent)
        self._wells: "OrderedDict[str, WellDataset]" = OrderedDict()
        self._active_key: Optional[str] = None
        # Project · zone parameter entries (spec §4.2): {ZONE: {param: entry}}.
        self.zone_params: Dict[str, Dict[str, Dict]] = {}
        # Rock-type definitions (rock typing); None until the feature holds any.
        self.rock_types_rev = 0
        self.rock_types: Optional[dict] = None
        # Monte Carlo uncertainty: the saved setup, and the latest run (never saved).
        self.uncertainty = UncertaintyConfig()
        self.uncertainty_result = None
        # Saturation-height settings and stored fits (modules.shf_config).
        self.shf = shf_defaults()
        # LRLC settings (modules.lrlc.config).
        self.lrlc = project_lrlc_defaults()
        # ML: model specs and settings (modules.ml.config); the fitted estimators live beside
        # them in memory only and are never saved.
        self.ml = ml_defaults()
        self.ml_models: Dict[str, object] = {}

    # ---- access ----
    def __len__(self) -> int:
        return len(self._wells)

    def __iter__(self) -> Iterator[WellDataset]:
        return iter(list(self._wells.values()))

    def __contains__(self, key) -> bool:
        return key in self._wells

    @property
    def wells(self) -> List[WellDataset]:
        return list(self._wells.values())

    def keys(self) -> List[str]:
        return list(self._wells.keys())

    def get(self, key: Optional[str]) -> Optional[WellDataset]:
        return self._wells.get(key) if key is not None else None

    @property
    def active_key(self) -> Optional[str]:
        return self._active_key

    @property
    def active(self) -> Optional[WellDataset]:
        return self.get(self._active_key)

    # ---- mutation ----
    def unique_key(self, key: str) -> str:
        """``key`` if free, else ``key#2``, ``key#3`` …"""
        if key not in self._wells:
            return key
        n = 2
        while f"{key}#{n}" in self._wells:
            n += 1
        return f"{key}#{n}"

    def add_well(self, dataset: WellDataset, activate: bool = True,
                 replace: bool = True) -> str:
        """Add ``dataset``; a dataset with an existing key replaces that well.

        With ``replace=False`` a clashing key gets a ``#n`` suffix instead.
        Returns the key the dataset is stored under.
        """
        if not dataset.key:
            dataset.key = make_well_key(dataset.well_info, dataset.las_filename)
        if dataset.key in self._wells and not replace:
            dataset.key = self.unique_key(dataset.key)
        if dataset.key in self._wells:
            self.uncertainty_result = None    # a replaced well makes the last run stale
        self._wells[dataset.key] = dataset
        self.wells_changed.emit()
        if activate or self._active_key is None:
            self.set_active(dataset.key, force=True)
        return dataset.key

    def remove_well(self, key: str):
        if key not in self._wells:
            return
        del self._wells[key]
        self.uncertainty_result = None
        self.wells_changed.emit()
        if key == self._active_key:
            self._active_key = None
            self.set_active(next(iter(self._wells), None), force=True)

    def rename_key(self, old: str, new: str) -> str:
        """Re-key a well (keeps its position); returns the key actually used."""
        if old not in self._wells or old == new:
            return old
        new = self.unique_key(new)
        items = [(new if k == old else k, v) for k, v in self._wells.items()]
        self._wells = OrderedDict(items)
        self._wells[new].key = new
        if self._active_key == old:
            self._active_key = new
        self.wells_changed.emit()
        return new

    def set_active(self, key: Optional[str], force: bool = False):
        if key is not None and key not in self._wells:
            raise KeyError(key)
        if key == self._active_key and not force:
            return
        self._active_key = key
        self.active_well_changed.emit(key or "")

    @property
    def rock_types(self) -> Optional[dict]:
        return self._rock_types

    @rock_types.setter
    def rock_types(self, value):
        """Every assignment bumps ``rock_types_rev`` (keys the per-well core-label cache)."""
        self._rock_types = value
        self.rock_types_rev = getattr(self, "rock_types_rev", 0) + 1

    def clear(self):
        self._wells.clear()
        self._active_key = None
        self.zone_params = {}
        self.rock_types = None
        self.uncertainty = UncertaintyConfig()
        self.uncertainty_result = None
        self.shf = shf_defaults()
        self.lrlc = project_lrlc_defaults()
        self.ml = ml_defaults()
        self.ml_models = {}
        self.wells_changed.emit()
        self.active_well_changed.emit("")

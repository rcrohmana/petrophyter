"""
LAS Handler Module for Petrophyter
Handles merging of multiple LAS files with automatic curve selection
based on coverage and QC scores.
"""

import re

import numpy as np
import pandas as pd
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass, field

from .las_utils import (
    COMMON_NULL_VALUES,
    canonical_unit,
    check_depth_range,
    find_depth_column,
    normalize_well_name,
    replace_null_values,
    resistivity_curves,
    same_well,
    well_key,
)


# Discrete curves tokens that should NOT be interpolated
DISCRETE_CURVE_TOKENS = ['LITH', 'FACIES', 'FLAG', 'ZONE', 'CODE', 'TYPE', 'CLASS']

# Version of the rules a merge uses to fill the master grid. Sessions record it
# per merged well (P0-Hardening H1) so a reload can say when a well was merged
# again under different rules. 1 = v1.7.0; 2 = no end extrapolation (I4) and
# resistivity interpolated in log10 (I5). Bump on any change to filled values.
MERGE_POLICY = 2

# Resource guards for the master grid (P0-Hardening H5): the memory estimate
# points x curves x 8 B x 3 and the number of grid points must stay below these.
MAX_MERGE_BYTES = 1024 ** 3
MAX_GRID_POINTS = 2_000_000

# A grid point this close to a measured depth takes the measured value (ft).
_MEASURED_DEPTH_TOL = 1e-6

# Expected curve ranges for QC scoring (used by curve_qc_score below).
CURVE_RANGES = {
    'GR': (0, 300),
    'RHOB': (1.0, 3.0),
    'NPHI': (-0.15, 0.60),
    'DT': (40, 250),
    'RT': (0.1, 10000),
    'CALI': (4, 20),
    'SP': (-200, 200),
    'PEF': (0, 10),
}

# COMMON_NULL_VALUES is imported from las_utils and re-exported here so existing
# callers/tests can keep importing it from this module. las_parser and
# las_handler now share the one definition, so their null lists cannot drift.


@dataclass
class MergeReport:
    """Data class for merge report."""
    curves: Dict[str, Dict]
    master_depth: Dict
    files_processed: List[str]
    warnings: List[str]
    well_name: str
    # Per merged curve: unit, description and source_file of the primary source.
    curve_info: Dict[str, Dict] = field(default_factory=dict)
    # Splice audit, per merged curve: {"intervals": [{"file", "top", "bottom", "samples"}],
    # "overlaps": [{"file", "samples", "offset", "typical", "log10", "units_differ"}]}. It reports
    # only; the merge itself does not depend on it.
    splice: Dict[str, Dict] = field(default_factory=dict)
    # First file's header with start/stop/step taken from the master grid (FT).
    well_info: Dict = field(default_factory=dict)


def splice_intervals(depth, source, files: List[str]) -> List[Dict]:
    """The depth intervals of a merged curve by the file they came from, from the top down.

    ``source`` is the position in ``files`` per sample, -1 where the curve has no value. A hole
    in the curve does not end an interval when the same file goes on below it.
    """
    depth, source = np.asarray(depth, dtype=float), np.asarray(source, dtype=int)
    rows = np.flatnonzero(source >= 0)
    if not len(rows):
        return []
    starts = np.concatenate(([0], np.flatnonzero(np.diff(source[rows])) + 1))
    ends = np.concatenate((starts[1:], [len(rows)]))
    return [{"file": files[source[rows[a]]], "top": float(depth[rows[a]]),
             "bottom": float(depth[rows[b - 1]]), "samples": int(b - a)}
            for a, b in zip(starts, ends)]


def splice_mismatch(primary, secondary, log10: bool = False) -> Optional[Dict]:
    """How two files differ where both have the curve: the median of ``secondary - primary``
    (``offset``) and the median of its size (``typical``). None without an overlap.

    With ``log10`` both are ratios, ``secondary / primary``: resistivity differs by a factor.
    """
    a, b = np.asarray(primary, dtype=float), np.asarray(secondary, dtype=float)
    both = np.isfinite(a) & np.isfinite(b)
    if log10:
        both &= (a > 0) & (b > 0)
    if not both.any():
        return None
    difference = np.log10(b[both] / a[both]) if log10 else b[both] - a[both]
    offset, typical = float(np.median(difference)), float(np.median(np.abs(difference)))
    return {"samples": int(both.sum()), "log10": bool(log10),
            "offset": 10.0 ** offset if log10 else offset,
            "typical": 10.0 ** typical if log10 else typical}


def _get_las_metadata(las_obj, key: str, default: Any = None) -> Any:
    """
    Safely get metadata from LAS parser object.
    Handles both well_info dict and wellinfo attribute styles.
    
    Args:
        las_obj: LAS parser object
        key: Metadata key to retrieve
        default: Default value if not found
        
    Returns:
        Metadata value or default
    """
    # Try well_info dict first (our LASParser style)
    if hasattr(las_obj, 'well_info') and isinstance(las_obj.well_info, dict):
        return las_obj.well_info.get(key, default)
    
    # Try wellinfo dict
    if hasattr(las_obj, 'wellinfo') and isinstance(las_obj.wellinfo, dict):
        return las_obj.wellinfo.get(key, default)
    
    # Try direct attribute
    if hasattr(las_obj, key):
        return getattr(las_obj, key, default)
    
    return default


def _is_discrete_curve(curve_name: str) -> bool:
    """
    Check if a curve is discrete (should not be interpolated).
    Uses token matching for flexibility.
    
    Args:
        curve_name: Curve name to check
        
    Returns:
        True if discrete curve
    """
    curve_upper = curve_name.upper()
    # Match complete mnemonic tokens only. Substring matching classified
    # continuous curves such as VCLASSIFIER as discrete merely because they
    # contain CLASS.
    curve_tokens = {
        token for token in re.split(r"[^A-Z0-9]+", curve_upper) if token
    }
    return any(token in curve_tokens for token in DISCRETE_CURVE_TOKENS)


class LASHandler:
    """
    Handler for merging multiple LAS files.
    
    Provides functionality for:
    - Normalizing LAS DataFrames
    - Building master depth grids
    - QC scoring per curve
    - Merging files with coverage-based selection
    """
    
    def __init__(self):
        self.files = []
        self.merged_df = None
        self.merge_report = None
    
    def normalize_las_dataframe(self, df: pd.DataFrame, 
                                 null_values: List[float] = None,
                                 depth_unit: str = 'FT') -> pd.DataFrame:
        """
        Normalize a LAS DataFrame for merging.
        
        Args:
            df: Input DataFrame from LAS file
            null_values: List of null values to replace with NaN
            depth_unit: Depth unit ('FT' or 'M')
            
        Returns:
            Normalized DataFrame
        """
        df = df.copy()
        
        # 1. Ensure DEPTH column exists (candidates shared with las_parser).
        #    A candidate is renamed only when DEPTH is absent: a TVD or MD
        #    curve next to DEPTH stays an ordinary curve (I3).
        depth_source = 'DEPTH'
        if 'DEPTH' not in df.columns:
            depth_source = find_depth_column(df.columns)
            if depth_source is None:
                raise ValueError("No depth column found in DataFrame")
            df = df.rename(columns={depth_source: 'DEPTH'})

        # 2. Convert null values to NaN via the shared helper (same dtype set and
        #    tolerance as the single-load path in las_parser).
        replace_null_values(df, null_values)
        
        # 3. Convert depth to FT if in meters
        if depth_unit.upper() in ['M', 'METER', 'METERS']:
            df['DEPTH'] = df['DEPTH'] * 3.28084

        # A depth outside any real well is a unit error, not a grid (H5).
        check_depth_range(df['DEPTH'], depth_source)

        # 4. Sort by depth
        df = df.sort_values('DEPTH').reset_index(drop=True)

        # 5. Handle duplicate depths.
        #    A plain groupby('DEPTH').median() raises TypeError on pandas 2.x
        #    when non-numeric (discrete/string) curves are present. Aggregate
        #    numeric curves with median and non-numeric curves with 'first' so
        #    discrete-curve data is preserved instead of crashing the merge.
        if df['DEPTH'].duplicated().any():
            original_cols = list(df.columns)
            numeric_cols = df.select_dtypes(include=[np.number]).columns
            agg_map = {}
            for col in df.columns:
                if col == 'DEPTH':
                    continue
                agg_map[col] = 'median' if col in numeric_cols else 'first'
            df = df.groupby('DEPTH', as_index=False).agg(agg_map)
            df = df[original_cols]  # restore original column order

        return df
    
    def build_master_depth(self, files_dfs: List[pd.DataFrame], 
                           step_ft: float = 0.5) -> np.ndarray:
        """
        Build master depth grid from multiple files.
        
        Args:
            files_dfs: List of normalized DataFrames
            step_ft: Depth step in feet
            
        Returns:
            Master depth array
        """
        if not np.isfinite(step_ft) or step_ft <= 0:
            raise ValueError("step_ft must be a finite positive number")

        # Find global min/max depth
        all_mins = []
        all_maxs = []
        
        for df in files_dfs:
            if 'DEPTH' in df.columns and len(df) > 0:
                all_mins.append(df['DEPTH'].min())
                all_maxs.append(df['DEPTH'].max())
        
        if not all_mins or not all_maxs:
            raise ValueError("No valid depth data found in files")
        
        global_min = min(all_mins)
        global_max = max(all_maxs)
        
        # Round to step
        min_depth = np.floor(global_min / step_ft) * step_ft
        max_depth = np.ceil(global_max / step_ft) * step_ft

        # Use linspace with a computed point count instead of np.arange with a
        # float step: arange accumulates floating-point drift over long wells
        # and can drop/add the final point. linspace is deterministic.
        if not (np.isfinite(min_depth) and np.isfinite(max_depth)):
            raise ValueError("Depth range is not finite; check the depth column")
        num_points = int(round((max_depth - min_depth) / step_ft)) + 1

        # Refuse before allocating anything (H5): the estimate counts the
        # projection array per curve per file, the merged frame and the copies.
        n_curves = sum(max(len(df.columns) - 1, 1) for df in files_dfs
                       if 'DEPTH' in df.columns and len(df) > 0)
        needed = num_points * n_curves * 8 * 3
        if num_points > MAX_GRID_POINTS or needed > MAX_MERGE_BYTES:
            raise ValueError(
                f"depth range {min_depth:g}–{max_depth:g} at step {step_ft:g} needs "
                f"{num_points} points and about {needed / 1024 ** 3:.1f} GB; "
                "check the depth unit and the step"
            )
        master_depth = np.linspace(min_depth, max_depth, num_points)

        return master_depth
    
    def curve_qc_score(self, series: pd.Series, 
                       curve_type: str = None) -> float:
        """
        Calculate QC score (0-100) for a curve.
        
        Components:
        - Coverage (40%): 1 - missing fraction
        - Flatline (20%): 1 - consecutive zeros ratio (with tolerance)
        - Spike (20%): 1 - outlier ratio
        - Range (20%): within expected bounds
        
        Args:
            series: Curve data series
            curve_type: Curve type for range checking
            
        Returns:
            QC score 0-100
        """
        if len(series) == 0:
            return 0.0
        
        series_clean = series.dropna()
        
        if len(series_clean) == 0:
            return 0.0

        # Discrete/string curves cannot support numeric flatline, spike, or
        # physical-range arithmetic. Their merge QC is therefore coverage-only;
        # attempting Series.diff() here crashes pandas 2.x and drops the curve
        # from an otherwise valid merge.
        if not pd.api.types.is_numeric_dtype(series_clean):
            return float(len(series_clean) / len(series) * 100)
        
        # 1. Coverage score (40%)
        coverage = len(series_clean) / len(series)
        coverage_score = coverage * 40
        
        # 2. Flatline score (20%) - use np.isclose for tolerance
        if len(series_clean) > 1:
            diffs = series_clean.diff().dropna()
            if len(diffs) > 0:
                # Use tolerance for float comparison
                data_range = series_clean.max() - series_clean.min()
                atol = max(1e-6, data_range * 0.0001)  # 0.01% of data range
                flatline_mask = np.isclose(diffs, 0, atol=atol)
                flatline_ratio = flatline_mask.sum() / len(diffs)
                flatline_score = (1 - flatline_ratio) * 20
            else:
                flatline_score = 20
        else:
            flatline_score = 20
        
        # 3. Spike score (20%)
        if len(series_clean) > 10:
            diffs = series_clean.diff().dropna().abs()
            if len(diffs) > 0:
                p99 = np.percentile(diffs, 99)
                spike_ratio = (diffs > p99 * 3).sum() / len(diffs)
                spike_score = (1 - spike_ratio) * 20
            else:
                spike_score = 20
        else:
            spike_score = 20
        
        # 4. Range score (20%)
        if curve_type and curve_type.upper() in CURVE_RANGES:
            expected_min, expected_max = CURVE_RANGES[curve_type.upper()]
            in_range = ((series_clean >= expected_min) & (series_clean <= expected_max)).sum()
            range_score = (in_range / len(series_clean)) * 20
        else:
            range_score = 20  # No range check, full score
        
        total_score = coverage_score + flatline_score + spike_score + range_score
        
        return min(100, max(0, total_score))
    
    def project_to_master_grid(self, df: pd.DataFrame, 
                                master_depth: np.ndarray,
                                gap_limit_ft: float = 5.0,
                                step_ft: float = 0.5,
                                curve_info: Optional[Dict] = None) -> pd.DataFrame:
        """
        Project DataFrame to master depth grid with interpolation.

        Resistivity curves (aliases, or an ohm unit in ``curve_info``) are
        interpolated in log10; other continuous curves linearly; discrete
        curves by nearest neighbour. Nothing is extrapolated past a file's
        first or last sample.

        Args:
            df: Input DataFrame
            master_depth: Master depth array
            gap_limit_ft: Maximum gap for interpolation
            step_ft: Depth step (for discrete curve max_dist)
            curve_info: Optional {curve: {"unit": ...}} of the source file

        Returns:
            Projected DataFrame on master grid
        """
        # Create output DataFrame
        result = pd.DataFrame({'DEPTH': master_depth})
        
        if 'DEPTH' not in df.columns:
            return result
        
        # Get curves (excluding DEPTH)
        curves = [c for c in df.columns if c != 'DEPTH']
        log_curves = set(resistivity_curves(curves, curve_info))

        # Discrete curve max distance = 2 * step
        discrete_max_dist = max(1.0, 2 * step_ft)
        
        for curve in curves:
            curve_data = df[['DEPTH', curve]].dropna()
            
            if len(curve_data) == 0:
                result[curve] = np.nan
                continue
            
            # Check if discrete curve using token matching
            is_discrete = _is_discrete_curve(curve)
            
            if is_discrete:
                # Nearest neighbor with limit based on step
                result[curve] = self._nearest_neighbor_interp(
                    master_depth, 
                    curve_data['DEPTH'].values,
                    curve_data[curve].values,
                    max_dist=discrete_max_dist
                )
            else:
                is_log = curve in log_curves
                if is_log:
                    # A resistivity <= 0 is not a measurement (and has no log).
                    curve_data = curve_data[curve_data[curve] > 0]
                    if len(curve_data) == 0:
                        result[curve] = np.nan
                        continue
                # Linear interpolation with gap limit (log10 for resistivity)
                result[curve] = self._linear_interp_with_gap_limit(
                    master_depth,
                    curve_data['DEPTH'].values,
                    curve_data[curve].values,
                    gap_limit_ft,
                    log=is_log,
                )

        return result
    
    def _linear_interp_with_gap_limit(self, x_new: np.ndarray,
                                       x: np.ndarray, y: np.ndarray,
                                       gap_limit: float, log: bool = False) -> np.ndarray:
        """Linear interpolation with gap limit, never past a file's ends.

        Values are interpolated only BETWEEN measured samples that are at most
        ``gap_limit`` apart; before the first and after the last sample the
        result stays NaN (a file's edge is not data). A grid point on a
        measured depth takes the measured value whatever the gap beside it.
        With ``log`` the interpolation runs on log10(y) (``y`` must be > 0).
        """
        x_new = np.asarray(x_new, dtype=float)
        result = np.full(len(x_new), np.nan)
        if len(x) == 0 or len(x_new) == 0:
            return result

        # Sort input
        sort_idx = np.argsort(x)
        x_sorted = np.asarray(x, dtype=float)[sort_idx]
        y_sorted = np.asarray(y, dtype=float)[sort_idx]
        n = len(x_sorted)
        y_interp = np.log10(y_sorted) if log else y_sorted

        idx_right = np.searchsorted(x_sorted, x_new)

        # Between points: interpolate only across intervals <= gap_limit.
        mid = np.flatnonzero((idx_right > 0) & (idx_right < n))
        if mid.size:
            ir = idx_right[mid]
            x_left = x_sorted[ir - 1]
            x_right = x_sorted[ir]
            ok = (x_right - x_left) <= gap_limit
            mid, ir, x_left, x_right = mid[ok], ir[ok], x_left[ok], x_right[ok]
            t = (x_new[mid] - x_left) / (x_right - x_left)
            value = y_interp[ir - 1] * (1 - t) + y_interp[ir] * t
            result[mid] = 10.0 ** value if log else value

        # A measured depth keeps its measured value, whatever the gaps beside it.
        right = np.clip(idx_right, 0, n - 1)
        left = np.clip(idx_right - 1, 0, n - 1)
        on_right = np.abs(x_sorted[right] - x_new) <= _MEASURED_DEPTH_TOL
        on_left = ~on_right & (np.abs(x_sorted[left] - x_new) <= _MEASURED_DEPTH_TOL)
        result[on_right] = y_sorted[right[on_right]]
        result[on_left] = y_sorted[left[on_left]]

        return result
    
    def _nearest_neighbor_interp(self, x_new: np.ndarray,
                                  x: np.ndarray, y: np.ndarray,
                                  max_dist: float) -> np.ndarray:
        """Nearest neighbor interpolation with distance limit.

        Uses a sorted search (O(N log N)). A tie between the left and right
        neighbour goes to the sample that comes first in the ORIGINAL order,
        which matches ``np.argmin`` (first minimum) exactly for sorted, unique
        depths. For unsorted input with duplicate depths, the sample chosen
        among equal depths may differ from ``np.argmin``'s first occurrence.
        """
        # Discrete LAS curves may contain strings (e.g. ``LITH`` labels), so
        # avoid forcing every output into a floating-point array.
        result_dtype = float if np.issubdtype(y.dtype, np.number) else object
        x_new = np.asarray(x_new, dtype=float)
        result = np.full(len(x_new), np.nan, dtype=result_dtype)
        if len(x) == 0 or len(x_new) == 0:
            return result

        order = np.argsort(x, kind='stable')
        xs = np.asarray(x)[order]
        n = len(xs)
        pos = np.searchsorted(xs, x_new)
        left = np.clip(pos - 1, 0, n - 1)
        right = np.clip(pos, 0, n - 1)
        d_left = np.abs(xs[left] - x_new)
        d_right = np.abs(xs[right] - x_new)
        pick_right = (d_right < d_left) | (
            (d_right == d_left) & (order[right] < order[left]))
        best = np.where(pick_right, right, left)
        dist = np.where(pick_right, d_right, d_left)
        ok = dist <= max_dist
        result[ok] = np.asarray(y)[order[best[ok]]]
        
        return result
    
    def select_best_source(self, curve_name: str,
                           projected_dfs: List[Tuple[str, pd.DataFrame]],
                           qc_scores: Dict[str, Dict[str, float]]) -> List[Tuple[str, float, float]]:
        """
        Rank files by coverage and QC score for a curve.
        
        Args:
            curve_name: Curve to evaluate
            projected_dfs: List of (filename, projected_df) tuples
            qc_scores: Dict of {filename: {curve: score}}
            
        Returns:
            Sorted list of (filename, coverage, qc_score)
        """
        rankings = []
        
        for filename, df in projected_dfs:
            if curve_name in df.columns:
                coverage = df[curve_name].notna().sum() / len(df)
                qc_score = qc_scores.get(filename, {}).get(curve_name, 50)
                rankings.append((filename, coverage, qc_score))
        
        # Sort by coverage first, then QC score
        rankings.sort(key=lambda x: (x[1], x[2]), reverse=True)
        
        return rankings
    
    def fill_gaps_from_secondary(self, primary: pd.Series,
                                  secondary: pd.Series) -> Tuple[pd.Series, int]:
        """
        Fill gaps in primary series using secondary source.
        
        Args:
            primary: Primary data series
            secondary: Secondary data series
            
        Returns:
            Tuple of (filled series, number of gaps filled)
        """
        if not primary.index.equals(secondary.index):
            raise ValueError(
                "primary and secondary series must have identical indexes"
            )

        result = primary.copy()
        gaps = result.isna()
        gaps_before = gaps.sum()
        result.loc[gaps] = secondary.loc[gaps]
        gaps_after = result.isna().sum()
        gaps_filled = gaps_before - gaps_after
        return result, int(gaps_filled)
    
    def merge_las_files(self, las_objects: List[Any],
                        file_identifiers: List[str] = None,
                        step_ft: float = 0.5,
                        gap_limit_ft: float = None) -> Dict:
        """
        Merge multiple LAS files.
        
        Args:
            las_objects: List of LASParser objects
            file_identifiers: List of file names/identifiers (for report)
            step_ft: Master depth step in feet
            gap_limit_ft: Maximum interpolation gap (None = auto)
            
        Returns:
            Dict with 'merged_df' and 'merge_report'
        """
        if not las_objects:
            raise ValueError("No LAS files provided")
        
        # Single file case
        if len(las_objects) == 1:
            well_name = _get_las_metadata(las_objects[0], 'well_name', 'Unknown')
            file_id = file_identifiers[0] if file_identifiers else well_name
            return {
                'merged_df': las_objects[0].data,
                'merge_report': MergeReport(
                    curves={},
                    master_depth={'min': 0, 'max': 0, 'step': step_ft, 'points': 0},
                    files_processed=[file_id],
                    warnings=['Single file provided, no merge needed'],
                    well_name=well_name
                )
            }
        
        warnings = []
        
        # Distinct normalised well names, in input order (deterministic).
        distinct_names = []
        for las in las_objects:
            name = normalize_well_name(_get_las_metadata(las, 'well_name', 'Unknown'))
            if name and name not in distinct_names:
                distinct_names.append(name)
        if len(distinct_names) > 1:
            warnings.append(f"Multiple wells detected: {', '.join(distinct_names)}")

        # Raw (stripped) WELL of the first file that has a usable one.
        well_name = 'Unknown'
        for las in las_objects:
            raw = _get_las_metadata(las, 'well_name', 'Unknown')
            if normalize_well_name(raw):
                well_name = str(raw).strip()
                break
        
        # Normalize all DataFrames
        normalized_dfs = []
        file_names = []  # Actual file identifiers
        kept_las = []    # Parsers matching file_names (a file may fail to normalize)
        
        for i, las in enumerate(las_objects):
            df = las.data.copy()
            depth_unit = _get_las_metadata(las, 'depth_unit', 'FT')
            null_val = _get_las_metadata(las, 'null_value', -999.25)
            
            # Use file identifier if provided, else use index-based name
            if file_identifiers and i < len(file_identifiers):
                file_id = file_identifiers[i]
            else:
                file_id = f"File_{i+1}"
            
            try:
                normalized = self.normalize_las_dataframe(
                    df, 
                    null_values=[null_val] + COMMON_NULL_VALUES if null_val else COMMON_NULL_VALUES,
                    depth_unit=depth_unit
                )
                normalized_dfs.append(normalized)
                file_names.append(file_id)
                kept_las.append(las)
            except Exception as e:
                warnings.append(f"Error normalizing {file_id}: {str(e)}")
        
        if not normalized_dfs:
            raise ValueError("No files could be normalized")
        
        # Build master depth grid
        master_depth = self.build_master_depth(normalized_dfs, step_ft)
        
        # Calculate adaptive gap limit if not provided
        if gap_limit_ft is None:
            median_steps = []
            for df in normalized_dfs:
                if 'DEPTH' in df.columns and len(df) > 1:
                    steps = df['DEPTH'].diff().dropna()
                    if len(steps) > 0:
                        median_steps.append(steps.median())
            
            if median_steps:
                gap_limit_ft = max(5.0, 10 * np.median(median_steps))
            else:
                gap_limit_ft = 5.0
        
        # Project all files to master grid
        projected_dfs = []
        for i, df in enumerate(normalized_dfs):
            projected = self.project_to_master_grid(
                df, master_depth, gap_limit_ft, step_ft,
                curve_info=getattr(kept_las[i], 'curve_info', None),
            )
            projected_dfs.append((file_names[i], projected))
        
        # Calculate QC scores per curve per file
        qc_scores = {}
        for filename, df in projected_dfs:
            qc_scores[filename] = {}
            for col in df.columns:
                if col != 'DEPTH':
                    curve_type = col.upper()
                    qc_scores[filename][col] = self.curve_qc_score(df[col], curve_type)
        
        # Get all curves in first-appearance order (input file order)
        all_curves = []
        for _, df in projected_dfs:
            for c in df.columns:
                if c != 'DEPTH' and c not in all_curves:
                    all_curves.append(c)

        parser_by_file = dict(zip(file_names, kept_las))

        def _curve_attr(file_id, curve, attr):
            info = getattr(parser_by_file[file_id], 'curve_info', None) or {}
            return str((info.get(curve) or {}).get(attr) or '').strip()
        
        # Merge curves
        merged_df = pd.DataFrame({'DEPTH': master_depth})
        curve_sources = {}
        merged_curve_info = {}
        splice = {}

        for curve in all_curves:
            rankings = self.select_best_source(curve, projected_dfs, qc_scores)
            
            if not rankings:
                continue
            
            # Get primary source
            primary_file, primary_coverage, primary_qc = rankings[0]
            primary_df = next(df for fn, df in projected_dfs if fn == primary_file)
            merged_df[curve] = primary_df[curve].copy()
            
            # Initialize curve source info IMMEDIATELY (fix for missing curves in report)
            curve_sources[curve] = {
                'source_file': primary_file,
                'coverage': float(merged_df[curve].notna().sum() / len(merged_df)),
                'qc_score': float(primary_qc),
                'gaps_filled_from': None,
                'gaps_count': 0
            }
            
            merged_curve_info[curve] = {
                'unit': _curve_attr(primary_file, curve, 'unit'),
                'description': _curve_attr(primary_file, curve, 'description'),
                'source_file': primary_file,
            }

            # Files that disagree on the unit must not be mixed value by value.
            units_seen = {}
            for fn, _, _ in rankings:
                u = _curve_attr(fn, curve, 'unit')
                if u:
                    units_seen.setdefault(canonical_unit(u), u)
            fill_allowed = len(units_seen) <= 1
            if not fill_allowed:
                warnings.append(
                    f"Curve {curve} has different units across files "
                    f"({', '.join(units_seen.values())}); gaps were not filled "
                    f"from secondary files, only {primary_file} was used."
                )

            # Splice audit: the measured values of the files, before anything is filled.
            files_of_curve = [fn for fn, _, _ in rankings]
            by_file = {fn: df[curve].to_numpy(dtype=float) for fn, df in projected_dfs
                       if fn in files_of_curve and curve in df.columns
                       and pd.api.types.is_numeric_dtype(df[curve])}
            source = np.where(merged_df[curve].notna(), 0, -1)
            log10 = bool(resistivity_curves([curve], merged_curve_info))
            overlaps = []
            for fn in files_of_curve[1:]:
                found = (splice_mismatch(by_file[primary_file], by_file[fn], log10)
                         if primary_file in by_file and fn in by_file else None)
                if found is not None:
                    overlaps.append({"file": fn, "units_differ": not fill_allowed, **found})

            # Fill gaps from secondary sources
            total_gaps_filled = 0
            secondary_sources = []

            for sec_file, _, _ in (rankings[1:] if fill_allowed else []):
                if merged_df[curve].isna().any():
                    sec_df = next((df for fn, df in projected_dfs if fn == sec_file), None)
                    if sec_df is not None and curve in sec_df.columns:
                        merged_df[curve], filled = self.fill_gaps_from_secondary(
                            merged_df[curve], sec_df[curve]
                        )
                        source[(source < 0) & merged_df[curve].notna().to_numpy()] = (
                            files_of_curve.index(sec_file))
                        if filled > 0:
                            total_gaps_filled += filled
                            secondary_sources.append(sec_file)
            
            # Update with gap fill info. Record ALL secondary sources that
            # actually contributed (a curve's gaps can be filled from several
            # files), not just the first, so the merge report is accurate.
            curve_sources[curve]['coverage'] = float(merged_df[curve].notna().sum() / len(merged_df))
            curve_sources[curve]['gaps_filled_from'] = (
                ", ".join(secondary_sources) if secondary_sources else None
            )
            curve_sources[curve]['gaps_count'] = total_gaps_filled
            splice[curve] = {"intervals": splice_intervals(master_depth, source, files_of_curve),
                             "overlaps": overlaps}
        
        # Header of the first file, re-based on the merged (feet) grid.
        merged_well_info = dict(getattr(las_objects[0], 'well_info', None) or {})
        merged_well_info.update({
            'start_depth': float(master_depth.min()),
            'stop_depth': float(master_depth.max()),
            'step': step_ft,
            'depth_unit': 'FT',
        })

        # Create merge report
        merge_report = MergeReport(
            curves=curve_sources,
            master_depth={
                'min': float(master_depth.min()),
                'max': float(master_depth.max()),
                'step': step_ft,
                'points': len(master_depth),
                # The limit actually used (resolved when None was passed), so a
                # session can replay this merge exactly (H1).
                'gap_limit': float(gap_limit_ft),
            },
            files_processed=file_names,
            warnings=warnings,
            well_name=well_name,
            curve_info=merged_curve_info,
            well_info=merged_well_info,
            splice=splice,
        )
        
        self.merged_df = merged_df
        self.merge_report = merge_report
        
        return {
            'merged_df': merged_df,
            'merge_report': merge_report
        }


def validate_same_well(las_objects: List[Any]) -> Tuple[bool, List[str]]:
    """
    Validate that all LAS files are from the same well.

    Each file is compared with the first identified file via ``same_well``
    (UWI, then API, then well name). Files with no usable identifier are
    undecidable and count as the same well; see ``count_unidentified``.

    Args:
        las_objects: List of LASParser objects

    Returns:
        Tuple of (is_same, list_of_well_names). is_same is False when any
        file is definitively a different well.
    """
    infos = [getattr(las, 'well_info', None) or {} for las in las_objects]
    names = [_get_las_metadata(las, 'well_name', 'Unknown') for las in las_objects]
    reference = next((i for i in infos if well_key(i)[1]), None)
    if reference is None:
        return True, names
    is_same = all(same_well(reference, info) is not False for info in infos)
    return is_same, names


def count_unidentified(las_objects: List[Any]) -> int:
    """Number of files whose header has no usable well identifier."""
    return sum(
        1 for las in las_objects
        if not well_key(getattr(las, 'well_info', None) or {})[1]
    )


_LAS_UNIT_DEFAULTS = {
    "DEPTH": "FT",
    "GR": "API",
    "RHOB": "G/CC",
    "NPHI": "V/V",
    "DT": "US/F",
    "RT": "OHMM",
    "RM": "OHMM",
    "RS": "OHMM",
    "SP": "MV",
    "CALI": "IN",
    "DRHO": "G/CC",
    "PEF": "B/E",
    "SW": "V/V",
    "SW_ARCHIE": "V/V",
    "SW_INDO": "V/V",
    "SW_SIMAN": "V/V",
    "SW_WS": "V/V",
    "SW_DW": "V/V",
    "SWT_WS": "V/V",
    "SWT_DW": "V/V",
    "PHIE": "V/V",
    "PHID": "V/V",
    "PHIN": "V/V",
    "PHIT": "V/V",
    # LRLC and later-phase curves; flags and AI stay UNITLESS (AI's real unit
    # (G/CC)(M/S) is not a legal token for _resolve_las_unit)
    "TVD_CALC": "FT",
    "RT_SW": "OHMM",
    "RT_CUT": "OHMM",
    "RT_SAND": "OHMM",
    "RT_PYR": "OHMM",
    "RT_INV": "OHMM",
    "RT_DECON": "OHMM",
    "RXO_INV": "OHMM",
    "BVW": "V/V",
    "VLAM": "V/V",
    "VDISP": "V/V",
    "PHI_SAND": "V/V",
    "VPYR": "V/V",
    "SW_BASE": "V/V",
    "QV_EST": "MEQ/ML",
    "DI_INV": "IN",
    "AI": "UNITLESS",
    "LRLC_FLAG": "UNITLESS",
    "LRLC_SCORE": "UNITLESS",
    "WATER_FREE_FLAG": "UNITLESS",
    "NET_PAY_BASE_FLAG": "UNITLESS",
    "TS_CLASS": "UNITLESS",
    "ELASTIC_FLAG": "UNITLESS",
    "M_VAR": "UNITLESS",
    "N_VAR": "UNITLESS",
    "VPVS": "UNITLESS",
}


def _safe_las_text(value: Any, default: str) -> str:
    """Return one-line LAS text without delimiter/control characters."""
    text = default if value is None else str(value)
    text = " ".join(text.replace("\r", " ").replace("\n", " ").split())
    return text.replace(":", "_") or default


def _safe_las_mnemonics(columns: List[str]) -> List[Tuple[str, str]]:
    """Map source columns to deterministic LAS-safe unique mnemonics."""
    pairs = []
    used = {"DEPTH"}
    for column in columns:
        if column == "DEPTH":
            continue
        base = re.sub(r"[^A-Za-z0-9]+", "_", str(column).strip()).strip("_").upper()
        base = base or "CURVE"
        candidate = base
        suffix = 2
        while candidate in used:
            candidate = f"{base}_{suffix}"
            suffix += 1
        used.add(candidate)
        pairs.append((column, candidate))
    return pairs



def _despiked_unit(mnemonic: str) -> Optional[str]:
    """The unit of ``RHOB`` for ``RHOB_DSP``; None for any other curve."""
    from modules.conditioning import despike_source
    return _LAS_UNIT_DEFAULTS.get(despike_source(mnemonic) or "")


def _ml_unit(mnemonic: str) -> str:
    """Unit of a model column (``NPHI_ML``, ``RHOB_FILLED``, ``PERM_ML``), else UNITLESS."""
    from modules.ml.provenance import ml_units
    return ml_units().get(mnemonic, "UNITLESS")

def _resolve_las_unit(source_column: str, safe_mnemonic: str, well_info: Dict) -> str:
    """Resolve a deterministic, delimiter-safe unit for a curve."""
    curve_info = well_info.get("curve_info", {}) if isinstance(well_info, dict) else {}
    source_info = curve_info.get(source_column, {}) if isinstance(curve_info, dict) else {}
    declared = source_info.get("unit") if isinstance(source_info, dict) else None
    unit = declared or _LAS_UNIT_DEFAULTS.get(safe_mnemonic) or _despiked_unit(
        safe_mnemonic) or _ml_unit(safe_mnemonic)
    unit = re.sub(r"[^A-Za-z0-9/%._-]+", "", str(unit).upper())
    return unit or "UNITLESS"


def _format_las_column(col: pd.Series) -> list:
    """Format one curve column of LAS data rows (numeric: %.4f, NaN: -999.25)."""
    if pd.api.types.is_numeric_dtype(col) and not pd.api.types.is_complex_dtype(col):
        arr = col.to_numpy(dtype=float, na_value=np.nan)
        out = np.char.mod('%.4f', arr).astype(object)
        out[np.isnan(arr)] = "-999.2500"
        return out.tolist()
    values = []
    for val in col.tolist():
        if pd.isna(val):
            values.append("-999.2500")
        elif isinstance(val, (int, float, np.integer, np.floating)):
            values.append(f"{val:.4f}")
        else:
            # Preserve discrete/string curve labels instead of applying a
            # numeric format specifier to them.
            values.append(_safe_las_text(val, ""))
    return values


def export_merged_las(merged_df: pd.DataFrame, 
                      well_info: Dict,
                      output_path: str = None,
                      curve_descriptions: Optional[Dict[str, str]] = None) -> str:
    """
    Export merged DataFrame to LAS format.
    
    Args:
        merged_df: Merged DataFrame
        well_info: Well information dictionary
        output_path: Output file path
        curve_descriptions: Optional {column name: description} for the curve
            lines; other columns keep the column name as description
        
    Returns:
        LAS file content as string
    """
    from datetime import datetime

    if 'DEPTH' not in merged_df.columns:
        raise ValueError("merged_df must contain a DEPTH column")
    if merged_df.empty:
        raise ValueError("merged_df must contain at least one row")
    if not pd.api.types.is_numeric_dtype(merged_df['DEPTH']):
        raise ValueError("merged_df DEPTH column must be numeric")

    # LAS data sections are depth ordered. Sort a caller-supplied frame before
    # calculating header ranges/step or serializing rows, rather than emitting
    # a syntactically plausible but non-monotonic file.
    merged_df = merged_df.sort_values('DEPTH', kind='stable').reset_index(drop=True)
    curve_pairs = _safe_las_mnemonics(list(merged_df.columns))
    
    lines = []
    
    # Version section
    lines.append("~VERSION INFORMATION")
    lines.append(" VERS.                          2.0 : CWLS LAS - VERSION 2.0")
    lines.append(" WRAP.                           NO : One line per depth step")
    lines.append("")
    
    # Well section
    raw_well_name = (
        well_info.get('well_name', 'MERGED')
        if isinstance(well_info, dict)
        else 'MERGED'
    )
    well_name = _safe_las_text(raw_well_name, 'MERGED')
    lines.append("~WELL INFORMATION")
    lines.append(f" WELL.                 {well_name} : WELL NAME")
    lines.append(f" STRT.FT            {merged_df['DEPTH'].min():.2f} : START DEPTH")
    lines.append(f" STOP.FT            {merged_df['DEPTH'].max():.2f} : STOP DEPTH")
    depth_steps = merged_df['DEPTH'].diff().dropna()
    step_ft = float(depth_steps.median()) if len(depth_steps) else 0.0
    lines.append(f" STEP.FT            {step_ft:.4f} : STEP")
    lines.append(f" NULL.              -999.2500 : NULL VALUE")
    lines.append(f" COMP.              PETROPHYTER : COMPANY")
    lines.append(f" DATE.              {datetime.now().strftime('%Y-%m-%d')} : LOG DATE")
    lines.append("")
    
    # Curve section
    lines.append("~CURVE INFORMATION")
    lines.append(" DEPTH.FT                        : DEPTH")
    for source_col, safe_col in curve_pairs:
        unit = _resolve_las_unit(source_col, safe_col, well_info)
        if curve_descriptions and source_col in curve_descriptions:
            description = _safe_las_text(curve_descriptions[source_col], source_col)
        else:
            description = _safe_las_text(source_col, safe_col)
        lines.append(f" {safe_col}.{unit:<12} : {description}")
    lines.append("")
    
    # Data section
    lines.append("~A DEPTH " + " ".join(safe for _, safe in curve_pairs))
    
    columns = [np.char.mod('%.2f', merged_df['DEPTH'].to_numpy(dtype=float))]
    for source_col, _safe_col in curve_pairs:
        columns.append(_format_las_column(merged_df[source_col]))
    lines.extend(" ".join(vals) for vals in zip(*columns))

    content = "\n".join(lines)
    
    if output_path:
        # Write UTF-8 explicitly; the Windows default (CP1252) can fail on
        # well names containing non-ASCII characters.
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(content)

    return content

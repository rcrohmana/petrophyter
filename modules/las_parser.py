"""
LAS File Parser Module for Petrophyter
Handles reading and parsing LAS 2.0 format files
"""

import logging
import math
import lasio
import pandas as pd
from typing import Dict, List, Tuple, Optional, Any

from .las_utils import (
    COMMON_NULL_VALUES,
    DEPTH_COLUMN_CANDIDATES,
    check_depth_range,
    mask_intake_nonpositive,
    normalize_curve_units,
    replace_null_values,
    well_key,
)

logger = logging.getLogger(__name__)

# COMMON_NULL_VALUES is imported from las_utils and re-exported here so existing
# callers/tests can keep importing it from this module. las_parser and
# las_handler now share the one definition, so their null lists cannot drift.

# Depth-unit tokens.
_METER_UNITS = {'M', 'METER', 'METERS', 'METRE', 'METRES'}
_FEET_UNITS = {'FT', 'F', 'FEET', 'FOOT'}


_OHMM_UNITS = {'OHMM', 'OHM.M', 'OHM-M', 'OHM M', 'OHM*M', 'OHMS.M', 'OHM/M', 'OHMMETER', 'OHM-METER'}
_DEGF_UNITS = {'DEGF', 'F', 'DEG F', 'DEG_F', 'FAHRENHEIT'}
_DEGC_UNITS = {'DEGC', 'C', 'DEG C', 'DEG_C', 'CELSIUS'}
MUD_RMF_RANGE = (0.005, 20.0)           # ohm.m
MUD_TEMP_RANGE = (32.0, 400.0)          # degF


def _unit_key(unit) -> str:
    return str(unit or '').upper().replace('°', '').strip()


def _resistivity_ohmm(value, unit):
    """``(ohm.m, assumed)`` or ``(None, False)`` when the unit is not ohm.m."""
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        return None, False
    key = _unit_key(unit)
    if not key:
        return float(value), True
    return (float(value), False) if key in _OHMM_UNITS else (None, False)


def _temperature_degf(value, unit):
    """``(degF, assumed)`` or ``(None, False)`` when the unit is unknown."""
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        return None, False
    key = _unit_key(unit)
    if not key:
        return float(value), True
    if key in _DEGF_UNITS:
        return float(value), False
    if key in _DEGC_UNITS:
        return float(value) * 9.0 / 5.0 + 32.0, False
    return None, False


def mud_header_proposal(well_info) -> Dict[str, Any]:
    """Mud values of a LAS header as a proposal in ohm.m and degF; nothing is applied.

    Keys (present only when the header gives a usable value): ``rmf`` and ``rmf_temp`` for the mud
    filtrate, ``mud_rm`` and ``mud_rm_temp`` for the mud itself, ``bht`` (degF). ``assumed`` lists the
    keys whose unit was missing and taken as ohm.m / degF; ``skipped`` maps a name to the reason a
    header value was not offered (unknown unit or outside the plausible range).
    """
    info = well_info or {}
    out: Dict[str, Any] = {}
    assumed: List[str] = []
    skipped: Dict[str, str] = {}
    for name in ('rmf', 'mud_rm'):
        if name not in info:
            continue
        value, was_assumed = _resistivity_ohmm(info.get(name), info.get(f'{name}_unit'))
        if value is None:
            skipped[name] = 'unit is not ohm.m'
        elif not MUD_RMF_RANGE[0] <= value <= MUD_RMF_RANGE[1] and name == 'rmf':
            skipped[name] = 'outside the plausible range'
        elif value <= 0:
            skipped[name] = 'outside the plausible range'
        else:
            out[name] = value
            if was_assumed:
                assumed.append(name)
    for name in ('rmf_temp', 'mud_rm_temp', 'bht'):
        if name not in info:
            continue
        value, was_assumed = _temperature_degf(info.get(name), info.get(f'{name}_unit'))
        if value is None:
            skipped[name] = 'unit is not °F or °C'
        elif not MUD_TEMP_RANGE[0] <= value <= MUD_TEMP_RANGE[1]:
            skipped[name] = 'outside the plausible range'
        else:
            out[name] = value
            if was_assumed:
                assumed.append(name)
    out['assumed'] = assumed
    out['skipped'] = skipped
    return out


class LASParser:
    """
    LAS file parser class that handles reading and extracting data from LAS files.
    """

    # Curve mnemonic aliases per curve type. Defined at class level so it is
    # not rebuilt on every find_curve_by_type call.
    CURVE_ALIASES = {
        'GR':    ['GR', 'CGR', 'SGR', 'GAMMA', 'GAMMARAY'],
        'RHOB':  ['RHOB', 'RHOZ', 'DEN', 'DENSITY', 'ZDEN'],
        # Neutron porosity: CN dan CNC umum dipakai sebagai mnemonic neutron porosity
        'NPHI':  ['NPHI', 'TNPH', 'NEU', 'NEUTRON', 'NPOR', 'PHIN', 'CN', 'CNC', 'SNP'],
        'DT':    ['DT', 'DTC', 'AC', 'SONIC', 'DTCO'],
        # Deep resistivity: RILD termasuk alias RT/ILD (deep)
        'RT':    ['RT', 'LLD', 'ILD', 'RD', 'RESD', 'LLG', 'RILD', 'RDEEP'],
        # Medium resistivity: RILM = medium induction resistivity
        'RM':    ['RM', 'RILM', 'RMED', 'RIM'],
        # Shallow resistivity
        'RS':    ['RS', 'LLS', 'ILS', 'RESS', 'RXOZ', 'RSHALLOW'],
        'DEPTH': ['DEPTH', 'DEPT', 'MD', 'TVD', 'TDEP'],
        # True vertical depth curve (formation temperature on TVD); never the depth index
        'TVD':   ['TVD', 'TVDKB', 'TVDRKB', 'TVDRT', 'TVDBRT'],
        'SP':    ['SP', 'SSP', 'SPONT'],
        'CALI':  ['CALI', 'CAL', 'CALIPER', 'HCAL'],
        # Bit size, for the washout fill of the log
        'BS':    ['BS', 'BIT', 'BITSIZE', 'BSIZE'],
        # Density correction: ZCOR umum dipakai sebagai bulk density correction
        'DRHO':  ['DRHO', 'DPHI_CORR', 'DCOR', 'ZCOR', 'ZCORR'],
        'PEF':   ['PEF', 'PE', 'PEFZ'],
        # Spectral gamma components
        'K':     ['K', 'POTA', 'POTASSIUM'],
        'TH':    ['TH', 'THOR', 'THORIUM'],
        'U':     ['U', 'URAN', 'URANIUM'],
        'KTH':   ['KTH'],  # GR minus Uranium
        # Other curves
        'SPD':   ['SPD'],
        'TTEN':  ['TTEN'],
        # LRLC auxiliary roles (appended; RXOZ stays under RS)
        'RXO':   ['RXO', 'MSFL', 'MCFL', 'RXO8'],
        'DTS':   ['DTS', 'DTSM', 'DTSH', 'DT2', 'DTSD'],
    }

    def __init__(self):
        self.las = None
        self.well_info = {}
        self.curve_info = {}
        self.data = None
        self.null_value = -999.25
        # Depth-unit provenance (populated during _extract_data):
        self.original_depth_unit: Optional[str] = None  # None => not detected
        self.depth_unit_detected: bool = False
        self.depth_unit_warning: Optional[str] = None
        # Curve-unit normalisation notes (converted / inferred / suspicious
        # units). Always a list so the UI can read it without a None check.
        self.unit_warnings: List[str] = []
        self.encoding_warning: bool = False
        self.last_error: Optional[str] = None
        
    def read_las(self, file_path: str) -> bool:
        """
        Read a LAS file and parse its contents.
        
        Args:
            file_path: Path to the LAS file
            
        Returns:
            True if successful, False otherwise
        """
        self.last_error = None
        try:
            self.las = lasio.read(file_path)
            self._extract_well_info()
            self._extract_curve_info()
            self._extract_data()
            return True
        except Exception as e:
            self.last_error = str(e)
            logger.error("Error reading LAS file: %s", e)
            return False
    
    def read_las_from_buffer(self, file_buffer) -> bool:
        """
        Read a LAS file from a file buffer (for Streamlit uploads).
        
        Args:
            file_buffer: File buffer object
            
        Returns:
            True if successful, False otherwise
        """
        self.last_error = None
        try:
            import io

            self.encoding_warning = False

            # Read the file content
            file_buffer.seek(0)
            content = file_buffer.read()
            
            # Handle both bytes and string content. Try common encodings
            # before falling back to lossy replacement so that non-ASCII well
            # names (Latin-1/CP1252) survive instead of becoming U+FFFD.
            if isinstance(content, bytes):
                content = self._decode_bytes(content)

            # Create StringIO object for lasio
            string_io = io.StringIO(content)

            # Read with lasio (handles wrapped files automatically)
            self.las = lasio.read(string_io)
            self._extract_well_info()
            self._extract_curve_info()
            self._extract_data()
            return True
        except Exception as e:
            self.last_error = str(e)
            logger.error("Error reading LAS file: %s", e, exc_info=True)
            return False

    def _decode_bytes(self, content: bytes) -> str:
        """Decode raw LAS bytes, trying common encodings before lossy replace."""
        try:
            return content.decode('utf-8')
        except UnicodeDecodeError:
            # A successful legacy-codec fallback is still noteworthy: the UI
            # should tell the user that the source was not UTF-8.
            self.encoding_warning = True
            for enc in ('cp1252', 'latin-1'):
                try:
                    logger.warning(
                        "LAS content is not UTF-8; decoded using %s", enc
                    )
                    return content.decode(enc)
                except UnicodeDecodeError:
                    continue

        # Last resort: replace undecodable bytes and keep the warning set.
        logger.warning("LAS content could not be decoded cleanly; using lossy fallback")
        return content.decode('utf-8', errors='replace')
    
    def _extract_well_info(self):
        """Extract well header information."""
        if self.las is None:
            return
            
        well_name = self._get_header_value('WELL', 'Unknown')
        if isinstance(well_name, str):
            well_name = well_name.strip()
        self.well_info = {
            'well_name': well_name,
            'field': self._get_header_value('FLD', 'Unknown'),
            'company': self._get_header_value('COMP', 'Unknown'),
            'start_depth': self._get_header_value('STRT', 0),
            'stop_depth': self._get_header_value('STOP', 0),
            'step': self._get_header_value('STEP', 0),
            'null_value': self._get_header_value('NULL', -999.25),
            'depth_unit': self._get_depth_unit(),
            # Identity / provenance fields: None when the header lacks them.
            'uwi': self._get_text('UWI'),
            'api': self._get_text('API'),
            'location': self._get_text('LOC'),
            'service_company': self._get_text('SRVC'),
            'date': self._get_text('DATE'),
        }
        self._extract_header_parameters()
        key, identified = well_key(self.well_info)
        self.well_info['well_key'] = key
        self.well_info['well_identified'] = identified
        # Guard against a non-numeric NULL from the header (e.g. lasio returning
        # an empty string), which would break the abs() null comparison later.
        null_val = pd.to_numeric(self.well_info['null_value'], errors='coerce')
        self.null_value = -999.25 if pd.isna(null_val) else float(null_val)
        self.well_info['null_value'] = self.null_value
        
    def _get_header_value(self, mnemonic: str, default: Any) -> Any:
        """Get a value from LAS header."""
        try:
            return self.las.well[mnemonic].value
        except (KeyError, AttributeError):
            return default
    
    def _get_header_item(self, *mnemonics: str):
        """Return the first non-empty header item among mnemonics.

        Looks in the well section and then the parameter section (lasio keeps
        KB/GL/BHT/TD style entries in either, depending on the file).
        """
        for section in (getattr(self.las, 'well', None), getattr(self.las, 'params', None)):
            if section is None:
                continue
            for mnemonic in mnemonics:
                try:
                    item = section[mnemonic]
                except (KeyError, AttributeError, IndexError):
                    continue
                value = getattr(item, 'value', None)
                if value is None or str(value).strip() == '':
                    continue
                if isinstance(value, (int, float)) and abs(float(value) + 999.25) < 0.01:
                    continue
                return item
        return None

    def _get_text(self, mnemonic: str) -> Optional[str]:
        """Header value as stripped text, or None when absent/blank."""
        item = self._get_header_item(mnemonic)
        return None if item is None else str(item.value).strip()

    def _extract_header_parameters(self):
        """Capture elevations, datum, temperature and total depth when present."""
        numeric_specs = {
            'kb_elevation': ('KB', 'EKB'),
            'gl_elevation': ('GL', 'EGL'),
            'df_elevation': ('DF', 'EDF'),
            'bht': ('BHT', 'MRT'),
            'td': ('TD', 'TDL', 'TDD'),
            # Mud values of the header; the mud RM is not the medium resistivity curve.
            'rmf': ('RMF',),
            'rmf_temp': ('MFST', 'MFT', 'RMFT', 'RMF_TEMP'),
            'mud_rm': ('RM',),
            'mud_rm_temp': ('MST',),
            # Kept as text when it is no plain number, such as 8 1/2 (modules.hole_size).
            'bit_size': ('BS', 'BIT', 'BITSIZE', 'BSIZE'),
        }
        for name, mnemonics in numeric_specs.items():
            item = self._get_header_item(*mnemonics)
            if item is None:
                continue
            number = pd.to_numeric(item.value, errors='coerce')
            self.well_info[name] = str(item.value).strip() if pd.isna(number) else float(number)
            unit = (getattr(item, 'unit', '') or '').strip()
            if unit:
                self.well_info[f'{name}_unit'] = unit
            elif name == 'bht' and not isinstance(self.well_info[name], str):
                # No unit: stays degF as before, but the assumption is flagged.
                # It is not guessed from the depth unit: 194 is plausible in
                # both degF and degC (I7).
                self.well_info['bht_unit_assumed'] = True
        for name, mnemonic in (('permanent_datum', 'PDAT'), ('depth_measured_from', 'DMF')):
            text = self._get_text(mnemonic)
            if text:
                self.well_info[name] = text
        # Deviation entries, kept in degrees: a hint that the well is not vertical.
        for name, mnemonics in (('max_deviation', ('MDEV', 'MAXDEV', 'HDEV', 'MHD')),
                                ('inclination', ('DEVI', 'DEV', 'INCL'))):
            degrees = self._header_degrees(mnemonics)
            if degrees is not None:
                self.well_info[name] = degrees

    _DEGREE_UNITS = ('DEG', 'DEGREES', 'DEGR')
    _RADIAN_UNITS = ('RAD', 'RADIANS')

    def _header_degrees(self, mnemonics) -> Optional[float]:
        """First numeric header entry among ``mnemonics`` as degrees, else None.

        A missing unit counts as degrees, a radian unit is converted and any
        other unit is skipped. MHD is read only when its unit says degrees,
        because the mnemonic is also used for other quantities.
        """
        for mnemonic in mnemonics:
            item = self._get_header_item(mnemonic)
            if item is None:
                continue
            number = pd.to_numeric(item.value, errors='coerce')
            if pd.isna(number):
                continue
            unit = (getattr(item, 'unit', '') or '').strip().upper()
            if unit in self._RADIAN_UNITS:
                return math.degrees(float(number))
            if unit in self._DEGREE_UNITS or (unit == '' and mnemonic != 'MHD'):
                return float(number)
        return None

    def _get_depth_unit(self) -> Optional[str]:
        """
        Determine the depth unit from the LAS file.

        Returns the declared unit (upper-cased) or None when it cannot be
        determined. Returning None (rather than silently defaulting to 'M')
        lets _extract_data avoid a wrong meters->feet conversion on feet-native
        files that omit the unit.
        """
        try:
            strt_unit = self.las.well['STRT'].unit
            if strt_unit and strt_unit.strip():
                return strt_unit.strip().upper()
        except (KeyError, AttributeError):
            pass
        # STRT carries no unit: fall back to the depth (first) curve's unit.
        try:
            curve_unit = self.las.curves[0].unit
            if curve_unit and curve_unit.strip():
                return curve_unit.strip().upper()
        except (IndexError, AttributeError):
            pass
        return None  # Undetected
    
    def _extract_curve_info(self):
        """Extract curve information."""
        if self.las is None:
            return
            
        self.curve_info = {}
        for curve in self.las.curves:
            self.curve_info[curve.mnemonic] = {
                'unit': curve.unit if curve.unit else '',
                'description': curve.descr if curve.descr else '',
                'data_type': str(curve.data.dtype),
            }
    
    def _extract_data(self):
        """Extract log data as a DataFrame."""
        if self.las is None:
            return
            
        self.data = self.las.df().reset_index()
        depth_source = None  # mnemonic the DEPTH column came from

        # Find the depth column (candidates shared with las_handler via las_utils)
        for col in DEPTH_COLUMN_CANDIDATES:
            if col in self.data.columns:
                self.data = self.data.rename(columns={col: 'DEPTH'})
                depth_source = col
                break

        # If depth is still in index
        if 'DEPTH' not in self.data.columns:
            if self.data.index.name in DEPTH_COLUMN_CANDIDATES or self.data.index.name is None:
                self.data = self.data.reset_index()
                first_col = self.data.columns[0]
                # Only force-rename the first column to DEPTH if it is numeric;
                # a non-numeric first column is almost certainly not depth.
                if pd.api.types.is_numeric_dtype(self.data[first_col]):
                    depth_source = str(first_col)
                    self.data = self.data.rename(columns={first_col: 'DEPTH'})

        # Convert depth to FEET, but only when the source unit is positively
        # known to be meters. When the unit is undetected we do NOT silently
        # convert (that corrupts feet-native files); we leave depth as-is and
        # record a warning the UI can surface.
        detected_unit = self.well_info.get('depth_unit')  # None if undetected
        self.original_depth_unit = detected_unit
        self.depth_unit_detected = detected_unit is not None
        self.depth_unit_warning = None
        self.well_info['original_depth_unit'] = detected_unit

        # A TVD mnemonic as the depth column means the log is not on measured
        # depth; flag it so the user does not mix it with MD core/tops depths.
        is_tvd = depth_source is not None and depth_source.upper() == 'TVD'
        self.well_info['depth_reference'] = 'TVD' if is_tvd else 'MD'
        tvd_warning = (
            "Depth column is TVD (true vertical depth); core and tops depths "
            "are usually measured depth (MD)."
        ) if is_tvd else None

        if detected_unit in _METER_UNITS:
            # Convert meters to feet (1 m = 3.28084 ft)
            self.data['DEPTH'] = self.data['DEPTH'] * 3.28084
            for key in ('start_depth', 'stop_depth', 'step'):
                value = pd.to_numeric(self.well_info.get(key), errors='coerce')
                if not pd.isna(value):
                    self.well_info[key] = float(value) * 3.28084
            # A TD without a unit sits next to depths in metres: take it as
            # metres too, and say so (I7).
            td = self.well_info.get('td')
            if isinstance(td, (int, float)) and not self.well_info.get('td_unit'):
                self.well_info['td'] = float(td) * 3.28084
                self.well_info['td_unit'] = 'FT'
                self.well_info['td_unit_assumed'] = True
            self.well_info['depth_unit'] = 'FT'
            self.well_info['converted_from_meters'] = True
            logger.info("Converted depth from %s to FT", detected_unit)
        elif detected_unit in _FEET_UNITS:
            self.well_info['depth_unit'] = 'FT'
            self.well_info['converted_from_meters'] = False
        else:
            # Undetected unit: assume already in feet (the app's working unit)
            # and do not convert. Warn instead of silently transforming depth.
            self.well_info['depth_unit'] = 'FT'
            self.well_info['converted_from_meters'] = False
            self.depth_unit_warning = (
                "Depth unit not declared in LAS header; depth values were left "
                "unchanged (assumed feet). Verify units if core/tops depths do "
                "not align."
            )
            logger.warning(self.depth_unit_warning)

        if tvd_warning:
            logger.warning(tvd_warning)
            self.depth_unit_warning = (
                f"{self.depth_unit_warning} {tvd_warning}"
                if self.depth_unit_warning else tvd_warning
            )

        # Replace null values with NaN. Both the declared header NULL and the
        # common undeclared sentinels are handled by the shared helper (same
        # dtype set and tolerance as the merge path in las_handler), so a file
        # null-handles identically whether it is loaded singly or merged.
        replace_null_values(self.data, [self.null_value] + COMMON_NULL_VALUES)

        # Resistivity, density and sonic readings <= 0 are tool-off or casing
        # values, not measurements: treat them like null sentinels (I1, I2).
        mask_warnings = mask_intake_nonpositive(self.data, self.curve_info)

        # Bring neutron / density / sonic curves to the app's working units.
        self.data, self.curve_info, unit_warnings = normalize_curve_units(
            self.data, self.curve_info
        )
        self.unit_warnings = mask_warnings + unit_warnings

        # A depth outside any real well is a unit error, not a grid (H5).
        if 'DEPTH' in self.data.columns:
            check_depth_range(self.data['DEPTH'], depth_source or 'DEPTH')

        # Store null value info
        self.null_values_replaced = True
        
    def get_available_curves(self) -> List[str]:
        """Get list of available curve mnemonics."""
        if self.data is None:
            return []
        return list(self.data.columns)
    
    def get_curve_data(self, mnemonic: str) -> Optional[pd.Series]:
        """Get data for a specific curve."""
        if self.data is None:
            return None
        if mnemonic in self.data.columns:
            return self.data[mnemonic]
        return None
    
    def get_depth_range(self) -> Tuple[float, float]:
        """Get the depth range of the data."""
        if self.data is None or 'DEPTH' not in self.data.columns:
            return (0, 0)
        return (self.data['DEPTH'].min(), self.data['DEPTH'].max())
    
    def get_data_in_range(self, top: float, bottom: float) -> pd.DataFrame:
        """Get data within a specified depth range."""
        if self.data is None:
            return pd.DataFrame()
        mask = (self.data['DEPTH'] >= top) & (self.data['DEPTH'] <= bottom)
        return self.data[mask].copy()
    
    def find_curve_by_type(self, curve_type: str) -> Optional[str]:
        """
        Find a curve mnemonic by its type.
        
        Args:
            curve_type: Type of curve ('GR', 'RHOB', 'NPHI', 'DT', 'RT', 'DEPTH')
            
        Returns:
            The mnemonic of the found curve or None
        """
        return find_curve(self.get_available_curves(), curve_type)


def find_curve(columns, curve_type: str) -> Optional[str]:
    """The first of ``columns`` that is an alias of ``curve_type`` (case-insensitive), or None.

    Aliases are tried in order, so the preferred mnemonic wins when several are present.
    """
    aliases = LASParser.CURVE_ALIASES.get(curve_type)
    if not aliases:
        return None
    available = [str(c) for c in columns]
    for alias in aliases:
        if alias in available:
            return alias
        # Case insensitive search
        for curve in available:
            if curve.upper() == alias.upper():
                return curve
    return None


def load_las_file(file_path: str) -> Optional[LASParser]:
    """
    Convenience function to load a LAS file.
    
    Args:
        file_path: Path to the LAS file
        
    Returns:
        LASParser object if successful, None otherwise
    """
    parser = LASParser()
    if parser.read_las(file_path):
        return parser
    return None


def load_las_from_buffer(file_buffer) -> Optional[LASParser]:
    """
    Convenience function to load a LAS file from buffer.
    
    Args:
        file_buffer: File buffer object
        
    Returns:
        LASParser object if successful, None otherwise
    """
    parser = LASParser()
    if parser.read_las_from_buffer(file_buffer):
        return parser
    return None

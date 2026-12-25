"""Machine-learning tools: log imputation, permeability and rock-type prediction.

Only this module imports scikit-learn at the top level. Everything else in the package imports
it inside functions, so ``dataset``, ``features``, ``config`` and ``inputs`` work without it and a
run never needs it: predictions are made by the service and handed to a run as columns.
"""

try:
    import sklearn
    HAS_SKLEARN = True
    SKLEARN_VERSION = sklearn.__version__
except Exception:                      # ImportError, or a DLL load failure in a damaged bundle
    sklearn = None
    HAS_SKLEARN = False
    SKLEARN_VERSION = ""

TASKS = ("impute", "perm", "rocktype", "property")
# Interpreted properties a model can reproduce from the logs (trained on the results of a run).
PROPERTY_TARGETS = ("VSH", "PHIE", "PHIT", "SW")
# Tasks whose model is named by a target curve.
TARGET_TASKS = ("impute", "property")
# Curve types a filled curve may replace in a run. A filled GR or RT carries a stated risk
# (``MLSpec.risks``): it is shown where the curve is switched on and in every run that uses it.
RUN_INPUT_TYPES = ("NPHI", "RHOB", "DT", "GR", "RT")
IMPUTE_TARGETS = ("NPHI", "RHOB", "DT", "GR", "RT")
# Flag values shared by every ML column.
FLAG_NONE, FLAG_OK, FLAG_REDUCED = 0, 1, 2

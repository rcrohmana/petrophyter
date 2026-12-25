[Back to README](../README.md)

# Troubleshooting

## LAS File Does Not Load

- Check the file encoding; UTF-8 is recommended.
- Verify that the file uses LAS version 1.2 or 2.0.

## Calculations Seem Wrong

- Verify the input curve units in the LAS header.
- Check the shale parameter values.
- Ensure that depth uses the correct unit, feet or meters.

## Machine Learning

- **"scikit-learn is not available in this installation."** The tab needs scikit-learn. From source, run `pip install -r requirements.txt`. The installer includes it.
- **Train is disabled.** The reason is shown beside the button: too few rows, plugs or classes, no well ticked, or an analysis running.
- **Models show "Out of date: retrain" after loading a session.** Trained models are not saved. Use the button in the load banner or **Retrain all**; the same data gives the same model.
- **A run warns that a filled curve, the classifier or PERM_ML is not available.** The model was not retrained, was not applied to that well, or the well's data or the rock-type definitions changed since. Apply the model again.
- **The ML choice of Primary permeability is greyed out.** The active well holds no current `PERM_ML`. Train a permeability model and apply it to the well.
- **A well cannot take a model.** A curve in its LAS file is already named like a model column (for example `NPHI_ML`). Rename it and load the well again.

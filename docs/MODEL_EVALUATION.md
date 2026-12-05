# TerraSignal Machine Learning Validation & Model Evaluation Protocol

## 1. Separation of Descriptive and Predictive Modeling

- **Descriptive Risk Mapping** (`backend/app/analytics/eda.py`):
  - K-Means / DBSCAN clustering groups spatial cells by thermal, vegetative, built-density, and population regimes.
  - Isolation Forest flags multi-feature thermal anomalies without supervised target labels.
- **Predictive Modeling** (`backend/app/ml/engine.py`):
  - **Regression Target**: `lst_celsius` (°C) per spatial cell and date.
  - **Classification Target**: Top-quintile high-heat cells (`lst_celsius >= P80` computed strictly on training data to avoid threshold leakage).

## 2. Anti-Leakage Validation Architecture

1. **Spatial Blocking (`spatial_block_id`)**:
   - Spatial units are partitioned into a $3 \times 3$ geographic grid of blocks from centroid longitude/latitude quantiles.
   - `GroupKFold` ensures entire spatial blocks are held out together so adjacent autocorrelated pixels do not inflate accuracy.
2. **Chronological Holdout**:
   - The most recent observation date is held out completely from training and used as an unseen temporal evaluation slice.
3. **Mandatory Baselines**:
   - **Mean Persistence Baseline**: Constant prediction equal to training-set target mean.
   - **Ridge Linear Baseline**: Standardized `Ridge(alpha=1.0)` (or `LogisticRegression` for classification) to verify non-linear tree ensembles add genuine explanatory power.

## 3. Metrics & Uncertainty Reporting

- **Regression**: MAE (°C), RMSE (°C), $R^2$, Spatial CV Mean RMSE, and empirical residual standard deviation (`residual_std`) used to emit 95% prediction intervals ($\hat{y} \pm 1.96 \cdot \sigma_{\text{res}}$).
- **Classification**: F1, Precision, Recall, ROC-AUC, and training-derived P80 °C threshold.
- **Explainability**: `shap.TreeExplainer` produces global mean `|SHAP|` rankings and top-3 local drivers per cell prediction.

## 4. Model Limitations

- Models trained on historical clear-sky Landsat scenes cannot be extrapolated as multi-decade climate projections or multi-day numerical weather forecasts.
- ERA5-Land meteorological predictors (~9 km) vary smoothly across city-scale AOIs; local spatial contrast originates from Landsat, Sentinel-2, and OSM covariates.

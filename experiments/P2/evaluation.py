






from __future__ import annotations

import json
import math
from typing import Iterable, Optional

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy import stats
from scipy.integrate import quad

try:
    from . import config
    from . import survival
except ImportError:
    import config
    import survival



NON_METRIC_COLUMNS = {
    "replication", "random_seed", "system_a_seed", "worker_seed",
    "prediction_seed", "workstation_seed", "job_arrivals_seed",
    "survival_scoring_seed", "training_observations",
    "training_event_budget", "evaluation_event_budget",
    "training_raw_events_received", "evaluation_raw_events_received",
    "training_completed_observations", "evaluation_completed_observations",
    "forecast_matched_episodes", "sampling_n", "sampling_forecast_n",
    "survival_completed_n", "survival_censored_n", "survival_forecast_n",
    "survival_nll_n", "survival_nll_unavailable_n", "survival_crps_n",
    "survival_interval_n", "elapsed_state_time",
    "sampling_prediction_available_episodes", "sampling_prediction_total_episodes",
    "forecast_match_coverage", "sampling_distribution_n", "sampling_mean_fallback_n",
     "sampling_unavailable_n", "sampling_comparable_n",
    "sampling_fallback_n", "sampling_unverified_n", "sampling_category_count_check",
    "sampling_category_count_matches_eligible", "survival_primary_comparable_n",
    "primary_episode_id_match", "primary_episode_ids",
    "distribution_fit_sample_count", "distribution_fit_candidate_count",
}


RAW_PREDICTION_COLUMNS = [
    "scenario", "training_event_budget", "training_observations",
    "evaluation_event_budget", "training_raw_events_received",
    "evaluation_raw_events_received", "replication", "worker_seed",
    "system_a_seed", "prediction_seed", "prediction_index", "episode_id",
    "operational_state", "current_state", "job_id", "current_worker_id",
    "actual_duration", "actual_start_timestamp", "actual_end_timestamp",
    "duration_semantics", "forecast_origin", "elapsed_state_time",
    "forecast_matched", "sampled_duration", "sampled_predicted_duration",
    "predicted_transition_timestamp", "absolute_timing_error",
    "signed_timing_error", "timing_evaluable",  "mean_duration_fallback", "sampling_source", "sampling_fallback_used",
    "sampling_fallback_reason", "sampling_status", "evaluation_category",
    "sampling_primary_comparable", "sampling_primary_exclusion_reason",
    "fallback_audit_status", "markov_status",
    "prediction_available", "prediction_unavailable_reason", "model_source",
    "used_global_fallback", "prediction_coverage",
]

SURVIVAL_FORECAST_COLUMNS = [
    "scenario", "training_event_budget", "training_observations",
    "evaluation_event_budget", "training_raw_events_received",
    "evaluation_raw_events_received", "replication", "worker_seed",
    "system_a_seed", "prediction_seed", "prediction_index", "episode_id",
    "operational_state", "current_state", "job_id", "current_worker_id",
    "actual_duration", "actual_start_timestamp", "actual_end_timestamp",
    "duration_semantics", "forecast_origin", "elapsed_state_time",
     "forecast_matched", "distribution_available", "distribution_name",
    "sampling_source", "sampling_primary_comparable", "survival_primary_comparable",
    "survival_primary_exclusion_reason",
    "right_censored", "nll_available", "survival_median_prediction",
    "survival_curve", "survival_probability_2s", "survival_probability_5s",
    "survival_probability_10s", "transition_probability_2s",
    "transition_probability_5s", "transition_probability_10s",
    "lower_90_interval", "upper_90_interval", "interval_width_90",
    "interval_contains_actual", "crps", "nll", "nll_unavailable_reason",
    "prediction_available", "prediction_unavailable_reason", "model_source",
    "used_global_fallback",
]

REPLICATION_COLUMNS = [
    "scenario", "replication", "worker_seed", "system_a_seed",
    "prediction_seed", "training_event_budget", "training_observations",
    "evaluation_event_budget", "training_raw_events_received",
    "evaluation_raw_events_received", "operational_state",
    "training_completed_observations", "evaluation_completed_observations",
    "forecast_matched_episodes", "forecast_origin", "elapsed_state_time",
    "sampling_prediction_available_episodes", "sampling_prediction_total_episodes",
    "sampling_prediction_coverage", "sampling_distribution_n",
    "sampling_distribution_coverage", "sampling_mean_fallback_n",
    "sampling_mean_fallback_coverage", "sampling_unavailable_n",
    "sampling_unavailable_coverage", "sampling_comparable_n",
     "sampling_comparable_coverage", "sampling_fallback_n",
    "sampling_unverified_n", "sampling_category_count_check",
    "sampling_category_count_matches_eligible", "survival_primary_comparable_n",
    "primary_episode_id_match", "primary_episode_ids", "sampling_fallback_mae",
    "sampling_fallback_rmse", "sampling_fallback_mean_signed_error",
    "sampling_fallback_median_absolute_error", "forecast_match_coverage",
    "sampling_n", "sampling_mae", "sampling_rmse",
    "sampling_mean_signed_error", "sampling_median_absolute_error",
    "survival_completed_n", "survival_censored_n", "survival_forecast_n",
    "survival_nll_n", "survival_nll_unavailable_n", "survival_crps_n",
    "survival_interval_n", "survival_crps", "survival_nll",
    "survival_interval_coverage", "survival_interval_width",
]


def _finite(values):
    array = np.asarray(values, dtype=float)
    return array[np.isfinite(array)]


def _safe_float(value):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return np.nan
    return result if math.isfinite(result) else np.nan


def sampling_metrics(actual_durations, predicted_durations):

    actual = np.asarray(actual_durations, dtype=float)
    predicted = np.asarray(predicted_durations, dtype=float)
    if actual.shape != predicted.shape:
        raise ValueError("Actual and predicted duration arrays must have equal shape.")

    valid = (
        np.isfinite(actual) & np.isfinite(predicted)
        & (actual >= 0.0) & (predicted >= 0.0)
    )
    actual, predicted = actual[valid], predicted[valid]

    if not len(actual):
        result = {
            "sampling_n": 0, "sampling_mae": np.nan,
            "sampling_rmse": np.nan,
            "sampling_mean_signed_error": np.nan,
            "sampling_median_absolute_error": np.nan,
        }
        for tolerance in config.TIMING_ERROR_TOLERANCES:
            result[f"sampling_within_{tolerance:g}s"] = np.nan
        return result

    errors = actual - predicted
    absolute = np.abs(errors)
    result = {
        "sampling_n": int(len(actual)),
        "sampling_mae": float(np.mean(absolute)),
        "sampling_rmse": float(np.sqrt(np.mean(errors ** 2))),
        "sampling_mean_signed_error": float(np.mean(errors)),
        "sampling_median_absolute_error": float(np.median(absolute)),
    }
    for tolerance in config.TIMING_ERROR_TOLERANCES:
        result[f"sampling_within_{tolerance:g}s"] = float(
            np.mean(absolute <= tolerance)
        )
    return result


def _continuous_crps(distribution, observed_duration):






    frozen = survival._require_distribution(distribution)
    observed = float(observed_duration)
    if not math.isfinite(observed) or observed < 0.0:
        raise ValueError("Observed duration must be finite and non-negative.")

    def integrand(x):
        cdf_value = float(frozen.cdf(x))
        if not math.isfinite(cdf_value):
            raise ArithmeticError("Non-finite CDF value during CRPS integration.")
        target = 0.0 if x < observed else 1.0
        return (cdf_value - target) ** 2

    value, _ = quad(
        integrand, -math.inf, math.inf,
        epsabs=1e-7, epsrel=1e-6, limit=250,
    )
    if not math.isfinite(value):
        raise ArithmeticError("CRPS integration did not produce a finite result.")
    return max(0.0, float(value))



def sampling_coverage_metrics(total_episodes, distribution_sampling_n,
                              mean_fallback_n, prediction_unavailable_n):

    total = int(total_episodes)
    dist_n = int(distribution_sampling_n)
    fallback_n = int(mean_fallback_n)
    unavailable_n = int(prediction_unavailable_n)
    denominator = total if total > 0 else np.nan
    return {
        "sampling_prediction_total_episodes": total,
        "sampling_prediction_available_episodes": dist_n + fallback_n,
        "sampling_prediction_coverage": (
            (dist_n + fallback_n) / denominator if total else np.nan
        ),
        "sampling_distribution_n": dist_n,
        "sampling_distribution_coverage": dist_n / denominator if total else np.nan,
        "sampling_mean_fallback_n": fallback_n,
        "sampling_mean_fallback_coverage": fallback_n / denominator if total else np.nan,
        "sampling_unavailable_n": unavailable_n,
        "sampling_unavailable_coverage": unavailable_n / denominator if total else np.nan,
        "sampling_comparable_n": dist_n,
        "sampling_comparable_coverage": dist_n / denominator if total else np.nan,
    }



def survival_metrics(distributions, actual_durations, censored=None, elapsed_ages=None):





    actual = np.asarray(actual_durations, dtype=float)
    distributions = list(distributions)
    if len(distributions) != len(actual):
        raise ValueError("Each actual duration must have one fitted distribution.")

    censored = (
        np.zeros(len(actual), dtype=bool)
        if censored is None else np.asarray(censored, dtype=bool)
    )
    ages = (
        np.zeros(len(actual), dtype=float)
        if elapsed_ages is None else np.asarray(elapsed_ages, dtype=float)
    )
    if len(censored) != len(actual) or len(ages) != len(actual):
        raise ValueError("Censoring and elapsed-age arrays must match actual durations.")

    crps_values, nll_values, hits, widths = [], [], [], []
    horizon_values = {h: [] for h in config.DURATION_FORECAST_HORIZONS}
    completed_n = censored_n = nll_unavailable_n = 0
    interval_n = valid_forecast_n = 0

    for dist, observed, is_censored, age in zip(distributions, actual, censored, ages):
        if (
            not np.isfinite(observed) or observed < 0.0
            or not np.isfinite(age) or age < 0.0
        ):
            continue
        if not math.isclose(float(age), 0.0, abs_tol=1e-12):
            raise ValueError(
                "P2 evaluation currently supports episode-start forecasts only "
                "(elapsed age must be zero)."
            )

        try:
            frozen = survival._require_distribution(dist)
        except (ValueError, TypeError, ArithmeticError, OverflowError):
            continue

        valid_forecast_n += 1
        if is_censored:
            censored_n += 1
        else:
            completed_n += 1


        try:
            nll = survival.negative_log_likelihood(
                frozen, float(observed), censored=bool(is_censored),
                epsilon=config.PROBABILITY_EPSILON,
            )
            if np.isfinite(nll):
                nll_values.append(float(nll))
        except (ValueError, TypeError, ArithmeticError, OverflowError):
            nll_unavailable_n += 1

        if not is_censored:
            try:
                lower, upper = survival.prediction_interval(
                    frozen, coverage=config.PREDICTION_INTERVAL_COVERAGE,
                    elapsed_age=0.0,
                )
                hits.append(float(lower <= float(observed) <= upper))
                widths.append(float(upper - lower))
                interval_n += 1
            except (ValueError, TypeError, ArithmeticError, OverflowError):
                pass

            try:
                score = _continuous_crps(frozen, float(observed))
                if np.isfinite(score):
                    crps_values.append(float(score))
            except (ValueError, TypeError, ArithmeticError, OverflowError):
                pass

        for horizon in config.DURATION_FORECAST_HORIZONS:
            try:
                probability = survival.conditional_transition_probability(
                    frozen, elapsed_age=0.0, additional_time=horizon
                )
                if np.isfinite(probability):
                    horizon_values[horizon].append(float(probability))
            except (ValueError, TypeError, ArithmeticError, OverflowError):
                continue

    result = {
        "survival_completed_n": completed_n,
        "survival_censored_n": censored_n,
        "survival_forecast_n": valid_forecast_n,
        "survival_nll_n": len(nll_values),
        "survival_nll_unavailable_n": nll_unavailable_n,
        "survival_crps_n": len(crps_values),
        "survival_interval_n": interval_n,
        "survival_crps": float(np.mean(crps_values)) if crps_values else np.nan,
        "survival_nll": float(np.mean(nll_values)) if nll_values else np.nan,
        "survival_interval_coverage": float(np.mean(hits)) if hits else np.nan,
        "survival_interval_width": float(np.mean(widths)) if widths else np.nan,
    }
    for horizon, values in horizon_values.items():
        result[f"survival_transition_probability_{horizon:g}s_mean"] = (
            float(np.mean(values)) if values else np.nan
        )
    return result


def replication_metric_row(
    replication, training_observations, operational_state,
    sampling_actual, sampling_predicted, survival_distributions,
    survival_actual, survival_censored=None, survival_elapsed_ages=None,
):
    row = {
        "replication": int(replication),
        "training_observations": int(training_observations),
        "operational_state": str(operational_state),
    }
    row.update(sampling_metrics(sampling_actual, sampling_predicted))
    row.update(survival_metrics(
        survival_distributions, survival_actual,
        censored=survival_censored, elapsed_ages=survival_elapsed_ages,
    ))
    return row


def confidence_interval(values, confidence_level=None):

    confidence_level = (
        config.CONFIDENCE_LEVEL if confidence_level is None else confidence_level
    )
    vals = _finite(values)
    n = len(vals)
    if n == 0:
        return {"n": 0, "mean": np.nan, "std": np.nan,
                "ci_lower": np.nan, "ci_upper": np.nan}
    mean = float(np.mean(vals))
    if n == 1:
        return {"n": 1, "mean": mean, "std": np.nan,
                "ci_lower": np.nan, "ci_upper": np.nan}
    std = float(np.std(vals, ddof=1))
    margin = (
        float(stats.t.ppf((1 + confidence_level) / 2, n - 1))
        * std / math.sqrt(n)
    )
    return {
        "n": n, "mean": mean, "std": std,
        "ci_lower": mean - margin, "ci_upper": mean + margin,
    }


def aggregate_replications(replication_df: pd.DataFrame) -> pd.DataFrame:

    if replication_df.empty:
        return pd.DataFrame(columns=[
            "scenario", "training_event_budget", "training_observations",
            "operational_state", "metric", "n", "mean", "std", "ci_lower", "ci_upper",
        ])

    identifiers = [
        c for c in ("scenario", "training_event_budget", "training_observations", "operational_state")
        if c in replication_df.columns
    ]
    metric_cols = [
        c for c in replication_df.select_dtypes(include=[np.number]).columns
        if c not in NON_METRIC_COLUMNS
        and c not in identifiers
    ]

    rows = []
    grouped = (
        replication_df.groupby(identifiers, dropna=False)
        if identifiers else [((), replication_df)]
    )
    for keys, group in grouped:
        if not isinstance(keys, tuple):
            keys = (keys,)
        base = dict(zip(identifiers, keys))
        for metric in metric_cols:
            rows.append({
                **base, "metric": metric,
                **confidence_interval(group[metric].to_numpy()),
            })
    return pd.DataFrame(rows, columns=[
        *identifiers, "metric", "n", "mean", "std", "ci_lower", "ci_upper"
    ])


def paired_replication_comparisons(replication_df: pd.DataFrame,
                                   metric_columns: Optional[Iterable[str]] = None):

    return pd.DataFrame(columns=[
        "metric", "difference_definition", "n", "mean", "std",
        "ci_lower", "ci_upper",
    ])


def _with_columns(frame, required):

    if frame is None:
        frame = pd.DataFrame()
    if frame.empty:
        return pd.DataFrame(columns=list(dict.fromkeys(
            list(frame.columns) + list(required)
        )))
    return frame


def save_csv_outputs(raw_predictions, survival_forecasts, replication_metrics):

    config.ensure_output_directories()

    raw_predictions = _with_columns(raw_predictions, RAW_PREDICTION_COLUMNS)
    survival_forecasts = _with_columns(survival_forecasts, SURVIVAL_FORECAST_COLUMNS)
    replication_metrics = _with_columns(replication_metrics, REPLICATION_COLUMNS)

    raw_predictions.to_csv(
        config.RAW_DIR / config.RAW_PREDICTIONS_FILENAME, index=False
    )
    survival_forecasts.to_csv(
        config.RAW_DIR / config.SURVIVAL_FORECASTS_FILENAME, index=False
    )
    replication_metrics.to_csv(
        config.AGGREGATED_DIR / config.REPLICATION_METRICS_FILENAME, index=False
    )

    aggregated = aggregate_replications(replication_metrics)
    aggregated.to_csv(
        config.AGGREGATED_DIR / config.AGGREGATED_RESULTS_FILENAME, index=False
    )
    return aggregated, pd.DataFrame()


def _save_figure(filename):
    path = config.PLOTS_DIR / filename
    plt.tight_layout()
    plt.savefig(path, dpi=160, bbox_inches="tight")
    plt.close()
    return path


def _plot_mean_ci(ax, frame, metric, label, marker="o"):

    if frame.empty or metric not in frame.columns:
        return False

    state_col = "operational_state" if "operational_state" in frame.columns else None
    state_groups = (
        list(frame.groupby(state_col, dropna=False))
        if state_col else [("all states", frame)]
    )
    markers = ["o", "s", "^", "D", "v"]
    plotted = False

    for state_index, (state_name, state_frame) in enumerate(state_groups):
        summaries = []
        for level, group in state_frame.groupby("training_observations"):
            summary = confidence_interval(group[metric].to_numpy())
            if np.isfinite(summary["mean"]):
                summaries.append((level, summary))
        summaries.sort(key=lambda item: item[0])
        if not summaries:
            continue

        x = np.asarray([item[0] for item in summaries], dtype=float)
        means = np.asarray([item[1]["mean"] for item in summaries], dtype=float)
        lower = np.asarray([item[1]["ci_lower"] for item in summaries], dtype=float)
        upper = np.asarray([item[1]["ci_upper"] for item in summaries], dtype=float)

        ax.plot(
            x, means, marker=markers[state_index % len(markers)],
            label=f"{label} — {state_name}",
        )
        yerr = np.vstack([means - lower, upper - means])
        valid = np.isfinite(yerr).all(axis=0)
        if valid.any():
            ax.errorbar(x[valid], means[valid], yerr=yerr[:, valid],
                        fmt="none", capsize=3)
        plotted = True
    return plotted


def _decode_curve(value):
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else None
        except (json.JSONDecodeError, TypeError):
            return None
    return None


def generate_plots(raw_predictions, survival_forecasts, replication_metrics):

    config.ensure_output_directories()
    generated = []


    required = {"training_observations", "sampling_mae", "sampling_rmse"}
    if not replication_metrics.empty and required.issubset(replication_metrics.columns):
        fig, axes = plt.subplots(1, 2, figsize=(10, 4))
        any_plotted = False
        for ax, metric, title in zip(
            axes, ("sampling_mae", "sampling_rmse"), ("MAE", "RMSE")
        ):
            plotted = _plot_mean_ci(ax, replication_metrics, metric, title)
            any_plotted = any_plotted or plotted
            ax.set_xlabel("Training raw-event budget")
            ax.set_ylabel("Error (seconds)")
            ax.set_title(title)
            ax.grid(True, alpha=0.3)
            if plotted:
                ax.legend()
        if any_plotted:
            fig.suptitle("Distribution-based sampling duration prediction error (95% CI)")
            path = config.PLOTS_DIR / config.PLOTS["sampling_mae_rmse"]
            fig.tight_layout()
            fig.savefig(path, dpi=160, bbox_inches="tight")
            generated.append(path)
        plt.close(fig)


    if (
        not raw_predictions.empty
        and {"actual_duration", "training_observations"}.issubset(raw_predictions.columns)
    ):
        prediction_col = next(
            (c for c in ("sampled_predicted_duration", "sampled_duration")
             if c in raw_predictions.columns),
            None,
        )
        if prediction_col:
            data = raw_predictions.copy()
            if "sampling_primary_comparable" in data.columns:
                data = data[
                    data["sampling_primary_comparable"].astype(str).str.lower().isin(
                        {"true", "1"}
                    )
                ]
            data["absolute_error"] = (
                pd.to_numeric(data["actual_duration"], errors="coerce")
                - pd.to_numeric(data[prediction_col], errors="coerce")
            ).abs()
            data = data[np.isfinite(data["absolute_error"])]
            if not data.empty:
                states = (
                    sorted(data["operational_state"].dropna().unique())
                    if "operational_state" in data.columns else ["all states"]
                )
                levels = sorted(data["training_observations"].dropna().unique())
                if states and levels:
                    fig, axes = plt.subplots(
                        len(states), 1,
                        figsize=(8, max(3.2, 2.8 * len(states))),
                        squeeze=False,
                    )
                    for ax, state_name in zip(axes[:, 0], states):
                        state_data = (
                            data if state_name == "all states"
                            else data[data["operational_state"] == state_name]
                        )
                        groups = [
                            state_data.loc[
                                state_data.training_observations == level,
                                "absolute_error",
                            ].dropna().values
                            for level in levels
                        ]
                        nonempty = [
                            (level, values)
                            for level, values in zip(levels, groups)
                            if len(values)
                        ]
                        if nonempty:
                            ax.boxplot(
                                [values for _, values in nonempty],
                                labels=[str(level) for level, _ in nonempty],
                                showfliers=True,
                            )
                        ax.set_title(str(state_name))
                        ax.set_xlabel("Training raw-event budget")
                        ax.set_ylabel("Absolute error (seconds)")
                        ax.grid(True, alpha=0.25)
                    fig.suptitle(
                        "Distribution-based sampling absolute timing error by state and training budget"
                    )
                    path = config.PLOTS_DIR / config.PLOTS["sampling_error_distribution"]
                    fig.tight_layout()
                    fig.savefig(path, dpi=160, bbox_inches="tight")
                    plt.close(fig)
                    generated.append(path)


    if (
        not replication_metrics.empty
        and {"training_observations", "survival_crps"}.issubset(replication_metrics.columns)
    ):
        fig, ax = plt.subplots()
        if _plot_mean_ci(ax, replication_metrics, "survival_crps", "CRPS"):
            ax.set_xlabel("Training raw-event budget")
            ax.set_ylabel("CRPS (seconds)")
            ax.set_title("Survival forecast CRPS (95% CI)")
            ax.grid(True, alpha=0.3)
            ax.legend()
            generated.append(_save_figure(config.PLOTS["survival_crps"]))
        else:
            plt.close(fig)


    if (
        not replication_metrics.empty
        and {"training_observations", "survival_nll"}.issubset(replication_metrics.columns)
    ):
        fig, ax = plt.subplots()
        if _plot_mean_ci(ax, replication_metrics, "survival_nll", "NLL"):
            ax.set_xlabel("Training raw-event budget")
            ax.set_ylabel("Negative log-likelihood")
            ax.set_title("Survival forecast NLL (95% CI)")
            ax.grid(True, alpha=0.3)
            ax.legend()
            generated.append(_save_figure(config.PLOTS["survival_nll"]))
        else:
            plt.close(fig)


    needed = {
        "training_observations",
        "survival_interval_coverage",
        "survival_interval_width",
    }
    if not replication_metrics.empty and needed.issubset(replication_metrics.columns):
        fig, axes = plt.subplots(2, 1, figsize=(7, 7), sharex=True)
        coverage_plotted = _plot_mean_ci(
            axes[0], replication_metrics, "survival_interval_coverage", "Coverage"
        )
        width_plotted = _plot_mean_ci(
            axes[1], replication_metrics, "survival_interval_width", "Width"
        )
        if coverage_plotted or width_plotted:
            axes[0].axhline(
                config.PREDICTION_INTERVAL_COVERAGE,
                linestyle="--", label="Nominal coverage",
            )
            axes[0].set_ylabel("Empirical coverage")
            axes[0].set_ylim(0, 1)
            if coverage_plotted:
                axes[0].legend()
            axes[1].set_xlabel("Training raw-event budget")
            axes[1].set_ylabel("Interval width (seconds)")
            if width_plotted:
                axes[1].legend()
            fig.suptitle("Survival prediction interval performance (95% CI)")
            path = config.PLOTS_DIR / config.PLOTS["survival_interval_coverage_width"]
            fig.tight_layout()
            fig.savefig(path, dpi=160, bbox_inches="tight")
            plt.close(fig)
            generated.append(path)
        else:
            plt.close(fig)


    if not survival_forecasts.empty:
        curve_col = next(
            (c for c in ("survival_curve", "curve_points")
             if c in survival_forecasts.columns),
            None,
        )
        if curve_col:
            candidates = survival_forecasts[survival_forecasts[curve_col].notna()]
            if "survival_primary_comparable" in candidates.columns:
                candidates = candidates[
                    candidates["survival_primary_comparable"].astype(str).str.lower().isin(
                        {"true", "1"}
                    )
                ]
            for _, row in candidates.iterrows():
                curve = _decode_curve(row[curve_col])
                if not curve or not all(
                    "future_time" in point and "survival_probability" in point
                    for point in curve
                ):
                    continue
                x = [point["future_time"] for point in curve]
                y = [point["survival_probability"] for point in curve]
                plt.figure(figsize=(7, 4))
                plt.plot(x, y, label="Conditional survival function")
                observed = _safe_float(row.get("actual_duration"))
                if np.isfinite(observed):
                    plt.axvline(
                        observed, linestyle="--",
                        label="Observed duration (from episode start)",
                    )
                plt.xlabel("Additional time from forecast origin (seconds)")
                plt.ylabel("Probability of remaining in state")
                plt.title("Representative survival forecast")
                plt.ylim(0, 1)
                plt.grid(True, alpha=0.3)
                plt.legend()
                generated.append(_save_figure(config.PLOTS["survival_curve"]))
                break

    return generated

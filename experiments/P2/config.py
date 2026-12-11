






from pathlib import Path
import math






EXPERIMENT_NAME = "P2_Sampling_vs_Survival_Duration_Prediction"
EXPERIMENT_ID = "P2"

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT_ROOT = Path(__file__).resolve().parent

RAW_DIR = EXPERIMENT_ROOT / "raw"
AGGREGATED_DIR = EXPERIMENT_ROOT / "aggregated"
PLOTS_DIR = EXPERIMENT_ROOT / "plots"
RESULTS_DIR = EXPERIMENT_ROOT / "results"
OUTPUT_FILE = RESULTS_DIR / "output.txt"


def ensure_output_directories():

    for directory in (RAW_DIR, AGGREGATED_DIR, PLOTS_DIR, RESULTS_DIR):
        directory.mkdir(parents=True, exist_ok=True)






PILOT_REPLICATIONS = 1
MAIN_REPLICATIONS = 20
MAX_REPLICATIONS = 30


RUN_MODE = "main"

if RUN_MODE == "pilot":
    NUM_REPLICATIONS = PILOT_REPLICATIONS
elif RUN_MODE == "main":
    NUM_REPLICATIONS = MAIN_REPLICATIONS
else:
    raise ValueError("RUN_MODE must be either 'pilot' or 'main'.")






BASE_RANDOM_SEED = 20261206

SEED_STREAM_OFFSETS = {
    "worker_generation": 1_000,
    "machine_behaviour": 2_000,
    "workstation": 3_000,
    "job_arrivals": 4_000,
    "duration_prediction": 5_000,
    "survival_scoring": 6_000,
}


def get_replication_seed(replication_index, stream_name):






    if stream_name not in SEED_STREAM_OFFSETS:
        raise ValueError(f"Unknown random stream: {stream_name}")

    if isinstance(replication_index, bool) or not isinstance(replication_index, int):
        raise TypeError("replication_index must be an integer.")

    if replication_index < 0:
        raise ValueError("replication_index cannot be negative.")

    return (
        BASE_RANDOM_SEED
        + replication_index * 100_000
        + SEED_STREAM_OFFSETS[stream_name]
    )








MAIN_TRAINING_EVENT_BUDGETS = (20, 50, 100)
PILOT_TRAINING_EVENT_BUDGETS = (20,)
TRAINING_EVENT_BUDGETS = (
    PILOT_TRAINING_EVENT_BUDGETS
    if RUN_MODE == "pilot"
    else MAIN_TRAINING_EVENT_BUDGETS
)




EVALUATION_EVENT_BUDGET = 100


MAX_SIMULATION_TIME = 5_000_000.0








DURATION_TARGET_DEFINITION = (
    "Existing System B behavioural-duration target: active IDLE, SETUP and "
    "PROCESSING durations exclude fault/repair interruptions; FAULTED is "
    "failure-detection-to-repair-start response time; REPAIR is repair-start "
    "to-repair-completion time."
)



FORECAST_ORIGIN = "episode_start"
FORECAST_ELAPSED_AGE = 0.0




EVALUATE_COMPLETED_EPISODES_ONLY = True


SURVIVAL_CURVE_GRID_SIZE = 101










SYSTEM_A_CONFIG = {
    "number_of_workers": 5,
    "workstation_id": "WS_01",

    "processing_time_mean": 10.0,
    "processing_time_std": 1.0,
    "processing_drift_per_job": 0.0,

    "failure_probability": 0.25,
    "response_time_mean": 2.0,
    "response_time_std": 0.4,
    "repair_time_mean": 3.0,
    "repair_time_std": 0.5,

    "min_interarrival_time": 12.0,
    "max_interarrival_time": 24.0,
}







DURATION_FORECAST_HORIZONS = (2.0, 5.0, 10.0)

PREDICTION_INTERVAL_COVERAGE = 0.90


PROBABILITY_EPSILON = 1e-12






TIMING_ERROR_TOLERANCES = (1.0, 2.0, 5.0)






CONFIDENCE_LEVEL = 0.95
CALCULATE_PAIRED_COMPARISONS = False











ENABLE_DRIFT_DETECTION = False
ENABLE_ADAPTATION = False
ENABLE_SLIDING_WINDOW = False


FREEZE_LEARNING_DURING_EVALUATION = True






RAW_PREDICTIONS_FILENAME = "p2_raw_predictions.csv"
SURVIVAL_FORECASTS_FILENAME = "p2_survival_forecasts.csv"

REPLICATION_METRICS_FILENAME = "p2_replication_metrics.csv"
AGGREGATED_RESULTS_FILENAME = "p2_aggregated_results.csv"

PLOTS = {
    "sampling_mae_rmse": "sampling_mae_rmse.png",
    "sampling_error_distribution": "sampling_error_distribution.png",
    "survival_crps": "survival_crps.png",
    "survival_nll": "survival_nll.png",
    "survival_interval_coverage_width": "survival_interval_coverage_width.png",
    "survival_curve": "survival_curve.png",
}



def clean_pilot_outputs():





    files_to_remove = [
        RAW_DIR / RAW_PREDICTIONS_FILENAME,
        RAW_DIR / SURVIVAL_FORECASTS_FILENAME,
        AGGREGATED_DIR / REPLICATION_METRICS_FILENAME,
        AGGREGATED_DIR / AGGREGATED_RESULTS_FILENAME,
        RESULTS_DIR / "p2_distribution_fit_diagnostics.csv",
        OUTPUT_FILE,
    ]
    files_to_remove.extend(PLOTS_DIR / filename for filename in PLOTS.values())

    for path in files_to_remove:
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            raise RuntimeError(
                f"Could not clean previous pilot output '{path}': {exc}"
            ) from exc






def validate_config():


    if NUM_REPLICATIONS < 1:
        raise ValueError("NUM_REPLICATIONS must be at least 1.")

    if NUM_REPLICATIONS > MAX_REPLICATIONS:
        raise ValueError(f"NUM_REPLICATIONS cannot exceed {MAX_REPLICATIONS}.")

    if RUN_MODE == "main" and NUM_REPLICATIONS < 2:
        raise ValueError("The main experiment requires at least 2 replications.")

    if not TRAINING_EVENT_BUDGETS:
        raise ValueError("TRAINING_EVENT_BUDGETS cannot be empty.")

    if any(
        isinstance(value, bool) or not isinstance(value, int) or value < 1
        for value in TRAINING_EVENT_BUDGETS
    ):
        raise ValueError("Every training event budget must be a positive integer.")

    if len(set(TRAINING_EVENT_BUDGETS)) != len(TRAINING_EVENT_BUDGETS):
        raise ValueError("Training event budgets must be unique.")

    if (
        isinstance(EVALUATION_EVENT_BUDGET, bool)
        or not isinstance(EVALUATION_EVENT_BUDGET, int)
        or EVALUATION_EVENT_BUDGET < 1
    ):
        raise ValueError("EVALUATION_EVENT_BUDGET must be a positive integer.")

    if FORECAST_ORIGIN != "episode_start" or FORECAST_ELAPSED_AGE != 0.0:
        raise ValueError(
            "This P2 implementation is defined for episode-start forecasts "
            "with elapsed age zero. Change the evaluation design before "
            "using a mid-episode forecast origin."
        )

    if not EVALUATE_COMPLETED_EPISODES_ONLY:
        raise ValueError(
            "The current FeatureExtractor exposes completed durations only; "
            "censoring-aware evaluation is not enabled in this runner."
        )

    if SURVIVAL_CURVE_GRID_SIZE < 2:
        raise ValueError("SURVIVAL_CURVE_GRID_SIZE must be at least 2.")

    if not DURATION_FORECAST_HORIZONS or any(
        not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
        for value in DURATION_FORECAST_HORIZONS
    ):
        raise ValueError("Duration forecast horizons must be positive finite values.")

    if not 0.0 < PREDICTION_INTERVAL_COVERAGE < 1.0:
        raise ValueError("PREDICTION_INTERVAL_COVERAGE must be between 0 and 1.")

    if not 0.0 < CONFIDENCE_LEVEL < 1.0:
        raise ValueError("CONFIDENCE_LEVEL must be between 0 and 1.")

    if PROBABILITY_EPSILON <= 0.0 or PROBABILITY_EPSILON >= 0.5:
        raise ValueError("PROBABILITY_EPSILON must be between 0 and 0.5.")

    if set(SYSTEM_A_CONFIG) != {
        "number_of_workers",
        "workstation_id",
        "processing_time_mean",
        "processing_time_std",
        "processing_drift_per_job",
        "failure_probability",
        "response_time_mean",
        "response_time_std",
        "repair_time_mean",
        "repair_time_std",
        "min_interarrival_time",
        "max_interarrival_time",
    }:
        raise ValueError("SYSTEM_A_CONFIG does not contain the expected parameters.")

    if not 0.0 <= SYSTEM_A_CONFIG["failure_probability"] <= 1.0:
        raise ValueError("System A failure_probability must be between 0 and 1.")

    if SYSTEM_A_CONFIG["min_interarrival_time"] > SYSTEM_A_CONFIG["max_interarrival_time"]:
        raise ValueError("Minimum interarrival time cannot exceed maximum interarrival time.")

    if not ENABLE_DRIFT_DETECTION and not ENABLE_ADAPTATION:
        pass

    return True


if __name__ == "__main__":
    validate_config()
    ensure_output_directories()
    print(f"{EXPERIMENT_NAME} configuration is valid.")
    print(f"Run mode: {RUN_MODE}")
    print(f"Replications: {NUM_REPLICATIONS}")
    print(f"Training raw-event budgets: {TRAINING_EVENT_BUDGETS}")
    print(f"Evaluation raw-event budget: {EVALUATION_EVENT_BUDGET}")
    print(f"Processing drift per job: {SYSTEM_A_CONFIG['processing_drift_per_job']}")

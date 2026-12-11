





from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import math
import random
import traceback

import numpy as np
import pandas as pd
import simpy

try:
    from . import config, evaluation, survival
except ImportError:
    import config
    import evaluation
    import survival

from common_model.models.machine_state import MachineState
from system_a.models.workstation import Workstation
from system_a.simulation.behaviour_engine import BehaviourEngine
from system_a.simulation.job_generator import JobGenerator
from system_a.simulation.worker_generator import WorkerGenerationParameters, WorkerGenerator
from system_b.digital_twin import DigitalTwin
from system_b.estimation.feature_extractor import FeatureExtractor
from system_b.prediction.semi_markov import SemiMarkov


STATE_DATASET_NAMES = {
    "IDLE": "idle_times",
    "SETUP": "setup_times",
    "PROCESSING": "processing_times",
    "FAULTED": "fault_response_times",
    "REPAIR": "repair_times",
}
SCENARIO_NAME = "standard_baseline"


def _log(message=""):
    print(message, flush=True)


def _finite_nonnegative(value):
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) and value >= 0.0 else None


def _distribution_for_state(model, state_name):
    attr = {
        "IDLE": "idle_distribution",
        "SETUP": "setup_distribution",
        "PROCESSING": "processing_distribution",
        "FAULTED": "fault_response_distribution",
        "REPAIR": "repair_distribution",
    }[state_name]
    return getattr(model, attr, None)


def _mean_for_state(model, state_name):
    attr = {
        "IDLE": "mean_idle_time",
        "SETUP": "mean_setup_time",
        "PROCESSING": "processing_mean",
        "FAULTED": "mean_fault_response_time",
        "REPAIR": "mean_repair_time",
    }[state_name]
    return getattr(model, attr, None)


def _episode_metadata(extractor, state_name, event):

    job_id = getattr(event, "job_id", None)
    if state_name == "PROCESSING":
        return extractor.processing_episode_metadata.get(job_id)
    if state_name == "SETUP":
        return extractor.setup_episode_metadata.get(job_id)
    if state_name == "IDLE":
        return extractor.idle_episode_metadata
    if state_name == "FAULTED":
        return extractor.fault_episode_metadata
    if state_name == "REPAIR":
        return extractor.repair_episode_metadata
    return None


def _episode_start_state(event):
    event_name = getattr(getattr(event, "event_type", None), "name", str(getattr(event, "event_type", "")))
    mapping = {
        "JOB_START": "PROCESSING",
        "SETUP_STARTED": "SETUP",
        "JOB_COMPLETED": "IDLE",
        "FAILURE_DETECTED": "FAULTED",
        "REPAIR_STARTED": "REPAIR",
    }
    return mapping.get(event_name)


def _worker_id(event, operational_state):
    worker = getattr(event, "worker_id", None)
    if worker is None:
        metadata = getattr(event, "metadata", None)
        if isinstance(metadata, dict):
            worker = metadata.get("worker_id")
    if worker is None:
        worker = getattr(operational_state, "current_worker_id", None)
    return None if worker is None else str(worker)


def _seed_manifest(replication_index):
    return {
        "worker_seed": config.get_replication_seed(replication_index, "worker_generation"),
        "system_a_seed": config.get_replication_seed(replication_index, "machine_behaviour"),
        "prediction_seed": config.get_replication_seed(replication_index, "duration_prediction"),
    }


class P2EventBridge:







    def __init__(self, env, digital_twin):
        self.env = env
        self.digital_twin = digital_twin
        self.phase = "training"
        self.event_count = 0
        self.event_budget = None
        self.events_deferred_after_budget = 0
        self.pending_events = []
        self.total_events_deferred = 0
        self.budget_event = None
        self.evaluation_extractor = None
        self.behaviour_model = None
        self.forecasts = {}
        self.forecast_errors = []
        self.semi_markov = SemiMarkov()

    def begin_phase(self, phase, budget, extractor=None, behaviour_model=None):
        self.phase = phase
        self.event_count = 0
        self.event_budget = int(budget)
        self.events_deferred_after_budget = 0
        self.budget_event = self.env.event()
        self.evaluation_extractor = extractor
        self.behaviour_model = behaviour_model
        return self.budget_event

    def _capture_forecast(self, event):
        state_name = _episode_start_state(event)
        if state_name is None:
            return
        metadata = _episode_metadata(self.evaluation_extractor, state_name, event)
        if not metadata or not metadata.get("episode_id"):
            return

        episode_id = metadata["episode_id"]
        operational_state = self.digital_twin.get_operational_state()
        worker_id = _worker_id(event, operational_state)
        machine_state = MachineState[state_name]

        selection = self.digital_twin.prediction_engine.get_duration_model_selection(
            self.behaviour_model, machine_state, worker_id
        )
        selected_model = selection["model"]
        distribution = _distribution_for_state(selected_model, state_name)
        mean_duration = _mean_for_state(selected_model, state_name)
        sampling_result = self.digital_twin.prediction_engine.predict_current_state_duration(
            current_state=machine_state,
            behaviour_model=self.behaviour_model,
            worker_id=worker_id,
        )
        sampled_duration = sampling_result.get("duration")
        markov_status = "not_required_for_duration_forecast"
        next_state = None

        frozen = survival.unwrap_distribution(distribution)
        median_duration = None
        if frozen is not None and callable(getattr(frozen, "ppf", None)):
            try:
                median_duration = _finite_nonnegative(frozen.ppf(0.5))
            except Exception:
                median_duration = None
        if median_duration is None and distribution is None:
            median_duration = _finite_nonnegative(mean_duration)

        try:
            distribution_meta = survival.distribution_metadata(distribution) if distribution is not None else {}
        except (TypeError, ValueError, ArithmeticError, OverflowError):
            distribution_meta = {}

        forecast = {
            "episode_id": episode_id,
            "state": state_name,
            "job_id": metadata.get("job_id"),
            "worker_id": worker_id,
            "start_timestamp": metadata.get("start_timestamp"),
            "next_state_prediction": getattr(next_state, "name", None),
            "markov_status": markov_status,
            "sampling_prediction": _finite_nonnegative(sampled_duration),
            "survival_median_prediction": median_duration,
            "distribution": distribution,
            "model_source": selection.get("model_source"),
            "distribution_available": selection.get("distribution_available"),
            "mean_available": selection.get("mean_available"),
            "sampling_model_source": sampling_result.get("model_source"),
            "sampling_source": sampling_result.get("sampling_source", "unavailable"),
            "sampling_fallback_used": bool(sampling_result.get("fallback_used", False)),
            "sampling_fallback_reason": sampling_result.get("fallback_reason"),
            "sampling_status": sampling_result.get("sampling_status"),
            "distribution_metadata": distribution_meta,
            "mean_duration": _finite_nonnegative(mean_duration),
            "forecast_origin": "episode_start",
            "elapsed_state_time": 0.0,
        }
        self.forecasts[episode_id] = forecast

    def _deliver(self, event):

        result = self.digital_twin.receive(event)

        if self.phase == "evaluation" and self.evaluation_extractor is not None:
            self.evaluation_extractor.observe(event)
            self._capture_forecast(event)

        self.event_count += 1
        if (
            self.budget_event is not None
            and not self.budget_event.triggered
            and self.event_count >= self.event_budget
        ):
            self.budget_event.succeed(self.event_count)
        return result

    def receive(self, event):



        if self.event_budget is not None and self.event_count >= self.event_budget:
            self.pending_events.append(event)
            self.events_deferred_after_budget += 1
            self.total_events_deferred += 1
            return None
        return self._deliver(event)

    def deliver_pending(self):

        if self.event_budget is not None and self.event_count >= self.event_budget:
            return 0
        delivered = 0
        while self.pending_events and self.event_count < self.event_budget:
            event = self.pending_events.pop(0)
            self._deliver(event)
            delivered += 1
        return delivered


def _build_system_a_and_b(replication_index):
    env = simpy.Environment()
    seeds = _seed_manifest(replication_index)
    random.seed(seeds["system_a_seed"])
    np.random.seed(seeds["prediction_seed"])

    worker_parameters = WorkerGenerationParameters(
        number_of_workers=config.SYSTEM_A_CONFIG["number_of_workers"]
    )
    worker_generator = WorkerGenerator(parameters=worker_parameters, seed=seeds["worker_seed"])
    workers = worker_generator.get_workers()
    worker_profiles = worker_generator.get_worker_profiles()

    behaviour_engine = BehaviourEngine(
        processing_time_mean=config.SYSTEM_A_CONFIG["processing_time_mean"],
        processing_time_std=config.SYSTEM_A_CONFIG["processing_time_std"],
        drift_per_job=config.SYSTEM_A_CONFIG["processing_drift_per_job"],
        failure_probability=config.SYSTEM_A_CONFIG["failure_probability"],
        response_time_mean=config.SYSTEM_A_CONFIG["response_time_mean"],
        response_time_std=config.SYSTEM_A_CONFIG["response_time_std"],
        repair_time_mean=config.SYSTEM_A_CONFIG["repair_time_mean"],
        repair_time_std=config.SYSTEM_A_CONFIG["repair_time_std"],
        worker_profiles=worker_profiles,
    )
    digital_twin = DigitalTwin()



    digital_twin.event_receiver.disable_learning()
    bridge = P2EventBridge(env, digital_twin)
    workstation = Workstation(
        env=env,
        workstation_id=config.SYSTEM_A_CONFIG["workstation_id"],
        behaviour_engine=behaviour_engine,
        workers=workers,
        worker_job_limit_sampler=worker_generator.sample_worker_job_limit,
        event_receiver=bridge,
    )
    job_generator = JobGenerator(
        env=env,
        workstation=workstation,
        min_interarrival_time=config.SYSTEM_A_CONFIG["min_interarrival_time"],
        max_interarrival_time=config.SYSTEM_A_CONFIG["max_interarrival_time"],
    )
    env.process(job_generator.generate_jobs())
    return env, digital_twin, bridge, seeds


def _run_event_budget(
    env,
    bridge,
    budget,
    phase,
    extractor=None,
    behaviour_model=None,
):






    completion_event = bridge.begin_phase(
        phase,
        budget,
        extractor=extractor,
        behaviour_model=behaviour_model,
    )
    target = int(budget)
    max_time = float(config.MAX_SIMULATION_TIME)

    with contextlib.redirect_stdout(io.StringIO()):
        while bridge.event_count < target:


            bridge.deliver_pending()
            if bridge.event_count >= target:
                break
            next_time = float(env.peek())
            if not math.isfinite(next_time):
                raise RuntimeError(
                    f"{phase} event budget could not be reached: simulation queue is empty; "
                    f"received={bridge.event_count}/{target}."
                )
            if next_time > max_time:
                raise TimeoutError(
                    f"{phase} did not receive {target} raw events before the simulation-time "
                    f"limit; received={bridge.event_count}, next_event_time={next_time}, "
                    f"simulation_time={env.now}."
                )
            env.step()

    if not completion_event.triggered:
        completion_event.succeed(bridge.event_count)
    return int(bridge.event_count)


def _evaluate_completed_episodes(
    replication, training_budget, evaluation_budget, seeds,
    extractor, bridge, training_event_count
):





    raw_sampling_rows, raw_survival_rows, replication_rows = [], [], []
    completed_by_state = {state: [] for state in STATE_DATASET_NAMES}
    for state_name, records in extractor.duration_episode_records.items():
        for record in records:
            completed_by_state[state_name].append(record)

    for state_name in STATE_DATASET_NAMES:
        primary_sampling_actual, primary_sampling_predicted = [], []
        fallback_actual, fallback_predicted = [], []
        paired_survival_distributions, paired_survival_actual, paired_survival_ages = [], [], []
        primary_episode_ids = []
        survival_primary_episode_ids = []

        total_eligible = 0
        matched_n = 0
        distribution_sampling_n = 0
        mean_fallback_n = 0
        unavailable_n = 0

        records = completed_by_state[state_name]
        for index, record in enumerate(records):
            actual = _finite_nonnegative(record.get("actual_duration"))
            if actual is None:
                continue
            total_eligible += 1

            episode_id = record.get("episode_id")
            forecast = bridge.forecasts.get(episode_id)
            if forecast is not None:
                matched_n += 1

            predicted = _finite_nonnegative(
                forecast.get("sampling_prediction") if forecast else None
            )
            distribution = forecast.get("distribution") if forecast else None
            sampling_source = (
                forecast.get("sampling_source", "unavailable")
                if forecast else "unavailable"
            )
            fallback_reason = (
                forecast.get("sampling_fallback_reason")
                if forecast else None
            )
            sampling_status = (
                forecast.get("sampling_status")
                if forecast else "no_forecast_at_episode_start"
            )




            if predicted is None or sampling_source == "unavailable":
                category = "unavailable"
                unavailable_n += 1
            elif sampling_source == "distribution":
                category = "distribution_sampling"
                distribution_sampling_n += 1
            elif sampling_source in {"mean_fallback", "mean"}:

                category = "mean_fallback"
                mean_fallback_n += 1
                if fallback_reason is None and sampling_source == "mean":
                    fallback_reason = "near_zero_mean"
            else:


                category = "unverified_sampling"
                unavailable_n += 1

            common = {
                "scenario": SCENARIO_NAME,
                "training_event_budget": training_budget,
                "training_observations": training_budget,
                "evaluation_event_budget": evaluation_budget,
                "training_raw_events_received": training_event_count,
                "evaluation_raw_events_received": bridge.event_count,
                "replication": replication,
                **seeds,
                "prediction_index": index,
                "episode_id": episode_id,
                "operational_state": state_name,
                "current_state": state_name,
                "job_id": record.get("job_id"),
                "current_worker_id": record.get("worker_id"),
                "actual_duration": actual,
                "actual_start_timestamp": record.get("start_timestamp"),
                "actual_end_timestamp": record.get("end_timestamp"),
                "duration_semantics": record.get("duration_semantics"),
                "forecast_origin": "episode_start",
                "elapsed_state_time": 0.0,
                "forecast_matched": forecast is not None,
            }

            pred_timestamp = (
                float(record["start_timestamp"]) + predicted
                if predicted is not None and record.get("start_timestamp") is not None
                else np.nan
            )
            raw_sampling_rows.append({
                **common,
                "sampled_duration": predicted if predicted is not None else np.nan,
                "sampled_predicted_duration": predicted if predicted is not None else np.nan,
                "predicted_transition_timestamp": pred_timestamp,
                "absolute_timing_error": abs(actual - predicted) if predicted is not None else np.nan,
                "signed_timing_error": actual - predicted if predicted is not None else np.nan,
                "timing_evaluable": predicted is not None,
                "mean_duration_fallback": (
                    True if category == "mean_fallback"
                    else False if category == "distribution_sampling"
                    else None
                ),
                "sampling_source": sampling_source,
                "sampling_fallback_used": (
                    category == "mean_fallback" if predicted is not None else False
                ),
                "sampling_fallback_reason": fallback_reason,
                "sampling_status": sampling_status,
                "evaluation_category": category,
                "sampling_primary_comparable": False,
                "sampling_primary_exclusion_reason": "awaiting_valid_survival_forecast" if category == "distribution_sampling" else category,
                "markov_status": forecast.get("markov_status") if forecast else "no_forecast_at_episode_start",
                "model_source": forecast.get("model_source") if forecast else None,
                "sampling_model_source": forecast.get("sampling_model_source") if forecast else None,
                "distribution_available": bool(
                    survival.unwrap_distribution(distribution) is not None
                ),
                "mean_available": forecast.get("mean_available", False) if forecast else False,
                "prediction_available": predicted is not None,
                "prediction_unavailable_reason": (
                    None if predicted is not None
                    else "no_forecast_or_no_valid_duration_prediction"
                ),
            })



            survival_row = {
                **common,
                 "distribution_available": False,
                "distribution_name": None,
                "sampling_source": sampling_source,
                "sampling_primary_comparable": category == "distribution_sampling",
                "survival_primary_comparable": False,
                "right_censored": False,
                "nll_available": False,
                "survival_median_prediction": (
                    forecast.get("survival_median_prediction", np.nan)
                    if forecast else np.nan
                ),
                "markov_status": forecast.get("markov_status") if forecast else "no_forecast_at_episode_start",
                "model_source": forecast.get("model_source") if forecast else None,
                "mean_available": forecast.get("mean_available", False) if forecast else False,
                "prediction_available": False,
                "prediction_unavailable_reason": None,
                "survival_primary_comparable": False,
                "survival_primary_exclusion_reason": "awaiting_valid_matched_sampling",
            }

            frozen = survival.unwrap_distribution(distribution)
            if frozen is not None:
                try:
                    curve_max = max(
                        actual * 1.25,
                        max(config.DURATION_FORECAST_HORIZONS),
                        1.0,
                    )
                    forecast_values = survival.build_survival_forecast(
                        distribution=distribution,
                        horizons=config.DURATION_FORECAST_HORIZONS,
                        elapsed_age=0.0,
                        coverage=config.PREDICTION_INTERVAL_COVERAGE,
                        actual_duration=actual,
                        curve_maximum_time=curve_max,
                        curve_points=config.SURVIVAL_CURVE_GRID_SIZE,
                        censored=False,
                    )
                    survival_row.update(forecast_values)
                    survival_row["survival_curve"] = json.dumps(
                        forecast_values.get("survival_curve"), separators=(",", ":")
                    )
                    survival_row["distribution_available"] = True
                    survival_row["prediction_available"] = True
                    survival_row["nll_available"] = bool(
                        forecast_values.get("nll_available", False)
                    )
                    survival_row["distribution_name"] = (
                        forecast.get("distribution_metadata") or {}
                    ).get("distribution_name") if forecast else None
                    survival_row["prediction_unavailable_reason"] = None



                    if category == "distribution_sampling":


                        primary_sampling_actual.append(actual)
                        primary_sampling_predicted.append(predicted)
                        paired_survival_distributions.append(distribution)
                        paired_survival_actual.append(actual)
                        paired_survival_ages.append(0.0)
                        primary_episode_ids.append(str(episode_id))
                        survival_primary_episode_ids.append(str(episode_id))
                        raw_sampling_rows[-1]["sampling_primary_comparable"] = True
                        raw_sampling_rows[-1]["sampling_primary_exclusion_reason"] = None
                        survival_row["survival_primary_comparable"] = True
                        survival_row["survival_primary_exclusion_reason"] = None
                    else:
                        survival_row["survival_primary_exclusion_reason"] = (
                            "sampling_not_distribution_based:" + str(category)
                        )
                except (TypeError, ValueError, ArithmeticError, OverflowError) as exc:
                    survival_row["prediction_unavailable_reason"] = str(exc)
                    survival_row["forecast_error"] = str(exc)
            else:
                survival_row["prediction_unavailable_reason"] = (
                    "No fitted distribution for the selected state/worker model."
                )
                survival_row["forecast_error"] = survival_row["prediction_unavailable_reason"]


            if category == "mean_fallback":
                fallback_actual.append(actual)
                fallback_predicted.append(predicted)

            raw_survival_rows.append(survival_row)

        sampling_primary_ids = {
            str(row.get("episode_id"))
            for row in raw_sampling_rows
            if row.get("operational_state") == state_name
            and row.get("replication") == replication
            and row.get("sampling_primary_comparable") is True
        }
        survival_primary_ids = {
            str(row.get("episode_id"))
            for row in raw_survival_rows
            if row.get("operational_state") == state_name
            and row.get("replication") == replication
            and row.get("survival_primary_comparable") is True
        }
        if sampling_primary_ids != survival_primary_ids:
            raise RuntimeError(
                f"Primary episode pairing mismatch for {state_name}: "
                f"sampling={sorted(sampling_primary_ids)}, "
                f"survival={sorted(survival_primary_ids)}"
            )
        if len(sampling_primary_ids) != len(primary_sampling_actual):
            raise RuntimeError(
                f"Duplicate or missing primary episode IDs for {state_name}: "
                f"flagged={len(sampling_primary_ids)}, scored={len(primary_sampling_actual)}"
            )

        metric = {
            "scenario": SCENARIO_NAME,
            "replication": replication,
            **seeds,
            "training_event_budget": training_budget,
            "training_observations": training_budget,
            "evaluation_event_budget": evaluation_budget,
            "training_raw_events_received": training_event_count,
            "evaluation_raw_events_received": bridge.event_count,
            "operational_state": state_name,
            "training_completed_observations": np.nan,
            "evaluation_completed_observations": total_eligible,
            "forecast_matched_episodes": matched_n,
            "forecast_origin": "episode_start",
            "elapsed_state_time": 0.0,
        }
        metric.update(evaluation.sampling_metrics(
            primary_sampling_actual, primary_sampling_predicted
        ))

        fallback_metrics = evaluation.sampling_metrics(
            fallback_actual, fallback_predicted
        )
        metric.update({
            "sampling_fallback_n": fallback_metrics["sampling_n"],
            "sampling_fallback_mae": fallback_metrics["sampling_mae"],
            "sampling_fallback_rmse": fallback_metrics["sampling_rmse"],
            "sampling_fallback_mean_signed_error": fallback_metrics["sampling_mean_signed_error"],
            "sampling_fallback_median_absolute_error": fallback_metrics["sampling_median_absolute_error"],
        })
        metric.update(evaluation.sampling_coverage_metrics(
            total_eligible,
            distribution_sampling_n,
            mean_fallback_n,
            unavailable_n,
        ))
        metric["sampling_distribution_n"] = distribution_sampling_n
        metric["sampling_mean_fallback_n"] = mean_fallback_n
        metric["sampling_unavailable_n"] = unavailable_n
        metric["sampling_unverified_n"] = sum(
            1 for row in raw_sampling_rows
            if row.get("operational_state") == state_name
            and row.get("replication") == replication
            and row.get("evaluation_category") == "unverified_sampling"
        )
        metric["sampling_comparable_n"] = len(primary_sampling_actual)
        metric["sampling_comparable_coverage"] = (
            len(primary_sampling_actual) / total_eligible if total_eligible else np.nan
        )
        metric["survival_primary_comparable_n"] = len(paired_survival_actual)
        metric["primary_episode_id_match"] = (
            sampling_primary_ids == survival_primary_ids
        )
        metric["primary_episode_ids"] = json.dumps(sorted(sampling_primary_ids))

        if paired_survival_actual:
            metric.update(evaluation.survival_metrics(
                paired_survival_distributions,
                paired_survival_actual,
                censored=[False] * len(paired_survival_actual),
                elapsed_ages=paired_survival_ages,
            ))
        else:
            metric.update({
                "survival_completed_n": 0,
                "survival_censored_n": 0,
                "survival_forecast_n": 0,
                "survival_nll_n": 0,
                "survival_nll_unavailable_n": 0,
                "survival_crps_n": 0,
                "survival_interval_n": 0,
                "survival_crps": np.nan,
                "survival_nll": np.nan,
                "survival_interval_coverage": np.nan,
                "survival_interval_width": np.nan,
            })
            for horizon in config.DURATION_FORECAST_HORIZONS:
                metric[f"survival_transition_probability_{horizon:g}s_mean"] = np.nan



        category_total = (
            distribution_sampling_n + mean_fallback_n + unavailable_n
        )
        metric["sampling_category_count_check"] = category_total
        metric["sampling_category_count_matches_eligible"] = (
            category_total == total_eligible
        )
        replication_rows.append(metric)

    return raw_sampling_rows, raw_survival_rows, replication_rows


def _distribution_fit_diagnostic_rows(replication, training_budget, estimator):

    diagnostics = getattr(estimator, "distribution_fit_diagnostics", {}) or {}
    rows = []
    for fit_key, diagnostic in diagnostics.items():
        row = {
            "scenario": SCENARIO_NAME,
            "replication": replication,
            "training_event_budget": training_budget,
            "fit_key": fit_key,
            "sample_count": diagnostic.get("sample_count"),
            "status": diagnostic.get("status"),
            "candidate_count": diagnostic.get("candidate_count"),
            "selected_distribution": diagnostic.get("selected_distribution"),
            "reason": diagnostic.get("reason"),
        }
        rows.append(row)
    return rows


def _run_one_condition(replication, training_budget):
    env, digital_twin, bridge, seeds = _build_system_a_and_b(replication)
    _log(f"  Replication {replication + 1}/{config.NUM_REPLICATIONS} | training raw-event budget={training_budget} | seeds={seeds}")

    digital_twin.start_training()
    training_event_count = _run_event_budget(env, bridge, training_budget, "training")
    model = digital_twin.get_behaviour_model()
    estimator = digital_twin.behaviour_estimator
    fit_diagnostic_rows = _distribution_fit_diagnostic_rows(
        replication, training_budget, estimator
    )
    training_counts = {
        state: len(getattr(digital_twin.behaviour_estimator.feature_extractor, dataset))
        for state, dataset in STATE_DATASET_NAMES.items()
    }
    _log(
        f"    Training raw events received: {training_event_count}; "
        f"additional System A emissions deferred after cutoff: "
        f"{bridge.events_deferred_after_budget}; "
        f"completed duration observations by state: {training_counts}"
    )
    fit_status_counts = {}
    for diagnostic in fit_diagnostic_rows:
        status = diagnostic.get("status", "unknown")
        fit_status_counts[status] = fit_status_counts.get(status, 0) + 1
    _log(
        f"    Distribution-fit diagnostics: {fit_status_counts}; "
        f"diagnostic records: {len(fit_diagnostic_rows)}"
    )


    digital_twin.stop_rolling_prediction()
    digital_twin.event_receiver.disable_learning()
    digital_twin.event_receiver.disable_validation()
    digital_twin.event_receiver.disable_adaptation()
    digital_twin.event_receiver.disable_rolling_prediction()
    digital_twin.behaviour_estimator.disable_sliding_window()

    evaluation_extractor = FeatureExtractor()
    bridge.forecasts = {}
    evaluation_event_count = _run_event_budget(
        env,
        bridge,
        config.EVALUATION_EVENT_BUDGET,
        "evaluation",
        extractor=evaluation_extractor,
        behaviour_model=model,
    )
    completed_by_state = {
        state: len(evaluation_extractor.duration_episode_records.get(state, []))
        for state in STATE_DATASET_NAMES
    }
    _log(
        f"    Evaluation raw events received: {evaluation_event_count}; "
        f"additional System A emissions deferred after cutoff: "
        f"{bridge.events_deferred_after_budget}; "
        f"episode-start forecasts: {len(bridge.forecasts)}; "
        f"completed episodes by state: {completed_by_state}"
    )

    raw_sampling, raw_survival, replication_metrics = _evaluate_completed_episodes(
        replication, training_budget, config.EVALUATION_EVENT_BUDGET,
        seeds, evaluation_extractor, bridge, training_event_count,
    )



    for metric in replication_metrics:
        state = metric["operational_state"]
        state_records = evaluation_extractor.duration_episode_records.get(state, [])
        matched = sum(
            1 for record in state_records
            if record.get("episode_id") in bridge.forecasts
        )
        predicted = sum(
            1 for record in state_records
            if (
                record.get("episode_id") in bridge.forecasts
                and bridge.forecasts[record.get("episode_id")].get("sampling_prediction") is not None
            )
        )
        total = len(state_records)
        metric["evaluation_completed_episodes"] = total
        metric["forecast_matched_episodes"] = matched
        metric["sampling_any_point_prediction_available_episodes"] = predicted
        metric["sampling_any_point_prediction_coverage"] = (
            predicted / total if total else np.nan
        )
        metric["forecast_match_coverage"] = matched / total if total else np.nan

    return raw_sampling, raw_survival, replication_metrics, fit_diagnostic_rows


def _run_experiment():
    config.validate_config()
    config.ensure_output_directories()
    _log("=" * 78)
    _log(config.EXPERIMENT_NAME)
    _log("=" * 78)
    _log(f"Run started: {dt.datetime.now().isoformat(timespec='seconds')}")
    _log(f"Run mode: {config.RUN_MODE}; replications: {config.NUM_REPLICATIONS}")
    _log(f"Training raw-event budgets: {config.TRAINING_EVENT_BUDGETS}")
    _log(f"Evaluation raw-event budget: {config.EVALUATION_EVENT_BUDGET}")
    _log("Counting rule: every event delivered to System B, not completed durations or per-state quotas")
    _log("Scenario: standard stationary baseline; processing drift = 0")
    _log("Forecast origin: start of each evaluation episode; only completed episodes are scored")
    _log("CUSUM, adaptation, and sliding-window learning: disabled")

    all_sampling, all_survival, all_metrics, all_fit_diagnostics = [], [], [], []
    total = config.NUM_REPLICATIONS * len(config.TRAINING_EVENT_BUDGETS)
    condition = 0
    for training_budget in config.TRAINING_EVENT_BUDGETS:
        _log("-" * 78)
        _log(f"TRAINING RAW-EVENT BUDGET: {training_budget}")
        _log("-" * 78)
        for replication in range(config.NUM_REPLICATIONS):
            condition += 1
            _log(f"Condition {condition}/{total}")
            sampling_rows, survival_rows, metric_rows, fit_diagnostic_rows = _run_one_condition(
                replication, training_budget
            )
            all_sampling.extend(sampling_rows)
            all_survival.extend(survival_rows)
            all_metrics.extend(metric_rows)
            all_fit_diagnostics.extend(fit_diagnostic_rows)




    sampling_columns = [
        "scenario", "training_event_budget", "training_observations",
        "evaluation_event_budget", "training_raw_events_received",
        "evaluation_raw_events_received", "replication", "worker_seed",
        "system_a_seed", "prediction_seed", "prediction_index", "episode_id",
        "operational_state", "current_state", "job_id", "current_worker_id",
        "actual_duration", "actual_start_timestamp", "actual_end_timestamp",
        "duration_semantics", "forecast_origin", "elapsed_state_time",
        "forecast_matched", "sampled_duration", "sampled_predicted_duration",
        "predicted_transition_timestamp", "absolute_timing_error",
        "signed_timing_error", "timing_evaluable", "mean_duration_fallback",
        "sampling_source", "sampling_fallback_used", "sampling_fallback_reason",
        "sampling_status", "evaluation_category", "sampling_primary_comparable",
        "prediction_available", "prediction_unavailable_reason",
        "markov_status", "model_source",
        "sampling_model_source", "distribution_available", "mean_available",
    ]
    survival_columns = [
        "scenario", "training_event_budget", "training_observations",
        "evaluation_event_budget", "training_raw_events_received",
        "evaluation_raw_events_received", "replication", "worker_seed",
        "system_a_seed", "prediction_seed", "prediction_index", "episode_id",
        "operational_state", "current_state", "job_id", "current_worker_id",
        "actual_duration", "actual_start_timestamp", "actual_end_timestamp",
        "duration_semantics", "forecast_origin", "elapsed_state_time",
        "forecast_matched", "distribution_available", "distribution_name",
        "right_censored", "nll_available", "survival_median_prediction",
        "markov_status", "model_source", "mean_available", "survival_curve",
        "forecast_error",
    ]
    sampling_df = pd.DataFrame(all_sampling, columns=None if all_sampling else sampling_columns)
    survival_df = pd.DataFrame(all_survival, columns=None if all_survival else survival_columns)
    replication_df = pd.DataFrame(all_metrics)
    fit_diagnostics_df = pd.DataFrame(
        all_fit_diagnostics,
        columns=[
            "scenario", "replication", "training_event_budget", "fit_key",
            "sample_count", "status", "candidate_count",
            "selected_distribution", "reason",
        ],
    )
    fit_diagnostics_path = config.RESULTS_DIR / "p2_distribution_fit_diagnostics.csv"
    fit_diagnostics_df.to_csv(fit_diagnostics_path, index=False)

    aggregated_df, _ = evaluation.save_csv_outputs(
        raw_predictions=sampling_df,
        survival_forecasts=survival_df,
        replication_metrics=replication_df,
    )
    plots = evaluation.generate_plots(
        raw_predictions=sampling_df,
        survival_forecasts=survival_df,
        replication_metrics=replication_df,
    )
    _log("=" * 78)
    _log("P2 RUN SUMMARY")
    _log(f"Conditions completed: {condition}/{total}")
    _log(f"Raw sampling records: {len(sampling_df)}")
    _log(f"Raw survival forecasts: {len(survival_df)}")
    _log(f"Distribution-fit diagnostic rows: {len(fit_diagnostics_df)}")
    _log(f"Distribution-fit diagnostics saved: {fit_diagnostics_path}")
    _log(f"Replication metric rows: {len(replication_df)}")
    _log(f"Aggregated metric rows: {len(aggregated_df)}")
    _log(f"Plots generated: {len(plots)}")
    for path in plots:
        _log(f"  {path}")
    _log(f"Run completed: {dt.datetime.now().isoformat(timespec='seconds')}")


def main():
    config.ensure_output_directories()


    if config.RUN_MODE == "pilot":
        config.clean_pilot_outputs()
    config.ensure_output_directories()
    output_path = config.OUTPUT_FILE
    failed = False
    with output_path.open("w", encoding="utf-8") as log_file:
        with contextlib.redirect_stdout(log_file), contextlib.redirect_stderr(log_file):
            try:
                _run_experiment()
            except Exception:
                failed = True
                _log("\nP2 RUN FAILED")
                traceback.print_exc(file=log_file)
            finally:
                _log(f"\nFull run output saved to: {output_path}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

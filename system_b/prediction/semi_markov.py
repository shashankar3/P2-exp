import math


class SemiMarkov:





    def __sample_duration_with_metadata(self, distribution, mean_time):

        valid_mean = None
        if mean_time is not None:
            try:
                candidate = float(mean_time)
                if math.isfinite(candidate) and candidate >= 0.0:
                    valid_mean = candidate
            except (TypeError, ValueError, OverflowError):
                valid_mean = None

        if valid_mean is not None and valid_mean <= 1e-6:
            return valid_mean, "near_zero_mean", "mean"

        distribution_object = None
        if isinstance(distribution, dict):
            distribution_object = distribution.get("distribution_object")
        else:
            distribution_object = distribution

        distribution_failure = None
        if distribution_object is not None:
            sampler = getattr(distribution_object, "rvs", None)
            if callable(sampler):
                try:
                    sampled = float(sampler())
                    if math.isfinite(sampled) and sampled >= 0.0:
                        if valid_mean is None or valid_mean <= 0.0 or sampled <= valid_mean * 10.0:
                            return sampled, None, "distribution"
                        distribution_failure = "sample_exceeded_10x_mean_guard"
                    else:
                        distribution_failure = "sample_was_nonfinite_or_negative"
                except Exception as exc:
                    distribution_failure = f"distribution_sampling_error:{type(exc).__name__}"
            else:
                distribution_failure = "distribution_has_no_rvs_method"
        else:
            distribution_failure = "distribution_unavailable"

        if valid_mean is not None:
            return valid_mean, distribution_failure, "mean_fallback"

        return None, distribution_failure or "no_valid_distribution_or_mean", "unavailable"

    def __sample_duration(self, distribution, mean_time):

        duration, _reason, _source = self.__sample_duration_with_metadata(
            distribution, mean_time
        )
        return duration

    def sample_holding_time_with_metadata(self, current_state, behaviour_model):

        state_name = getattr(current_state, "name", None)
        state_attributes = {
            "IDLE": ("idle_distribution", "mean_idle_time"),
            "SETUP": ("setup_distribution", "mean_setup_time"),
            "PROCESSING": ("processing_distribution", "processing_mean"),
            "FAULTED": ("fault_response_distribution", "mean_fault_response_time"),
            "REPAIR": ("repair_distribution", "mean_repair_time"),
        }
        if state_name not in state_attributes:
            return {
                "duration": None,
                "sampling_source": "unavailable",
                "fallback_used": False,
                "fallback_reason": "unsupported_state",
                "distribution_available": False,
                "mean_available": False,
            }

        distribution_attr, mean_attr = state_attributes[state_name]
        distribution = getattr(behaviour_model, distribution_attr, None)
        mean_time = getattr(behaviour_model, mean_attr, None)
        duration, reason, source = self.__sample_duration_with_metadata(
            distribution, mean_time
        )
        distribution_object = (
            distribution.get("distribution_object")
            if isinstance(distribution, dict)
            else distribution
        )
        has_sampler = callable(getattr(distribution_object, "rvs", None))
        return {
            "duration": duration,
            "sampling_source": source,
            "fallback_used": source == "mean_fallback",
            "fallback_reason": reason if source == "mean_fallback" else None,
            "sampling_status": reason,
            "distribution_available": has_sampler,
            "mean_available": mean_time is not None,
        }

    def sample_holding_time(self, current_state, behaviour_model):

        return self.sample_holding_time_with_metadata(
            current_state, behaviour_model
        )["duration"]

    def sample_interarrival_time(
        self,
        behaviour_model,
    ):

        distribution = (
            behaviour_model.interarrival_distribution
        )

        mean_time = (
            behaviour_model.mean_interarrival_time
        )

        return self.__sample_duration(
            distribution,
            mean_time,
        )





    def sample_setup_time(
        self,
        behaviour_model,
    ):

        distribution = (
            behaviour_model.setup_distribution
        )

        mean_time = (
            behaviour_model.mean_setup_time
        )

        return self.__sample_duration(
            distribution,
            mean_time,
        )
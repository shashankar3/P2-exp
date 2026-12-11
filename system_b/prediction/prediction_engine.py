from copy import deepcopy

from system_b.prediction.semi_markov import SemiMarkov


class PredictionEngine:


    def __init__(self, markov_chain):

        self.markov_chain = markov_chain
        self.semi_markov = SemiMarkov()




    @staticmethod
    def _state_model_attributes(machine_state):
        state_name = getattr(machine_state, "name", str(machine_state))
        mapping = {
            "IDLE": ("idle_distribution", "mean_idle_time"),
            "SETUP": ("setup_distribution", "mean_setup_time"),
            "PROCESSING": ("processing_distribution", "processing_mean"),
            "FAULTED": ("fault_response_distribution", "mean_fault_response_time"),
            "REPAIR": ("repair_distribution", "mean_repair_time"),
        }
        return state_name, mapping.get(state_name)

    @staticmethod
    def _has_fitted_distribution(distribution):
        if distribution is None:
            return False
        if isinstance(distribution, dict):
            distribution = distribution.get("distribution_object")
        return distribution is not None and callable(getattr(distribution, "rvs", None))

    def _get_behaviour_model_with_source(
        self,
        behaviour_model,
        worker_id=None,
        machine_state=None,
    ):







        if behaviour_model is None or machine_state is None:
            return behaviour_model, "global"

        state_name, attributes = self._state_model_attributes(machine_state)
        if attributes is None or state_name not in {"SETUP", "PROCESSING", "REPAIR"}:
            return behaviour_model, "global"

        distribution_attr, mean_attr = attributes
        worker_model = None
        worker_models = getattr(behaviour_model, "worker_behaviours", {}) or {}
        if worker_id is not None:
            worker_model = worker_models.get(str(worker_id))

        if worker_model is not None:
            worker_distribution = getattr(worker_model, distribution_attr, None)
            if self._has_fitted_distribution(worker_distribution):
                return worker_model, "worker_specific_distribution"

        global_distribution = getattr(behaviour_model, distribution_attr, None)
        if self._has_fitted_distribution(global_distribution):
            return behaviour_model, "global_same_state_fallback"

        if worker_model is not None:
            worker_mean = getattr(worker_model, mean_attr, None)
            try:
                if worker_mean is not None and float(worker_mean) >= 0.0:
                    return worker_model, "worker_specific_mean_fallback"
            except (TypeError, ValueError, OverflowError):
                pass

        return behaviour_model, "global_mean_fallback"

    def _get_behaviour_model(
        self,
        behaviour_model,
        worker_id=None,
        machine_state=None,
    ):
        model, _ = self._get_behaviour_model_with_source(
            behaviour_model, worker_id, machine_state
        )
        return model

    def get_duration_model_selection(
        self,
        behaviour_model,
        current_state,
        worker_id=None,
    ):






        selected_model, source = self._get_behaviour_model_with_source(
            behaviour_model, worker_id, current_state
        )
        state_name, attributes = self._state_model_attributes(current_state)
        distribution_available = False
        mean_available = False
        if attributes is not None and selected_model is not None:
            distribution_attr, mean_attr = attributes
            distribution_available = self._has_fitted_distribution(
                getattr(selected_model, distribution_attr, None)
            )
            mean_value = getattr(selected_model, mean_attr, None)
            try:
                mean_available = (
                    mean_value is not None
                    and float(mean_value) >= 0.0
                )
            except (TypeError, ValueError, OverflowError):
                mean_available = False
        return {
            "model": selected_model,
            "model_source": source,
            "state": state_name,
            "distribution_available": distribution_available,
            "mean_available": mean_available,
            "worker_id": worker_id,
        }

    def predict_current_state_duration(
        self,
        current_state,
        behaviour_model,
        worker_id=None,
    ):






        selection = self.get_duration_model_selection(
            behaviour_model, current_state, worker_id
        )
        if selection["model"] is None:
            return {
                "duration": None,
                "model_source": selection["model_source"],
                "distribution_available": False,
                "mean_available": False,
                "worker_id": worker_id,
                "state": selection["state"],
                "sampling_source": "unavailable",
                "fallback_used": False,
                "fallback_reason": "no_selected_behaviour_model",
                "sampling_status": "no_selected_behaviour_model",
            }

        sampling_result = self.semi_markov.sample_holding_time_with_metadata(
            current_state, selection["model"]
        )
        return {
            "duration": sampling_result.get("duration"),
            "model_source": selection["model_source"],
            "distribution_available": selection["distribution_available"],
            "mean_available": selection["mean_available"],
            "worker_id": worker_id,
            "state": selection["state"],
            "sampling_source": sampling_result.get("sampling_source"),
            "fallback_used": sampling_result.get("fallback_used", False),
            "fallback_reason": sampling_result.get("fallback_reason"),
            "sampling_status": sampling_result.get("sampling_status"),
        }




    def predict(
        self,
        operational_state,
        behaviour_model,
        prediction_steps=10,
    ):


        state = deepcopy(
            operational_state
        )

        trajectory = []

        for _ in range(
            prediction_steps
        ):

            current_state = (
                state.machine_state
            )





            current_worker_id = getattr(
                state,
                "current_worker_id",
                None,
            )





            next_state = (
                self.markov_chain.predict_next_state(
                    current_state
                )
            )

            if next_state is None:
                break





            prediction_behaviour = (
                self._get_behaviour_model(
                    behaviour_model,
                    current_worker_id,
                    current_state,
                )
            )




            holding_time = (
                self.semi_markov.sample_holding_time(
                    current_state,
                    prediction_behaviour,
                )
            )

            if holding_time is None:
                break

            holding_time = max(
                0.0,
                float(holding_time),
            )




            transition_time = (
                state.simulation_time
                + holding_time
            )

            state.simulation_time = (
                transition_time
            )





            state.machine_state = (
                next_state
            )





            prediction = {
                "current_state":
                    current_state.name,

                "holding_time":
                    round(
                        holding_time,
                        2,
                    ),

                "next_state":
                    next_state.name,

                "transition_time":
                    round(
                        float(
                            transition_time
                        ),
                        2,
                    ),

                "worker_id":
                    current_worker_id,
            }

            trajectory.append(
                prediction
            )

        return trajectory





    def predict_job_arrivals(
        self,
        behaviour_model,
        start_time=0.0,
        prediction_count=10,
    ):


        current_time = float(
            start_time
        )

        arrivals = []

        for job_index in range(
            1,
            prediction_count + 1,
        ):

            interarrival_time = (
                self.semi_markov.sample_interarrival_time(
                    behaviour_model
                )
            )

            if interarrival_time is None:
                break

            interarrival_time = max(
                0.0,
                float(interarrival_time),
            )

            current_time += (
                interarrival_time
            )

            arrivals.append(
                {
                    "job_index":
                        job_index,

                    "interarrival_time":
                        round(
                            interarrival_time,
                            2,
                        ),

                    "arrival_time":
                        round(
                            current_time,
                            2,
                        ),
                }
            )

        return arrivals





    def predict_next_job_arrival(
        self,
        behaviour_model,
        current_time=0.0,
    ):


        interarrival_time = (
            self.semi_markov.sample_interarrival_time(
                behaviour_model
            )
        )

        if interarrival_time is None:
            return None

        interarrival_time = max(
            0.0,
            float(interarrival_time),
        )

        arrival_time = (
            float(current_time)
            + interarrival_time
        )

        return {
            "interarrival_time":
                round(
                    interarrival_time,
                    2,
                ),

            "arrival_time":
                round(
                    arrival_time,
                    2,
                ),
        }





    def predict_next_setup(
        self,
        behaviour_model,
        worker_id=None,
    ):


        prediction_behaviour = (
            self._get_behaviour_model(
                behaviour_model,
                worker_id,
                "SETUP",
            )
        )

        setup_time = (
            self.semi_markov.sample_setup_time(
                prediction_behaviour
            )
        )

        if setup_time is None:
            return None

        return {
            "setup_time":
                round(
                    max(
                        0.0,
                        float(setup_time),
                    ),
                    2,
                ),

            "worker_id":
                worker_id,
        }
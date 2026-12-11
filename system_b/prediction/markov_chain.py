import random

from common_model.models.state_transitions import StateTransitions


class MarkovChain:


    def __init__(self):





        self.transition_counts = {}





        self.transition_probabilities = {}





    def observe_transition(
        self,
        current_state,
        next_state,
    ):





        StateTransitions.validate(
            current_state,
            next_state,
        )

        key = (
            current_state,
            next_state,
        )

        self.transition_counts[key] = (
            self.transition_counts.get(
                key,
                0,
            )
            + 1
        )

        self.__update_probabilities()





    def get_transition_probability(
        self,
        current_state,
        next_state,
    ):


        return self.transition_probabilities.get(
            (
                current_state,
                next_state,
            ),
            0.0,
        )





    def __update_probabilities(
        self,
    ):

        self.transition_probabilities.clear()





        totals = {}

        for (
            current_state,
            _,
        ), count in self.transition_counts.items():

            totals[current_state] = (
                totals.get(
                    current_state,
                    0,
                )
                + count
            )





        for (
            current_state,
            next_state,
        ), count in self.transition_counts.items():

            total = totals.get(
                current_state,
                0,
            )

            if total <= 0:
                continue

            self.transition_probabilities[
                (
                    current_state,
                    next_state,
                )
            ] = (
                count / total
            )





    def predict_next_state(
        self,
        current_state,
        sample=False,
    ):

        candidates = []

        allowed_states = (
            StateTransitions.allowed_next_states(
                current_state
            )
        )

        for (
            state,
            next_state,
        ), probability in (
            self.transition_probabilities.items()
        ):

            if (
                state == current_state
                and next_state in allowed_states
                and probability > 0.0
            ):

                candidates.append(
                    (
                        next_state,
                        probability,
                    )
                )

        if not candidates:
            return None





        total_probability = sum(
            probability
            for (
                _,
                probability,
            ) in candidates
        )

        if total_probability <= 0.0:
            return None

        candidates = [
            (
                next_state,
                probability / total_probability,
            )
            for (
                next_state,
                probability,
            ) in candidates
        ]





        if not sample:
            return max(
                candidates,
                key=lambda item: item[1],
            )[0]

        r = random.random()
        cumulative = 0.0

        for (
            next_state,
            probability,
        ) in candidates:

            cumulative += probability

            if r <= cumulative:
                return next_state

        return candidates[-1][0]





    def get_transition_matrix(
        self,
    ):


        return self.transition_probabilities
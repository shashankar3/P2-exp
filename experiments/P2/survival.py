

























from __future__ import annotations

import math
from typing import Any, Optional, Tuple

from scipy.integrate import quad


def unwrap_distribution(distribution: Any):

    if distribution is None:
        return None

    if isinstance(distribution, dict):
        return distribution.get("distribution_object")

    return distribution


def _finite_nonnegative(value: float, name: str) -> float:
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            f"{name} must be a finite non-negative number."
        ) from exc

    if not math.isfinite(value) or value < 0.0:
        raise ValueError(
            f"{name} must be a finite non-negative number."
        )

    return value


def _require_distribution(distribution: Any):
    frozen = unwrap_distribution(distribution)

    if frozen is None:
        raise ValueError(
            "A fitted SciPy duration distribution is required."
        )

    for method in ("cdf", "sf", "ppf"):
        if not callable(getattr(frozen, method, None)):
            raise TypeError(
                f"The fitted distribution must provide a {method} method."
            )

    return frozen


def has_continuous_pdf(distribution: Any) -> bool:

    frozen = unwrap_distribution(distribution)

    return (
        frozen is not None
        and callable(getattr(frozen, "pdf", None))
    )


def survival_probability(
    distribution: Any,
    elapsed_time: float,
) -> float:

    frozen = _require_distribution(distribution)
    t = _finite_nonnegative(elapsed_time, "elapsed_time")

    value = float(frozen.sf(t))

    if not math.isfinite(value):
        raise ArithmeticError(
            "The fitted distribution returned a non-finite survival probability."
        )

    return min(1.0, max(0.0, value))


def cumulative_probability(
    distribution: Any,
    elapsed_time: float,
) -> float:

    frozen = _require_distribution(distribution)
    t = _finite_nonnegative(elapsed_time, "elapsed_time")

    value = float(frozen.cdf(t))

    if not math.isfinite(value):
        raise ArithmeticError(
            "The fitted distribution returned a non-finite CDF value."
        )

    return min(1.0, max(0.0, value))


def hazard_rate(
    distribution: Any,
    elapsed_time: float,
) -> Optional[float]:






    frozen = _require_distribution(distribution)
    t = _finite_nonnegative(elapsed_time, "elapsed_time")

    survival = float(frozen.sf(t))

    if not math.isfinite(survival) or survival <= 0.0:
        return None

    if not callable(getattr(frozen, "pdf", None)):
        return None

    density = float(frozen.pdf(t))

    if not math.isfinite(density) or density < 0.0:
        return None

    result = density / survival

    return result if math.isfinite(result) else None


def conditional_survival_probability(
    distribution: Any,
    elapsed_age: float,
    additional_time: float,
) -> float:





    frozen = _require_distribution(distribution)

    age = _finite_nonnegative(elapsed_age, "elapsed_age")
    horizon = _finite_nonnegative(additional_time, "additional_time")

    denominator = float(frozen.sf(age))

    if not math.isfinite(denominator) or denominator <= 0.0:
        raise ValueError(
            "Conditional survival is undefined because S(elapsed_age) is zero."
        )

    numerator = float(frozen.sf(age + horizon))

    if not math.isfinite(numerator):
        raise ArithmeticError(
            "The fitted distribution returned a non-finite survival value."
        )

    return min(1.0, max(0.0, numerator / denominator))


def conditional_transition_probability(
    distribution: Any,
    elapsed_age: float,
    additional_time: float,
) -> float:

    return 1.0 - conditional_survival_probability(
        distribution,
        elapsed_age,
        additional_time,
    )


def median_remaining_duration(
    distribution: Any,
    elapsed_age: float = 0.0,
) -> float:

    frozen = _require_distribution(distribution)
    age = _finite_nonnegative(elapsed_age, "elapsed_age")

    if age == 0.0:
        value = float(frozen.ppf(0.5))
    else:
        survival_at_age = float(frozen.sf(age))

        if (
            not math.isfinite(survival_at_age)
            or survival_at_age <= 0.0
        ):
            raise ValueError(
                "Cannot calculate a conditional median when S(age) is zero."
            )

        target_cdf = 1.0 - 0.5 * survival_at_age
        total_median = float(frozen.ppf(target_cdf))
        value = max(0.0, total_median - age)

    if not math.isfinite(value):
        raise ArithmeticError(
            "The fitted distribution returned a non-finite median."
        )

    return max(0.0, value)


def prediction_interval(
    distribution: Any,
    coverage: float = 0.90,
    elapsed_age: float = 0.0,
) -> Tuple[float, float]:








    frozen = _require_distribution(distribution)
    age = _finite_nonnegative(elapsed_age, "elapsed_age")

    coverage = float(coverage)

    if not math.isfinite(coverage) or not 0.0 < coverage < 1.0:
        raise ValueError(
            "coverage must be strictly between 0 and 1."
        )

    lower_quantile = (1.0 - coverage) / 2.0
    upper_quantile = (1.0 + coverage) / 2.0

    if age == 0.0:
        lower = float(frozen.ppf(lower_quantile))
        upper = float(frozen.ppf(upper_quantile))
    else:
        survival_at_age = float(frozen.sf(age))

        if (
            not math.isfinite(survival_at_age)
            or survival_at_age <= 0.0
        ):
            raise ValueError(
                "Cannot calculate a conditional interval when S(age) is zero."
            )

        lower_cdf = 1.0 - survival_at_age * (1.0 - lower_quantile)
        upper_cdf = 1.0 - survival_at_age * (1.0 - upper_quantile)

        lower_total = float(frozen.ppf(lower_cdf))
        upper_total = float(frozen.ppf(upper_cdf))

        lower = max(0.0, lower_total - age)
        upper = max(0.0, upper_total - age)

    if not (math.isfinite(lower) and math.isfinite(upper)):
        raise ArithmeticError(
            "The fitted distribution returned a non-finite prediction interval."
        )

    return max(0.0, lower), max(0.0, upper)


def negative_log_likelihood(
    distribution: Any,
    observed_duration: float,
    censored: bool = False,
    epsilon: float = 1e-12,
    elapsed_age: float = 0.0,
) -> float:

















    frozen = _require_distribution(distribution)

    remaining = _finite_nonnegative(
        observed_duration,
        "observed_duration",
    )
    age = _finite_nonnegative(elapsed_age, "elapsed_age")

    epsilon = float(epsilon)

    if not math.isfinite(epsilon) or not 0.0 < epsilon < 0.5:
        raise ValueError("epsilon must be between 0 and 0.5.")

    if not censored and not callable(getattr(frozen, "pdf", None)):
        raise TypeError(
            "Continuous NLL is unavailable because this fitted distribution "
            "does not provide a PDF; a PMF is deliberately not substituted."
        )

    total_time = age + remaining

    if age == 0.0:
        likelihood = float(
            frozen.sf(total_time)
            if censored
            else frozen.pdf(total_time)
        )
    else:
        survival_at_age = float(frozen.sf(age))

        if (
            not math.isfinite(survival_at_age)
            or survival_at_age <= 0.0
        ):
            raise ValueError(
                "Conditional NLL is undefined because S(elapsed_age) is zero."
            )

        numerator = float(
            frozen.sf(total_time)
            if censored
            else frozen.pdf(total_time)
        )

        likelihood = numerator / survival_at_age

    if not math.isfinite(likelihood) or likelihood < 0.0:
        raise ArithmeticError(
            "The fitted distribution returned an invalid likelihood."
        )

    return -math.log(max(likelihood, epsilon))


def crps(
    distribution: Any,
    observed_duration: float,
    censored: bool = False,
    elapsed_age: float = 0.0,
) -> Optional[float]:



















    if censored:
        return None

    frozen = _require_distribution(distribution)

    observed = _finite_nonnegative(
        observed_duration,
        "observed_duration",
    )
    age = _finite_nonnegative(elapsed_age, "elapsed_age")

    survival_at_age = None

    if age > 0.0:
        survival_at_age = float(frozen.sf(age))

        if (
            not math.isfinite(survival_at_age)
            or survival_at_age <= 0.0
        ):
            raise ValueError(
                "Conditional CRPS is undefined because S(elapsed_age) is zero."
            )

    def integrand(x):
        if age == 0.0:

            cdf_value = float(frozen.cdf(x))
        elif x < 0.0:

            cdf_value = 0.0
        else:
            conditional_survival = (
                float(frozen.sf(age + x)) / survival_at_age
            )
            cdf_value = 1.0 - conditional_survival

        if not math.isfinite(cdf_value):
            raise ArithmeticError(
                "Non-finite CDF value during CRPS integration."
            )

        cdf_value = min(1.0, max(0.0, cdf_value))
        target = 0.0 if x < observed else 1.0

        difference = cdf_value - target

        return difference * difference

    value, _ = quad(
        integrand,
        -math.inf,
        math.inf,
        epsabs=1e-7,
        epsrel=1e-6,
        limit=250,
    )

    if not math.isfinite(value):
        raise ArithmeticError(
            "CRPS integration did not produce a finite result."
        )

    return max(0.0, float(value))


def distribution_metadata(distribution: Any) -> dict:





    frozen = _require_distribution(distribution)

    metadata = {
        "distribution_name": getattr(
            getattr(frozen, "dist", None),
            "name",
            None,
        ),
        "distribution_args": list(
            getattr(frozen, "args", ()) or ()
        ),
        "distribution_kwds": dict(
            getattr(frozen, "kwds", {}) or {}
        ),
    }

    def make_json_safe(value):
        if hasattr(value, "item"):
            try:
                return value.item()
            except (ValueError, TypeError):
                pass

        if isinstance(value, dict):
            return {
                str(k): make_json_safe(v)
                for k, v in value.items()
            }

        if isinstance(value, (list, tuple)):
            return [
                make_json_safe(v)
                for v in value
            ]

        if isinstance(value, (str, int, float, bool)) or value is None:
            return value

        return str(value)

    return make_json_safe(metadata)


def survival_curve(
    distribution: Any,
    maximum_time: float,
    elapsed_age: float = 0.0,
    number_of_points: int = 101,
) -> list[dict]:








    frozen = _require_distribution(distribution)

    age = _finite_nonnegative(elapsed_age, "elapsed_age")
    maximum = _finite_nonnegative(maximum_time, "maximum_time")

    if maximum <= 0.0:
        raise ValueError("maximum_time must be greater than zero.")

    if not isinstance(number_of_points, int) or number_of_points < 2:
        raise ValueError(
            "number_of_points must be an integer >= 2."
        )

    survival_at_age = float(frozen.sf(age))

    if (
        not math.isfinite(survival_at_age)
        or survival_at_age <= 0.0
    ):
        raise ValueError(
            "Cannot construct a conditional curve when S(age) is zero."
        )

    points = []

    for index in range(number_of_points):
        future_time = maximum * index / (number_of_points - 1)

        probability = (
            float(frozen.sf(age + future_time))
            / survival_at_age
        )

        probability = min(1.0, max(0.0, probability))

        points.append({
            "future_time": future_time,
            "survival_probability": probability,
            "transition_probability": 1.0 - probability,
        })

    return points


def build_survival_forecast(
    distribution: Any,
    horizons,
    elapsed_age: float = 0.0,
    coverage: float = 0.90,
    actual_duration: Optional[float] = None,
    curve_maximum_time: Optional[float] = None,
    curve_points: int = 101,
    censored: bool = False,
) -> dict:








    frozen = _require_distribution(distribution)

    age = _finite_nonnegative(elapsed_age, "elapsed_age")

    forecast = {
        "elapsed_age": age,
        "survival_at_elapsed_age": survival_probability(
            frozen,
            age,
        ),
        "hazard_at_elapsed_age": hazard_rate(
            frozen,
            age,
        ),
        "prediction_interval_coverage": float(coverage),
    }

    lower, upper = prediction_interval(
        frozen,
        coverage=coverage,
        elapsed_age=age,
    )

    forecast["remaining_time_interval_lower"] = lower
    forecast["remaining_time_interval_upper"] = upper
    forecast["remaining_time_interval_width"] = upper - lower

    forecast.update(distribution_metadata(frozen))

    if actual_duration is not None:
        actual = _finite_nonnegative(
            actual_duration,
            "actual_duration",
        )

        if actual < age:
            raise ValueError(
                "actual_duration cannot be shorter than elapsed_age."
            )

        remaining = actual - age

        forecast["actual_duration"] = actual
        forecast["remaining_duration"] = remaining
        forecast["interval_contains_actual"] = bool(
            lower <= remaining <= upper
        )
    else:
        remaining = None

        forecast["actual_duration"] = None
        forecast["remaining_duration"] = None
        forecast["interval_contains_actual"] = None

    forecast["remaining_time_median_prediction"] = (
        median_remaining_duration(
            frozen,
            elapsed_age=age,
        )
    )

    forecast["nll_available"] = bool(
        censored
        or callable(getattr(frozen, "pdf", None))
    )

    forecast["nll_unavailable_reason"] = (
        None
        if forecast["nll_available"]
        else "continuous_pdf_unavailable; PMF was not substituted"
    )

    if remaining is not None:
        try:
            forecast["nll"] = negative_log_likelihood(
                frozen,
                remaining,
                censored=censored,
                elapsed_age=age,
            )
        except (
            TypeError,
            ValueError,
            ArithmeticError,
            OverflowError,
        ):
            forecast["nll"] = None
            forecast["nll_available"] = False

        forecast["crps"] = crps(
            frozen,
            remaining,
            censored=censored,
            elapsed_age=age,
        )
    else:
        forecast["nll"] = None
        forecast["crps"] = None

    if curve_maximum_time is not None:
        forecast["survival_curve"] = survival_curve(
            frozen,
            maximum_time=curve_maximum_time,
            elapsed_age=age,
            number_of_points=curve_points,
        )
    else:
        forecast["survival_curve"] = None

    forecast["right_censored"] = bool(censored)

    for horizon in horizons:
        horizon = _finite_nonnegative(horizon, "horizon")

        if horizon <= 0.0:
            raise ValueError(
                "Forecast horizons must be greater than zero."
            )

        survival_value = conditional_survival_probability(
            frozen,
            elapsed_age=age,
            additional_time=horizon,
        )
        transition_value = 1.0 - survival_value



        forecast[f"survival_probability_{horizon:g}s"] = survival_value
        forecast[f"transition_probability_{horizon:g}s"] = transition_value



        forecast[f"survival_probability_{horizon:g}"] = survival_value
        forecast[f"transition_probability_{horizon:g}"] = transition_value


    forecast["survival_median_prediction"] = forecast[
        "remaining_time_median_prediction"
    ]
    forecast["lower_90_interval"] = forecast[
        "remaining_time_interval_lower"
    ]
    forecast["upper_90_interval"] = forecast[
        "remaining_time_interval_upper"
    ]
    forecast["interval_width_90"] = forecast[
        "remaining_time_interval_width"
    ]

    return forecast

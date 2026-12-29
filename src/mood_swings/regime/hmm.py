import math
from typing import Literal

RegimeLabel = Literal["Trending", "Ranging", "Volatility expanding", "Unclear"]


def _gaussian_pdf(x: float, mean: float, var: float) -> float:
    var = max(var, 1e-8)
    denom = math.sqrt(2.0 * math.pi * var)
    exponent = -((x - mean) ** 2) / (2.0 * var)
    return max(math.exp(max(exponent, -700.0)) / denom, 1e-300)


def extract_features(candles: list[dict]) -> list[tuple[float, float]]:
    """Extract (abs_log_return, high_low_range_pct) from closed candles."""
    features: list[tuple[float, float]] = []
    for i in range(1, len(candles)):
        prev_close = float(candles[i - 1]["close"])
        close = float(candles[i]["close"])
        high = float(candles[i]["high"])
        low = float(candles[i]["low"])
        if prev_close <= 0 or close <= 0:
            continue
        abs_ret = abs(math.log(close / prev_close))
        range_pct = (high - low) / close
        features.append((abs_ret, range_pct))
    return features


class GaussianHMMRegimeDetector:
    """3-state diagonal Gaussian HMM written from scratch for market regime detection."""

    def __init__(self, n_states: int = 3, confidence_threshold: float = 0.55) -> None:
        self.n_states = n_states
        self.confidence_threshold = confidence_threshold
        self.pi: list[float] = [1.0 / n_states] * n_states
        self.A: list[list[float]] = [
            [0.8 if i == j else 0.2 / (n_states - 1) for j in range(n_states)]
            for i in range(n_states)
        ]
        # Emission parameters: means and variances for 2 features per state
        self.means: list[list[float]] = [[0.001 * (s + 1), 0.002 * (s + 1)] for s in range(n_states)]
        self.vars: list[list[float]] = [[1e-4, 1e-4] for _ in range(n_states)]
        self.state_labels: dict[int, RegimeLabel] = {}
        self._fitted = False

    def fit(self, candles: list[dict], n_iter: int = 15) -> None:
        """Train the HMM on broker candle data using Baum-Welch (EM)."""
        obs = extract_features(candles)
        T = len(obs)
        if T < 10:
            raise ValueError("Need at least 11 candles to fit HMM")

        # Initialize means from quantiles of range_pct
        sorted_by_range = sorted(obs, key=lambda x: x[1])
        for s in range(self.n_states):
            idx = min(T - 1, int((s + 0.5) * T / self.n_states))
            self.means[s] = [sorted_by_range[idx][0], sorted_by_range[idx][1]]
            self.vars[s] = [1e-4, 1e-4]

        for _ in range(n_iter):
            B = [
                [
                    _gaussian_pdf(obs[t][0], self.means[s][0], self.vars[s][0])
                    * _gaussian_pdf(obs[t][1], self.means[s][1], self.vars[s][1])
                    for s in range(self.n_states)
                ]
                for t in range(T)
            ]

            alpha, scales = self._forward(B)
            beta = self._backward(B, scales)

            # Gamma: posterior state probabilities
            gamma = [[0.0] * self.n_states for _ in range(T)]
            for t in range(T):
                denom = sum(alpha[t][s] * beta[t][s] for s in range(self.n_states)) or 1e-300
                for s in range(self.n_states):
                    gamma[t][s] = (alpha[t][s] * beta[t][s]) / denom

            # Update pi
            self.pi = [max(gamma[0][s], 1e-6) for s in range(self.n_states)]
            pi_sum = sum(self.pi)
            self.pi = [p / pi_sum for p in self.pi]

            # Update transition matrix A
            for i in range(self.n_states):
                denom_i = sum(gamma[t][i] for t in range(T - 1)) or 1e-300
                for j in range(self.n_states):
                    num_ij = 0.0
                    for t in range(T - 1):
                        num_ij += alpha[t][i] * self.A[i][j] * B[t + 1][j] * beta[t + 1][j]
                    self.A[i][j] = max(num_ij / denom_i, 1e-6)
                row_sum = sum(self.A[i])
                self.A[i] = [v / row_sum for v in self.A[i]]

            # Update emission means & variances
            for s in range(self.n_states):
                weight_sum = sum(gamma[t][s] for t in range(T)) or 1e-300
                for d in range(2):
                    mean_d = sum(gamma[t][s] * obs[t][d] for t in range(T)) / weight_sum
                    var_d = sum(gamma[t][s] * ((obs[t][d] - mean_d) ** 2) for t in range(T)) / weight_sum
                    self.means[s][d] = mean_d
                    self.vars[s][d] = max(var_d, 1e-8)

        # Label states by average volatility/range_pct
        ranked = sorted(range(self.n_states), key=lambda s: self.means[s][1])
        self.state_labels = {
            ranked[0]: "Ranging",
            ranked[1]: "Trending",
            ranked[2]: "Volatility expanding",
        }
        self._fitted = True

    def predict(self, candles: list[dict]) -> tuple[RegimeLabel, float]:
        """Predict the current market regime and posterior confidence."""
        if not self._fitted:
            return "Unclear", 0.0
        obs = extract_features(candles)
        if not obs:
            return "Unclear", 0.0

        T = len(obs)
        B = [
            [
                _gaussian_pdf(obs[t][0], self.means[s][0], self.vars[s][0])
                * _gaussian_pdf(obs[t][1], self.means[s][1], self.vars[s][1])
                for s in range(self.n_states)
            ]
            for t in range(T)
        ]
        alpha, _ = self._forward(B)
        last = alpha[-1]
        best_state = max(range(self.n_states), key=lambda s: last[s])
        confidence = last[best_state]
        if confidence < self.confidence_threshold:
            return "Unclear", round(confidence, 4)
        return self.state_labels[best_state], round(confidence, 4)

    def _forward(self, B: list[list[float]]) -> tuple[list[list[float]], list[float]]:
        T = len(B)
        alpha = [[0.0] * self.n_states for _ in range(T)]
        scales = [0.0] * T

        for s in range(self.n_states):
            alpha[0][s] = self.pi[s] * B[0][s]
        scales[0] = sum(alpha[0]) or 1e-300
        alpha[0] = [a / scales[0] for a in alpha[0]]

        for t in range(1, T):
            for s in range(self.n_states):
                alpha[t][s] = sum(alpha[t - 1][i] * self.A[i][s] for i in range(self.n_states)) * B[t][s]
            scales[t] = sum(alpha[t]) or 1e-300
            alpha[t] = [a / scales[t] for a in alpha[t]]
        return alpha, scales

    def _backward(self, B: list[list[float]], scales: list[float]) -> list[list[float]]:
        T = len(B)
        beta = [[0.0] * self.n_states for _ in range(T)]
        beta[T - 1] = [1.0] * self.n_states
        for t in range(T - 2, -1, -1):
            for i in range(self.n_states):
                beta[t][i] = sum(
                    self.A[i][j] * B[t + 1][j] * beta[t + 1][j] for j in range(self.n_states)
                )
            scale = scales[t + 1] or 1e-300
            beta[t] = [b / scale for b in beta[t]]
        return beta

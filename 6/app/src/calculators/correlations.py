"""Expert correlation diagnostics, nearest correlation and Gaussian copula calibration."""
from dataclasses import dataclass
from itertools import combinations

import numpy as np
from scipy import optimize, special

from ..models import Array
from .distributions import marginal


@dataclass(frozen=True)
class CorrelationResult:
    raw_cholesky: str
    eigenvalues: Array
    eigenvector: Array
    triples: tuple[dict, ...]
    corridors: dict[tuple[str, str], tuple[float, float]]
    target: Array
    shifted: Array
    pairwise_latent: Array
    latent: Array
    expected: Array
    target_iterations: int
    latent_iterations: int
    target_error: float
    latent_error: float


def shift_to_pd(matrix, floor):
    lam = np.linalg.eigvalsh(matrix)[0]
    shift = max(0, (floor - lam) / (1 - floor))
    return (matrix + shift * np.eye(len(matrix))) / (1 + shift)


def nearest_correlation(matrix, settings):
    y = matrix.copy()
    correction = np.zeros_like(y)
    for step in range(1, settings.higham_iterations + 1):
        previous = y
        residual = y - correction
        w, v = np.linalg.eigh(residual)
        projected = (v * np.maximum(w, 0)) @ v.T
        correction = projected - residual
        y = projected.copy()
        np.fill_diagonal(y, 1)
        error = np.linalg.norm(y - previous, "fro")
        if error <= settings.higham_tolerance:
            pd = shift_to_pd(y, settings.pd_floor)
            np.linalg.cholesky(pd)
            return pd, step, error
    raise RuntimeError(f"Higham has not converged after {step} iterations (delta={error})")


def inspect_triples(matrix, names):
    rows = []
    conflicts = []
    for group in combinations(range(len(names)), 3):
        triple = matrix[np.ix_(group, group)]
        eigmin = np.linalg.eigvalsh(triple)[0]
        if eigmin < 0:
            conflicts.append({})
        for i, j in combinations(group, 2):
            k = next(x for x in group if x not in (i, j))
            a, b = matrix[i, k], matrix[j, k]
            root = np.sqrt((1-a*a) * (1-b*b))
            low, high = a*b-root, a*b+root
            pair = (names[i], names[j])
            partial = (matrix[i, j]-a*b)/root if root > 0 else None
            if eigmin < 0 and not low <= matrix[i, j] <= high:
                conflicts[-1][pair] = (low, high)
            rows.append(dict(triple=" / ".join(names[x] for x in group), pair=" / ".join(pair),
                             given=names[k], eigen_min=eigmin,
                             determinant=np.linalg.det(triple), valid=bool(eigmin >= 0),
                             rho=matrix[i, j], partial=partial, low=low, high=high))
    intersections = {}
    if conflicts:
        for pair in set.intersection(*(set(c) for c in conflicts)):
            intersections[pair] = (max(c[pair][0] for c in conflicts),
                                   min(c[pair][1] for c in conflicts))
    return tuple(rows), dict(sorted(intersections.items()))


def inverse_transform(law, normal_scores):
    eps = np.finfo(float).eps
    return law.ppf(np.clip(special.ndtr(normal_scores), eps, 1 - eps))


class CopulaPearson:
    def __init__(self, data):
        self.drivers = data.drivers
        truncate = data.meta.model_conventions.truncate_lognormals_in_mc
        self.laws = [marginal(d, truncate) for d in self.drivers]
        self.log_sigmas = [
            np.sqrt(np.log1p((d.sample_std / d.sample_mean) ** 2))
            if d.dist_type == "lognormal" and not truncate else None for d in self.drivers]
        x, w = special.roots_hermitenorm(data.settings.quadrature_nodes)
        self.x, self.w = x, w / np.sqrt(2*np.pi)
        self.transformed = [inverse_transform(law, x) for law in self.laws]
        self.means = [self.w @ values for values in self.transformed]
        self.stds = [np.sqrt(self.w @ (values - mean)**2)
                     for values, mean in zip(self.transformed, self.means)]

    def physical(self, i, j, rho):
        a, b = self.log_sigmas[i], self.log_sigmas[j]
        if a is not None and b is not None:
            return np.expm1(rho*a*b) / np.sqrt(np.expm1(a*a)*np.expm1(b*b))
        z = rho*self.x[:, None] + np.sqrt(max(0, 1-rho*rho))*self.x[None, :]
        shifted = inverse_transform(self.laws[j], z) - self.means[j]
        cov = self.w @ ((self.transformed[i]-self.means[i]) * (shifted @ self.w))
        return cov / (self.stds[i]*self.stds[j])

    def latent_pair(self, i, j, target):
        left, right = self.physical(i, j, -1), self.physical(i, j, 1)
        if target <= left:
            return -1
        if target >= right:
            return 1
        a, b = self.log_sigmas[i], self.log_sigmas[j]
        if a is not None and b is not None:
            return np.log1p(target*np.sqrt(np.expm1(a*a)*np.expm1(b*b))) / (a*b)
        return optimize.brentq(lambda r: self.physical(i, j, r)-target, -1, 1)

    def convert(self, matrix, transform):
        output = np.eye(len(matrix))
        for i, j in combinations(range(len(matrix)), 2):
            output[i, j] = output[j, i] = transform(i, j, matrix[i, j])
        return output


class CorrelationSanitizer:
    def run(self, data):
        raw = data.correlations.expert
        settings = data.settings
        if (raw.shape != (len(data.drivers), len(data.drivers)) or not np.isfinite(raw).all()
                or not np.allclose(raw, raw.T, atol=settings.weights_tolerance, rtol=0)
                or not np.allclose(raw.diagonal(), 1, atol=settings.weights_tolerance, rtol=0)
                or np.max(np.abs(raw)) > 1):
            raise ValueError("Invalid expert correlation structure")
        try:
            np.linalg.cholesky(raw)
            raw_status = "PASS"
        except np.linalg.LinAlgError as error:
            raw_status = f"{type(error).__name__}: {error}"
        eigenvalues, vectors = np.linalg.eigh(raw)
        vector = vectors[:, 0]
        if vector[np.argmax(abs(vector))] < 0:
            vector = -vector
        all_rows, corridors = inspect_triples(raw, data.correlations.names)
        triples = tuple(dict(row) for row in all_rows[::3])
        target, target_iterations, target_error = nearest_correlation(raw, settings)
        shifted = shift_to_pd(raw, settings.pd_floor)
        np.linalg.cholesky(shifted)
        converter = CopulaPearson(data)
        pairwise = converter.convert(target, converter.latent_pair)
        latent, latent_iterations, latent_error = nearest_correlation(pairwise, settings)
        expected = converter.convert(latent, converter.physical)
        # One row per triple, with separate columns for all three conditional correlations.
        triples = tuple(dict(row, **{
            f"{k}_{n}": all_rows[start + n][k]
            for n in range(3) for k in ("pair", "given", "rho", "partial", "low", "high")
        }) for start, row in zip(range(0, len(all_rows), 3), triples))
        return CorrelationResult(raw_status, eigenvalues, vector, triples, corridors, target, shifted,
                                 pairwise, latent, expected, target_iterations, latent_iterations,
                                 target_error, latent_error)

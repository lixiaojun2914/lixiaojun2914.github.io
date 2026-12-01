"""Compare the best constant predictions under squared and absolute errors."""

from itertools import product
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

import numpy as np
import torch


def compare_residual_measures() -> None:
    residual = np.array([3.0, -4.0, 0.0])
    l0 = np.count_nonzero(residual)
    l1 = np.linalg.norm(residual, ord=1)
    l2 = np.linalg.norm(residual, ord=2)
    linf = np.linalg.norm(residual, ord=np.inf)
    mse = np.mean(residual**2)

    np.testing.assert_allclose([l0, l1, l2, linf, mse], [2, 7, 5, 4, 25 / 3])
    print(f"Residual measures: L0={l0}, L1={l1:g}, L2={l2:g}, "
          f"Linf={linf:g}, MSE={mse:.4f}")


def plot_residual_constraints() -> None:
    fig, axes = plt.subplots(2, 2, figsize=(6.4, 5.9), layout="constrained")
    angle = np.linspace(0, 2 * np.pi, 257)
    radius = 1.28
    boundaries = (
        (r"$\ell_1$", [1, 0, -1, 0, 1], [0, 1, 0, -1, 0]),
        (r"$\ell_2$", np.cos(angle), np.sin(angle)),
        (r"$\ell_\infty$", [-1, 1, 1, -1, -1], [-1, -1, 1, 1, -1]),
    )
    for ax in axes.flat:
        ax.set(xlim=(-radius, radius), ylim=(-radius, radius),
               xticks=[-1, 0, 1], yticks=[-1, 0, 1], aspect="equal")
        ax.axhline(0, color="#a0aebe", linewidth=0.9, zorder=0)
        ax.axvline(0, color="#a0aebe", linewidth=0.9, zorder=0)

    sparse_ax = axes[0, 0]
    sparse_ax.set_title(r"$\ell_0 \leq 1$")
    for start, end in (((-radius, 0), (radius, 0)), ((0, -radius), (0, radius))):
        sparse_ax.annotate(
            "", xy=end, xytext=start,
            arrowprops={"arrowstyle": "<->", "color": "#315dba", "linewidth": 2.2},
            annotation_clip=False,
        )

    for ax, (label, x, y) in zip(axes.flat[1:], boundaries):
        ax.set_title(label + r" $\leq 1$")
        ax.fill(x, y, color="#dbe8fb")
        ax.plot(x, y, color="#315dba")

    fig.supxlabel(r"Residual coordinate $r_1$")
    fig.supylabel(r"Residual coordinate $r_2$")
    fig.savefig(Path(__file__).with_name("residual-constraints.svg"), metadata={"Date": None})
    plt.close(fig)


def compare(targets: list[float]) -> None:
    y = np.asarray(targets, dtype=np.float64)
    squared_optimum = float(y.mean())
    absolute_optimum = float(np.median(y))

    print(f"targets={targets}")
    for name, prediction in (
        ("mean", squared_optimum),
        ("median", absolute_optimum),
    ):
        errors = prediction - y
        mse = float(np.mean(errors**2))
        mae = float(np.mean(np.abs(errors)))
        target_tensor = torch.from_numpy(y)
        prediction_tensor = torch.full_like(target_tensor, prediction)
        np.testing.assert_allclose(
            mse, torch.nn.functional.mse_loss(prediction_tensor, target_tensor).item()
        )
        np.testing.assert_allclose(
            mae, torch.nn.functional.l1_loss(prediction_tensor, target_tensor).item()
        )
        print(f"{name:6s} c={prediction:6.3f}  MSE={mse:7.3f}  MAE={mae:6.3f}")


def compare_estimators(
    values: tuple[int, int], probabilities: tuple[float, float], axes
) -> None:
    outcomes = np.asarray(list(product(range(2), repeat=3)))
    samples = np.asarray(values)[outcomes]
    weights = np.asarray(probabilities)[outcomes].prod(axis=1)
    np.testing.assert_allclose(weights.sum(), 1)

    print(f"Sampling distribution: values={values}, probabilities={probabilities}")
    for ax, (name, estimates) in zip(axes, (
        ("mean", samples.mean(axis=1)),
        ("median", np.median(samples, axis=1)),
    )):
        expectation = weights @ estimates
        variance = weights @ (estimates - expectation) ** 2
        mse = weights @ estimates**2
        np.testing.assert_allclose(mse, variance + expectation**2)
        print(f"{name:6s} bias={expectation:.4f}  variance={variance:.4f}")
        support, inverse = np.unique(estimates, return_inverse=True)
        mass = np.bincount(inverse, weights=weights)
        marker, stems, _ = ax.stem(support, mass, basefmt=" ")
        marker.set_color("#315dba")
        stems.set_color("#315dba")
        ax.axvline(0, color="#525b66", linestyle="--", label="Target")
        if not np.isclose(expectation, 0):
            ax.axvline(expectation, color="#ae4716", linestyle=":", label="Expectation")
        ax.set(
            xlim=(values[0] - 0.12 * (values[1] - values[0]),
                  values[1] + 0.12 * (values[1] - values[0])),
            ylim=(0, 1.08),
            xticks=np.unique([values[0], 0, values[1]]),
        )



if __name__ == "__main__":
    plt.style.use(Path(__file__).with_name("blog-figures.mplstyle"))
    compare_residual_measures()
    plot_residual_constraints()
    # Horizontal coordinate of the two-dimensional localization example.
    compare([10, 10, 10])
    compare([10, 10, 19])
    fig, axes = plt.subplots(2, 2, figsize=(8, 5), sharex="row", sharey=True,
                             layout="constrained")
    axes[0, 0].set_title("Sample mean")
    axes[0, 1].set_title("Sample median")
    for row, values, probabilities, label in (
        (axes[0], (-1, 1), (0.5, 0.5), "Symmetric"),
        (axes[1], (0, 10), (0.9, 0.1), "With contamination"),
    ):
        compare_estimators(values, probabilities, row)
        row[0].set_ylabel(f"{label}\nProbability")
    fig.supxlabel("Estimated value")
    axes[1, 1].legend(loc="upper right", frameon=False)
    fig.savefig(Path(__file__).with_name("estimator-distributions.svg"),
                metadata={"Date": None})
    plt.close(fig)

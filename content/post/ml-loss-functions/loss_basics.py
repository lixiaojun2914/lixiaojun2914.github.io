"""Check vector norms and plot two-dimensional error constraints."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

import numpy as np


def compare_error_measures() -> None:
    residual = np.array([3.0, -4.0, 0.0])
    l0 = np.count_nonzero(residual)
    l1 = np.linalg.norm(residual, ord=1)
    l2 = np.linalg.norm(residual, ord=2)
    linf = np.linalg.norm(residual, ord=np.inf)
    mse = np.mean(residual**2)

    np.testing.assert_allclose([l0, l1, l2, linf, mse], [2, 7, 5, 4, 25 / 3])
    print(f"Prediction error measures: L0={l0}, L1={l1:g}, L2={l2:g}, "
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

    for ax in axes.flat:
        ax.scatter(0.8, 0.6, s=40, color="#ae4716", edgecolor="white", zorder=4)
        ax.annotate("(0.8, 0.6)", (0.8, 0.6), xytext=(-4, 9),
                    textcoords="offset points", ha="right", color="#8a3610", fontsize=8)
    fig.supxlabel(r"Prediction error $e_1$")
    fig.supylabel(r"Prediction error $e_2$")
    fig.savefig(Path(__file__).with_name("residual-constraints.svg"), metadata={"Date": None})
    plt.close(fig)


if __name__ == "__main__":
    plt.style.use(Path(__file__).with_name("blog-figures.mplstyle"))
    compare_error_measures()
    plot_residual_constraints()

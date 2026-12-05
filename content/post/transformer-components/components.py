"""Check the Transformer component examples and reproduce their figures."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent
BLUE, GREEN, INK = "#315dba", "#117765", "#25354a"


def attention(q, k, v, mask=None):
    scores = q @ k.T / np.sqrt(q.shape[-1])
    if mask is not None:
        scores = np.where(mask, scores, -np.inf)
    shifted = scores - scores.max(axis=-1, keepdims=True)
    unnormalized = np.exp(shifted)
    weights = unnormalized / unnormalized.sum(axis=-1, keepdims=True)
    return weights, weights @ v


def rotate(x, angle):
    cosine, sine = np.cos(angle), np.sin(angle)
    return np.array([[cosine, -sine], [sine, cosine]]) @ x


def normalize(x, axis, center=True, eps=1e-5):
    centered = x - x.mean(axis=axis, keepdims=True) if center else x
    return centered / np.sqrt(np.mean(centered**2, axis=axis, keepdims=True) + eps)


def save(fig, filename):
    fig.savefig(ROOT / filename, metadata={"Date": None}, bbox_inches="tight", pad_inches=.18)
    plt.close(fig)


def box(ax, x, y, label, edge=BLUE, fill="white"):
    ax.text(x, y, label, ha="center", va="center", linespacing=1.5,
            bbox=dict(boxstyle="round,pad=.55", ec=edge, fc=fill, lw=1.25))


def arrow(ax, x0, y0, x1, y1, color=BLUE):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                arrowprops=dict(arrowstyle="->", color=color, lw=1.3,
                                shrinkA=0, shrinkB=0))


def embedding_figure():
    fig, ax = plt.subplots(figsize=(8, 1.5))
    ax.set(xlim=(0, 10), ylim=(0, 2))
    ax.axis("off")
    box(ax, 1.3, 1, "Token IDs\n0, 2, 1", fill="#edf3ff")
    arrow(ax, 2.15, 1, 3.12, 1)
    box(ax, 4.2, 1, "Gather rows\n" + r"$E[0],\ E[2],\ E[1]$")
    arrow(ax, 5.3, 1, 6.28, 1)
    box(ax, 7.95, 1, "Input matrix X\n" + r"$[1,0],\ [0,1],\ [1,1]$",
        edge=GREEN, fill="#eaf6f1")
    save(fig, "embedding-lookup.svg")


def attention_figure(full, causal):
    fig, axes = plt.subplots(1, 2, figsize=(7.5, 3.1), layout="constrained")
    for ax, weights, title in zip(axes, (full, causal), ("Unmasked", "Causal mask")):
        ax.imshow(weights, vmin=0, vmax=1, cmap="Blues")
        for (row, col), weight in np.ndenumerate(weights):
            ax.text(col, row, f"{weight:.2f}", ha="center", va="center",
                    color="white" if weight >= .6 else INK)
        ax.set(xlabel="Key position", ylabel="Query position", title=title,
               xticks=range(3), yticks=range(3))
        ax.grid(False)
    save(fig, "causal-attention.svg")


def norm_figure():
    fig, axes = plt.subplots(2, 1, figsize=(8.4, 2.9), layout="constrained")
    rows = (("Pre-Norm", "Norm", "Sublayer"), ("Post-Norm", "Sublayer", "Add"))
    for ax, (title, first, second) in zip(axes, rows):
        ax.set(xlim=(0, 10), ylim=(0, 2))
        ax.axis("off")
        ax.text(.18, 1.82, title, fontweight="bold")
        box(ax, .8, .62, "x")
        for x, label in zip((2.85, 5, 7.15), (first, second, "Add" if title == "Pre-Norm" else "Norm")):
            box(ax, x, .62, label, edge=GREEN if label == "Norm" else BLUE,
                fill="#eaf6f1" if label == "Norm" else "white")
        box(ax, 9.1, .62, "y")
        for left, right in ((1.16, 2.2), (3.5, 4.33), (5.65, 6.5), (7.8, 8.73)):
            arrow(ax, left, .62, right, .62)
        add_x = 7.15 if title == "Pre-Norm" else 5
        ax.plot([.8, .8, add_x], [.89, 1.26, 1.26], color=GREEN, lw=1.3)
        arrow(ax, add_x, 1.26, add_x, .91, GREEN)
        ax.text((.8 + add_x) / 2, 1.34, "Identity branch", color=GREEN, ha="center")
    save(fig, "residual-norm-placement.svg")


def rotation_figure(q, k):
    fig, axes = plt.subplots(1, 2, figsize=(7.5, 3.1), layout="constrained")
    cases = ((rotate(q, .3), rotate(k, .7), "Rotate both by position"),
             (q, rotate(k, .4), "Subtract the query's rotation"))
    for ax, (q_vec, k_vec, title) in zip(axes, cases):
        ax.axhline(0, color="#d2dbe6", lw=1)
        ax.axvline(0, color="#d2dbe6", lw=1)
        for vec, color, label in ((q_vec, BLUE, "query"), (k_vec, GREEN, "key")):
            arrow(ax, 0, 0, *vec, color)
            ax.text(vec[0] + .12, vec[1] + .12, label, color=color, fontweight="bold")
        ax.set(xlim=(-.6, 4.1), ylim=(-.5, 2.9), aspect="equal", title=title)
        ax.set_xticks([])
        ax.set_yticks([])
        ax.spines[:].set_visible(False)
    save(fig, "rope-relative-rotation.svg")


def main():
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10,
                         "text.color": INK, "axes.titleweight": "bold",
                         "svg.hashsalt": "transformer-components"})
    embedding = np.array([[1., 0.], [1., 1.], [0., 1.]])
    x = embedding[[0, 2, 1]]
    v = x @ np.diag([2., 1.])
    mask = np.tril(np.ones((len(x), len(x)), dtype=bool))
    full_weights, full = attention(x, x, v)
    causal_weights, causal = attention(x, x, v, mask)
    t = np.exp(1 / np.sqrt(2))
    np.testing.assert_allclose(full_weights[1], [1 / (1 + 2*t), t / (1 + 2*t), t / (1 + 2*t)])
    np.testing.assert_allclose(full[1], [2*(1 + t) / (1 + 2*t), 2*t / (1 + 2*t)])
    np.testing.assert_allclose(causal_weights[1], [1 / (1 + t), t / (1 + t), 0])
    np.testing.assert_allclose(causal[1], [2 / (1 + t), t / (1 + t)])
    np.testing.assert_allclose(causal_weights.sum(axis=1), 1)
    np.testing.assert_array_equal(causal_weights[~mask], 0)

    q, k = np.array([1., 2.]), np.array([3., -1.])
    np.testing.assert_allclose(rotate(q, .3) @ rotate(k, .7), q @ rotate(k, .4))
    a = np.array([[1., 3.], [2., 5.], [4., 6.]])
    b = a.copy()
    b[1:] += 8
    batch = normalize(a, axis=0)
    assert not np.allclose(batch[0], normalize(b, axis=0)[0])
    np.testing.assert_allclose(normalize(a, axis=1)[0], normalize(b, axis=1)[0])
    np.testing.assert_allclose(normalize(a, axis=1, center=False)[0],
                               normalize(b, axis=1, center=False)[0])

    print(f"Query 1 unmasked: {full_weights[1].round(4)} -> {full[1].round(4)}")
    print(f"Query 1 causal:   {causal_weights[1].round(4)} -> {causal[1].round(4)}")
    print("First row, BatchNorm / LayerNorm / RMSNorm:",
          batch[0].round(4), normalize(a, 1)[0].round(4), normalize(a, 1, False)[0].round(4))
    embedding_figure()
    attention_figure(full_weights, causal_weights)
    rotation_figure(q, k)
    norm_figure()


if __name__ == "__main__":
    main()

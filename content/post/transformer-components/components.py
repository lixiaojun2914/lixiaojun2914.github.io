"""Check the Transformer component examples and reproduce their figures."""
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import numpy as np

ROOT = Path(__file__).resolve().parent
BLUE, GREEN, INK = "#315dba", "#117765", "#25354a"


def merge_pair(symbols, pair):
    merged = []
    i = 0
    while i < len(symbols):
        if symbols[i:i + 2] == pair:
            merged.append("".join(pair))
            i += 2
        else:
            merged.append(symbols[i])
            i += 1
    return tuple(merged)


def train_bpe(corpus, steps):
    words = Counter(tuple(word) for word in corpus.split())
    print("初始序列及词频", dict(words))
    rules = []
    for round_id in range(1, steps + 1):
        pairs = Counter()
        for word, count in words.items():
            for pair in zip(word, word[1:]):
                pairs[pair] += count
        if not pairs:
            break
        pair = min(pairs, key=lambda p: (-pairs[p], p))
        rules.append(pair)
        print(f"第 {round_id} 轮计数", dict(pairs))
        print(f"第 {round_id} 轮规则", pair, "→", "".join(pair))
        updated = Counter()
        for word, count in words.items():
            updated[merge_pair(word, pair)] += count
        words = updated
        print(f"第 {round_id} 轮后", dict(words))
    return rules


def tokenization_demo():
    corpus = "hmmm hmmm hmm"
    print("语料", corpus)
    rules = train_bpe(corpus, steps=2)
    assert rules == [("m", "m"), ("h", "mm")]
    assert merge_pair(tuple("hmmm"), rules[0]) == ("h", "mm", "m")
    vocab = {token: i for i, token in enumerate(("h", "m", "mm", "hmm"))}
    print("词表", vocab)
    text = "hmmmm h"
    symbols = [tuple(word) for word in text.split()]
    print("编码输入", text, symbols)
    for round_id, pair in enumerate(rules, 1):
        symbols = [merge_pair(word, pair) for word in symbols]
        print(f"编码第 {round_id} 步", symbols)
    tokens = [token for word in symbols for token in word]
    ids = [vocab[token] for token in tokens]  # shape: (T,)；Python 列表
    assert ids == [3, 2, 0]
    print("编号", ids)
    E = np.array([[1, 1], [2, 1], [0, 1], [1, 0]])  # shape: (4, 2)
    X = E[ids]  # shape: (3, 2)
    print("E =\n", E, sep="")
    print("X =\n", X, sep="")
    return text, tokens, ids, E, X


def softmax(scores):
    shifted = scores - scores.max(axis=-1, keepdims=True)
    unnormalized = np.exp(shifted)
    return unnormalized / unnormalized.sum(axis=-1, keepdims=True)


def attention(q, k, v, mask=None):
    scores = q @ k.T / np.sqrt(q.shape[-1])
    if mask is not None:
        scores = np.where(mask, scores, -np.inf)
    weights = softmax(scores)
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


def embedding_figure(text, tokens, ids, E, X):
    fig, ax = plt.subplots(figsize=(8.5, 3.6), layout="constrained")
    ax.set(xlim=(0, 12), ylim=(0, 5.5))
    ax.axis("off")
    box(ax, 1.55, 4.45, "Text\n" + text)
    box(ax, 5.95, 4.45, "Tokens\n" + " · ".join(tokens), fill="#edf3ff")
    box(ax, 10.45, 4.45, "Token IDs\n" + str(ids), fill="#edf3ff")
    for start, stop, label in ((2.58, 4.7, "BPE"), (7.22, 9.26, "Vocabulary lookup")):
        arrow(ax, start, 4.45, stop, 4.45)
        ax.text((start + stop) / 2, 4.62, label, ha="center", va="bottom", color=BLUE)

    ax.axhline(3.63, color="#d2dbe6", lw=1)
    colors = ("#dbe8ff", "#d8f1e8", "#ffe8cc")
    ax.text(2.55, 3.25, "Embedding table E", ha="center", fontweight="bold")
    ax.text(9.72, 3.25, "Input matrix X", ha="center", fontweight="bold")

    def row(left, y, tag, values, fill):
        ax.add_patch(Rectangle((left, y - .23), 3.65, .46, fc=fill, ec="#c6d1df", lw=.8))
        ax.text(left + .54, y, tag, ha="center", va="center")
        for i, value in enumerate(values):
            ax.text(left + 1.8 + .96 * i, y, str(value), ha="center", va="center")

    for index, values in enumerate(E):
        fill = colors[ids.index(index)] if index in ids else "#f2f5f8"
        row(.72, 2.75 - index * .58, f"E[{index}]", values, fill)
    for pos, (index, values) in enumerate(zip(ids, X)):
        row(7.9, 2.75 - pos * .58, f"E[{index}]", values, colors[pos])
    arrow(ax, 4.72, 2.15, 7.56, 2.15, GREEN)
    ax.text(6.14, 2.32, "Gather rows in ID order", ha="center", color=GREEN)
    save(fig, "embedding-lookup.svg")


def content_figure(weights):
    fig, ax = plt.subplots(figsize=(8.3, 3.0))
    ax.set(xlim=(0, 12), ylim=(0, 4.5))
    ax.axis("off")
    for x, label in ((1.1, "Query"), (3.5, "Keys"),
                     (6, "Weights"), (8.4, "Values")):
        ax.text(x, 4.14, label, ha="center", fontweight="bold")
    box(ax, 1.1, 2.2, "q = (0, 1)", fill="#edf3ff")
    for y, key, weight, value in zip((3.35, 2.2, 1.05),
                                     ("(1, 0)", "(0, 1)", "(1, 1)"),
                                     weights, ("(2, 0)", "(0, 1)", "(2, 1)")):
        box(ax, 3.5, y, key)
        box(ax, 6, y, f"{weight:.3f}")
        box(ax, 8.4, y, value, edge=GREEN)
        arrow(ax, 1.97, 2.2, 2.76, y)
        arrow(ax, 4.14, y, 5.37, y)
        arrow(ax, 6.64, y, 7.68, y)
        arrow(ax, 9.08, y, 10.0, 2.2, GREEN)
    box(ax, 10.87, 2.2, "Weighted sum", edge=GREEN, fill="#eaf6f1")
    ax.text(4.76, .45, "dot product, scale, softmax", ha="center", color=BLUE)
    ax.text(8.4, .45, "weight each value", ha="center", color=GREEN)
    save(fig, "attention-content.svg")


def heads_figure():
    fig, ax = plt.subplots(figsize=(8.3, 2.55))
    ax.set(xlim=(0, 12), ylim=(0, 4))
    ax.axis("off")
    box(ax, 1, 2, "Input X", fill="#edf3ff")
    for y, name, color in ((3.1, "Head 1", BLUE), (.9, "Head 2", GREEN)):
        box(ax, 3.4, y, name + "\nQ, K and V", edge=color)
        box(ax, 6, y, "Attention\n" + r"$T\times d_v$", edge=color)
        arrow(ax, 1.65, 2, 2.47, y, color)
        arrow(ax, 4.4, y, 5.15, y, color)
        arrow(ax, 6.77, y, 7.79, 2, color)
    box(ax, 8.62, 2, "Concatenate\n" + r"$T\times 2d_v$", fill="#edf3ff")
    arrow(ax, 9.52, 2, 10.05, 2)
    box(ax, 10.91, 2, "Project\n" + r"$T\times d_{\mathrm{model}}$", edge=GREEN)
    save(fig, "multi-head-attention.svg")


def cls_figure():
    fig, ax = plt.subplots(figsize=(8.2, 2.5))
    ax.set(xlim=(0, 12), ylim=(0, 3.4))
    ax.axis("off")
    for y, label in zip((2.7, 1.95, 1.2, .45), ("[CLS]", "Token 0", "Token 1", "Token 2")):
        box(ax, 1.25, y, label, edge=GREEN if y == 2.7 else BLUE)
        arrow(ax, 2.02, y, 4.02, 1.58, GREEN if y == 2.7 else BLUE)
    box(ax, 4.95, 1.58, "Bidirectional\nencoder", fill="#edf3ff")
    arrow(ax, 6.03, 1.58, 7.01, 1.58, GREEN)
    box(ax, 7.89, 1.58, "Final [CLS]\nrow", edge=GREEN, fill="#eaf6f1")
    arrow(ax, 8.84, 1.58, 9.83, 1.58, GREEN)
    box(ax, 10.69, 1.58, "Classifier", edge=GREEN)
    save(fig, "cls-readout.svg")


def statistics_figure(x):
    fig, axes = plt.subplots(1, 3, figsize=(8.2, 2.65), layout="constrained")
    items = (("BatchNorm", "center and scale", (-.49, -.49), .98, 2.98),
             ("LayerNorm", "center and scale", (-.49, -.49), 1.98, .98),
             ("RMSNorm", "scale by RMS", (-.49, -.49), 1.98, .98))
    for ax, (title, method, xy, width, height) in zip(axes, items):
        ax.imshow(x, cmap="Blues", vmin=0, vmax=13)
        ax.add_patch(Rectangle(xy, width, height, fill=False, edgecolor=GREEN, lw=2.1))
        for (i, j), value in np.ndenumerate(x):
            ax.text(j, i, f"{value:g}", ha="center", va="center", color=INK)
        ax.set(xticks=range(2), yticks=range(3), xlabel=method, title=title)
        ax.grid(False)
    save(fig, "normalization-axes.svg")


def gradient_figure():
    depth = np.arange(21)
    gap = np.linspace(0, 12, 200)
    probabilities = softmax(np.column_stack((gap, np.zeros_like(gap))))[:, 0]
    fig, ax = plt.subplots(figsize=(6.1, 2.5), layout="constrained")
    ax.plot(gap, probabilities, label="Winning probability", color=BLUE)
    ax.plot(gap, probabilities * (1 - probabilities), label="Local derivative", color=GREEN)
    ax.set(xlabel="Score gap", title="Softmax saturates as scores separate")
    ax.legend(frameon=False, fontsize=9)
    ax.grid(alpha=.26)
    save(fig, "softmax-saturation.svg")

    fig, ax = plt.subplots(figsize=(6.1, 2.5), layout="constrained")
    ax.semilogy(depth, .5**depth, label="Plain layers", color=BLUE)
    ax.semilogy(depth, .99**depth, label="Small residual updates", color=GREEN)
    ax.set(xlabel="Layers", ylabel="Gradient magnitude", title="Gradient products across layers")
    ax.legend(frameon=False, fontsize=9)
    ax.grid(alpha=.26)
    save(fig, "residual-gradients.svg")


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
    text, tokens, ids, embedding, x = tokenization_demo()  # E: (4, 2), X: (3, 2)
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
    p = softmax(np.array([[1., 0.], [8., 0.]]))[:, 0]
    np.testing.assert_allclose(p * (1 - p), [.19661193, .00033524], rtol=2e-5)

    q, k = np.array([1., 2.]), np.array([3., -1.])
    np.testing.assert_allclose(rotate(q, .3) @ rotate(k, .7), q @ rotate(k, .4))
    first_axis = np.array([1., 0.])
    for left, right in ((1, 2), (3, 4)):
        dot = rotate(first_axis, left * np.pi / 4) @ rotate(first_axis, right * np.pi / 4)
        np.testing.assert_allclose(dot, np.sqrt(2) / 2)
    np.testing.assert_allclose(.5**20, 9.5367431640625e-7)
    np.testing.assert_allclose(.99**20, .8179069375972308)
    a = np.array([[1., 3.], [2., 5.], [4., 6.]])
    b = a.copy()
    b[1:] += 8
    batch = normalize(a, axis=0)
    assert not np.allclose(batch[0], normalize(b, axis=0)[0])
    np.testing.assert_allclose(normalize(a, axis=1)[0], normalize(b, axis=1)[0])
    np.testing.assert_allclose(normalize(a, axis=1, center=False)[0],
                               normalize(b, axis=1, center=False)[0])
    np.testing.assert_allclose(normalize(a + 2, 1), normalize(a, 1))
    assert not np.allclose(normalize(a + 2, 1, False), normalize(a, 1, False))

    print(f"Query 1 unmasked: {full_weights[1].round(4)} -> {full[1].round(4)}")
    print(f"Query 1 causal:   {causal_weights[1].round(4)} -> {causal[1].round(4)}")
    print("First row, BatchNorm / LayerNorm / RMSNorm:",
          batch[0].round(4), normalize(a, 1)[0].round(4), normalize(a, 1, False)[0].round(4))
    embedding_figure(text, tokens, ids, embedding, x)
    content_figure(full_weights[1])
    heads_figure()
    attention_figure(full_weights, causal_weights)
    rotation_figure(q, k)
    cls_figure()
    statistics_figure(a)
    gradient_figure()
    norm_figure()


if __name__ == "__main__":
    main()

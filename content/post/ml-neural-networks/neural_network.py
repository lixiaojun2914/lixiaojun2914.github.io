"""Train two XOR models and generate the figures on a CPU."""
from math import erf
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent
X = np.array([[0., 0.], [0., 1.], [1., 0.], [1., 1.]])
Y = np.array([[0.], [1.], [1.], [0.]])
BLUE, GREEN, GRAY = "#315dba", "#117765", "#65768b"


def sigmoid(z):
    return np.exp(-np.logaddexp(0, -z))


def forward(x, params, nonlinear):
    w1, b1, w2, b2 = params
    z1 = x @ w1.T + b1
    h = np.maximum(z1, 0) if nonlinear else z1
    z2 = h @ w2.T + b2
    return z1, h, z2, sigmoid(z2)


def loss(z, y):
    signed = np.where(y == 1, -z, z)
    return np.logaddexp(0, signed).mean()


def sigmoid_bce_backward(p, y):
    return (p - y) / len(y)


def affine_backward(grad_z, a, w):
    grad_a = grad_z @ w
    grad_w = grad_z.T @ a
    grad_b = grad_z.sum(axis=0)
    return grad_a, grad_w, grad_b


def relu_backward(grad_h, z):
    return grad_h * (z > 0)


def gradients(x, y, params, nonlinear):
    w1, _, w2, _ = params
    z1, h, _, p = forward(x, params, nonlinear)

    g2 = sigmoid_bce_backward(p, y)
    grad_h, dw2, db2 = affine_backward(g2, h, w2)
    g1 = relu_backward(grad_h, z1) if nonlinear else grad_h
    _, dw1, db1 = affine_backward(g1, x, w1)
    return dw1, db1, dw2, db2


def init():
    rng = np.random.default_rng(42)
    return [rng.normal(0, 0.5, (4, 2)), np.full(4, 0.1),
            rng.normal(0, 0.5, (1, 4)), np.zeros(1)]


def check_gradients(params):
    analytic = gradients(X, Y, params, True)
    for param, expected in zip(params, analytic):
        numerical = np.empty_like(param)
        for index in np.ndindex(param.shape):
            old = param[index]
            param[index] = old + 1e-5
            _, _, logits, _ = forward(X, params, True)
            upper = loss(logits, Y)
            param[index] = old - 1e-5
            _, _, logits, _ = forward(X, params, True)
            lower = loss(logits, Y)
            param[index] = old
            numerical[index] = (upper - lower) / 2e-5
        np.testing.assert_allclose(numerical, expected, atol=1e-7, rtol=1e-5)


def train(nonlinear):
    params = init()
    rng = np.random.default_rng(7)
    _, _, logits, _ = forward(X, params, nonlinear)
    history = [loss(logits, Y)]
    for _ in range(3000):
        for i in rng.permutation(len(X)):
            grads = gradients(X[i:i+1], Y[i:i+1], params, nonlinear)
            for param, grad in zip(params, grads):
                param -= 0.05 * grad
        _, _, logits, _ = forward(X, params, nonlinear)
        history.append(loss(logits, Y))
    return params, np.array(history)


def save(fig, name):
    fig.savefig(ROOT / name, metadata={"Date": None})
    plt.close(fig)


def xor_points(ax):
    for k, (color, marker) in enumerate(((BLUE, "o"), (GREEN, "s"))):
        points = X[Y[:, 0] == k]
        ax.scatter(*points.T, c=color, marker=marker, edgecolors="white",
                   s=85, label=f"Class {k}", zorder=5)
    ax.set(xlabel=r"$x_1$", ylabel=r"$x_2$", xlim=(-0.25, 1.25),
           ylim=(-0.25, 1.25), xticks=[0, 1], yticks=[0, 1], aspect="equal")


def feature_figure():
    mapped = np.column_stack((X, X[:, 0] * X[:, 1]))
    np.testing.assert_array_equal(mapped @ [1, 1, -2] > 0.5, Y[:, 0])
    fig = plt.figure(figsize=(8, 3.6), layout="constrained")
    ax = fig.add_subplot(121)
    xor_points(ax)
    ax.set_title("XOR in input space")
    ax.legend(loc="upper center", frameon=False)
    ax = fig.add_subplot(122, projection="3d")
    a, b = np.meshgrid(np.linspace(-0.15, 1.15, 12), np.linspace(-0.15, 1.15, 12))
    ax.plot_surface(a, b, (a + b - 0.5) / 2, color=GRAY, alpha=0.24, shade=False)
    for k, (color, marker) in enumerate(((BLUE, "o"), (GREEN, "s"))):
        ax.scatter(*mapped[Y[:, 0] == k].T, c=color, marker=marker, s=65, depthshade=False)
    ax.set(xlabel=r"$u_1$", ylabel=r"$u_2$", zlabel=r"$u_3$", title="A separating plane",
           xticks=[0, 1], yticks=[0, 1], zticks=[0, 1])
    ax.view_init(elev=22, azim=-53)
    save(fig, "xor-feature-map.svg")


def training_figure(runs):
    fig, axes = plt.subplots(1, 3, figsize=(8, 3.2), layout="constrained")
    axis = np.linspace(-0.25, 1.25, 180)
    a, b = np.meshgrid(axis, axis)
    grid_points = np.column_stack((a.ravel(), b.ravel()))
    for ax, (name, nonlinear, params, history) in zip(axes[:2], runs):
        _, _, _, prob = forward(grid_points, params, nonlinear)
        prob = prob.reshape(a.shape)
        ax.contourf(a, b, prob, levels=[0, .5, 1], colors=["#dbe8fa", "#d9f0e9"])
        if prob.min() < .5 < prob.max():
            ax.contour(a, b, prob, levels=[.5], colors=[GRAY])
        xor_points(ax)
        ax.set_title(name)
        axes[2].plot(history, label=name, color=GREEN if nonlinear else GRAY)
    axes[2].set(title="Training loss", xlabel="Epoch", ylabel="Mean BCE", yscale="log")
    axes[2].legend(frameon=False, fontsize=8)
    save(fig, "xor-training.svg")


def activation_figure():
    x = np.linspace(-5, 5, 501)
    p = sigmoid(x)
    t = np.tanh(x)
    cdf = .5 * (1 + np.array([erf(v / np.sqrt(2)) for v in x]))
    density = np.exp(-x*x/2) / np.sqrt(2*np.pi)
    relu_grad = np.where(x == 0, np.nan, (x > 0).astype(float))
    functions = (
        ("Sigmoid", p, p*(1-p)), ("Tanh", t, 1-t*t),
        ("ReLU", np.maximum(x, 0), relu_grad),
        ("Leaky ReLU", np.maximum(x, .1*x), np.where(x == 0, np.nan, np.where(x > 0, 1, .1))),
        ("GELU", x*cdf, cdf + x*density),
        ("SiLU", x*p, p + x*p*(1-p)),
    )
    fig, axes = plt.subplots(2, 3, figsize=(8, 5.2), layout="constrained")
    for ax, (name, y, derivative) in zip(axes.flat, functions):
        ax.plot(x, y, color=BLUE, label="Function")
        ax.plot(x, derivative, color=GREEN, linestyle="--", label="Derivative")
        ax.set(title=name, xlabel="Input", xlim=(-5, 5))
    axes[0, 0].legend(frameon=False, fontsize=8)
    save(fig, "activation-curves.svg")


def normalize(x, axis, gamma=1., beta=0., eps=1e-5):
    mean = x.mean(axis=axis, keepdims=True)
    var = x.var(axis=axis, keepdims=True)
    return gamma * (x - mean) / np.sqrt(var + eps) + beta


def normalization_figure():
    x = np.array([[1., 3.], [2., 5.], [3., 7.]])
    other = x.copy()
    other[1:] = [[10, 10], [11, 11]]
    bn, ln = normalize(x, 0), normalize(x, 1)
    bn_other, ln_other = normalize(other, 0), normalize(other, 1)
    assert not np.allclose(bn[0], bn_other[0])
    np.testing.assert_allclose(ln[0], ln_other[0])
    print("BatchNorm first row:", bn[0], "->", bn_other[0])
    print("LayerNorm first row:", ln[0], "->", ln_other[0])
    fig, axes = plt.subplots(1, 3, figsize=(8, 3), layout="constrained")
    for ax, name, array in zip(axes, ("Input", "BatchNorm: by column", "LayerNorm: by row"),
                               (x, bn, ln)):
        color = "#eef4fa"
        ax.imshow(np.zeros_like(array), cmap=matplotlib.colors.ListedColormap([color]))
        ax.grid(False)
        for (i, j), value in np.ndenumerate(array):
            ax.text(j, i, f"{value:.2f}", ha="center", va="center")
        ax.set(title=name, xticks=[0, 1], xticklabels=["F1", "F2"],
               yticks=[0, 1, 2], yticklabels=["S1", "S2", "S3"])
    save(fig, "normalization-axes.svg")


def main():
    plt.style.use(ROOT / "blog-figures.mplstyle")
    plt.rcParams["svg.hashsalt"] = "ml-neural-networks"
    w = np.array([[2., -1.], [1., 3.]])
    b = np.array([4., -2.])
    np.testing.assert_array_equal(X @ w.T + b,
                                  np.column_stack((X, np.ones(len(X)))) @ np.column_stack((w, b)).T)
    check_gradients(init())
    runs = []
    for name, nonlinear in (("Affine only", False), ("With ReLU", True)):
        params, history = train(nonlinear)
        _, _, _, prob = forward(X, params, nonlinear)
        correct = (prob >= .5) == Y
        print(f"{name}: BCE={history[-1]:.6f}, correct={correct.sum()}/4, p={prob.ravel()}")
        assert bool(correct.all()) == nonlinear
        runs.append((name, nonlinear, params, history))
    feature_figure()
    training_figure(runs)
    activation_figure()
    normalization_figure()


if __name__ == "__main__":
    main()

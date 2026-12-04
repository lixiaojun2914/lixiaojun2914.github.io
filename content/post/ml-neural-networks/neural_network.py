"""Train two XOR models and generate the figures on a CPU."""
from math import erf
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent
X = np.array([[0., 0.], [0., 1.], [1., 0.], [1., 1.]])
Y = np.array([0, 1, 1, 0])
BLUE, GREEN, GRAY = "#315dba", "#117765", "#65768b"


def sigmoid(z):
    return np.exp(-np.logaddexp(0, -z))


class LogSoftmax:
    def __init__(self):
        self.p = None

    def forward(self, z):
        shifted = z - z.max(axis=1, keepdims=True)
        log_p = shifted - np.log(np.exp(shifted).sum(axis=1, keepdims=True))
        self.p = np.exp(log_p)
        return log_p

    def backward(self, dout):
        return dout - self.p * dout.sum(axis=1, keepdims=True)


class CrossEntropy:
    def __init__(self):
        self.log_p = None
        self.y = None

    def forward(self, log_p, y):
        self.log_p = log_p
        self.y = y
        return -log_p[np.arange(len(y)), y].mean()

    def backward(self):
        n = len(self.y)
        grad = np.zeros_like(self.log_p)
        grad[np.arange(n), self.y] = -1 / n
        return grad


class Affine:
    def __init__(self, w, b):
        self.w = w
        self.b = b
        self.x = None
        self.dw = None
        self.db = None

    def forward(self, x):
        self.x = x
        return x @ self.w.T + self.b

    def backward(self, dout):
        self.dw = dout.T @ self.x
        self.db = dout.sum(axis=0)
        return dout @ self.w


class ReLU:
    def __init__(self):
        self.mask = None

    def forward(self, x):
        self.mask = x > 0
        return np.maximum(0, x)

    def backward(self, dout):
        return dout * self.mask


class Network:
    def __init__(self, params, nonlinear=True):
        w1, b1, w2, b2 = params
        self.affine1 = Affine(w1, b1)
        self.affine2 = Affine(w2, b2)
        self.layers = [self.affine1]
        if nonlinear:
            self.layers.append(ReLU())
        self.layers.append(self.affine2)
        self.log_softmax = LogSoftmax()
        self.criterion = CrossEntropy()

    def forward(self, x):
        for layer in self.layers:
            x = layer.forward(x)
        return x

    def predict_proba(self, x):
        log_p = self.log_softmax.forward(self.forward(x))
        return np.exp(log_p)

    def loss(self, x, y):
        logits = self.forward(x)
        log_p = self.log_softmax.forward(logits)
        return self.criterion.forward(log_p, y)

    def gradients(self, x, y):
        self.loss(x, y)
        dout = self.criterion.backward()
        dout = self.log_softmax.backward(dout)
        for layer in reversed(self.layers):
            dout = layer.backward(dout)
        return self.affine1.dw, self.affine1.db, self.affine2.dw, self.affine2.db


def init():
    rng = np.random.default_rng(42)
    return [rng.normal(0, 0.5, (4, 2)), np.full(4, 0.1),
            rng.normal(0, 0.5, (2, 4)), np.zeros(2)]


def check_gradients(params):
    network = Network(params)
    analytic = network.gradients(X, Y)
    for param, expected in zip(params, analytic):
        numerical = np.empty_like(param)
        for index in np.ndindex(param.shape):
            old = param[index]
            param[index] = old + 1e-5
            upper = network.loss(X, Y)
            param[index] = old - 1e-5
            lower = network.loss(X, Y)
            param[index] = old
            numerical[index] = (upper - lower) / 2e-5
        np.testing.assert_allclose(numerical, expected, atol=1e-7, rtol=1e-5)


def train(nonlinear):
    params = init()
    rng = np.random.default_rng(7)
    network = Network(params, nonlinear)
    history = [network.loss(X, Y)]
    for _ in range(3000):
        for i in rng.permutation(len(X)):
            grads = network.gradients(X[i:i + 1], Y[i:i + 1])
            for param, grad in zip(params, grads):
                param -= 0.05 * grad
        history.append(network.loss(X, Y))
    return params, np.array(history)


def save(fig, name):
    fig.savefig(ROOT / name, metadata={"Date": None})
    plt.close(fig)


def xor_points(ax):
    for k, (color, marker) in enumerate(((BLUE, "o"), (GREEN, "s"))):
        points = X[Y == k]
        ax.scatter(*points.T, c=color, marker=marker, edgecolors="white",
                   s=85, label=f"Class {k}", zorder=5)
    ax.set(xlabel=r"$x_1$", ylabel=r"$x_2$", xlim=(-0.25, 1.25),
           ylim=(-0.25, 1.25), xticks=[0, 1], yticks=[0, 1], aspect="equal")


def feature_figure():
    mapped = np.column_stack((X, X[:, 0] * X[:, 1]))
    np.testing.assert_array_equal(mapped @ [1, 1, -2] > 0.5, Y)
    fig = plt.figure(figsize=(8, 3.6), layout="constrained")
    ax = fig.add_subplot(121)
    xor_points(ax)
    ax.set_title("XOR in input space")
    ax.legend(loc="upper center", frameon=False)
    ax = fig.add_subplot(122, projection="3d")
    a, b = np.meshgrid(np.linspace(-0.15, 1.15, 12), np.linspace(-0.15, 1.15, 12))
    ax.plot_surface(a, b, (a + b - 0.5) / 2, color=GRAY, alpha=0.24, shade=False)
    for k, (color, marker) in enumerate(((BLUE, "o"), (GREEN, "s"))):
        ax.scatter(*mapped[Y == k].T, c=color, marker=marker, s=65, depthshade=False)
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
        prob = Network(params, nonlinear).predict_proba(grid_points)[:, 1].reshape(a.shape)
        ax.contourf(a, b, prob, levels=[0, .5, 1], colors=["#dbe8fa", "#d9f0e9"])
        if prob.min() < .5 < prob.max():
            ax.contour(a, b, prob, levels=[.5], colors=[GRAY])
        xor_points(ax)
        ax.set_title(name)
        axes[2].plot(history, label=name, color=GREEN if nonlinear else GRAY)
    axes[2].set(title="Training loss", xlabel="Epoch", ylabel="Mean cross-entropy", yscale="log")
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
        prob = Network(params, nonlinear).predict_proba(X)
        correct = prob.argmax(axis=1) == Y
        print(f"{name}: CE={history[-1]:.6f}, correct={correct.sum()}/4, p(class 1)={prob[:, 1]}")
        assert bool(correct.all()) == nonlinear
        runs.append((name, nonlinear, params, history))
    feature_figure()
    training_figure(runs)
    activation_figure()
    normalization_figure()


if __name__ == "__main__":
    main()

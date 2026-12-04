"""Train two five-class models and generate the figures on a CPU."""
from math import erf
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
import numpy as np

ROOT = Path(__file__).resolve().parent
XOR_X = np.array([[0., 0.], [0., 1.], [1., 0.], [1., 1.]])
XOR_Y = np.array([0, 1, 1, 0])
WIDTHS = (2, 24, 16, 5)
BLUE, GREEN, GRAY = "#315dba", "#117765", "#65768b"
CLASS_COLORS = (BLUE, GREEN, "#ad671c", "#ad466c", "#6658a7")
CLASS_FILLS = ("#dbe8fa", "#d9f0e9", "#f8e6cd", "#f7dce7", "#eae3fa")


def sigmoid(z):
    return np.exp(-np.logaddexp(0, -z))


def softmax(x):
    shifted = x - np.max(x, axis=-1, keepdims=True)
    exp_x = np.exp(shifted)
    return exp_x / np.sum(exp_x, axis=-1, keepdims=True)


def cross_entropy_error(x, y):
    shifted = x - np.max(x, axis=1, keepdims=True)
    true_class = np.argmax(y, axis=1)
    true_score = shifted[np.arange(y.shape[0]), true_class]
    return (np.logaddexp.reduce(shifted, axis=1) - true_score).mean()


def one_hot(y, class_num):
    return np.eye(class_num)[y]


class SoftmaxWithLoss:
    def __init__(self):
        self.loss = None
        self.p = None
        self.y = None

    def forward(self, x, y):
        self.y = y
        self.p = softmax(x)
        self.loss = cross_entropy_error(x, y)
        return self.loss

    def backward(self, dout=1):
        batch_size = self.y.shape[0]
        return dout * (self.p - self.y) / batch_size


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
        self.affine_layers = [Affine(w, b) for w, b in zip(params[::2], params[1::2])]
        self.layers = []
        for layer in self.affine_layers[:-1]:
            self.layers.append(layer)
            if nonlinear:
                self.layers.append(ReLU())
        self.layers.append(self.affine_layers[-1])
        self.last_layer = SoftmaxWithLoss()

    def forward(self, x):
        for layer in self.layers:
            x = layer.forward(x)
        return x

    def predict_proba(self, x):
        return softmax(self.forward(x))

    def loss(self, x, y):
        return self.last_layer.forward(self.forward(x), y)

    def gradients(self, x, y):
        self.loss(x, y)
        dout = self.last_layer.backward()
        for layer in reversed(self.layers):
            dout = layer.backward(dout)
        grads = []
        for layer in self.affine_layers:
            grads.extend((layer.dw, layer.db))
        return grads


def init():
    rng = np.random.default_rng(42)
    params = []
    for fan_in, fan_out in zip(WIDTHS, WIDTHS[1:]):
        w = rng.normal(0, np.sqrt(2 / fan_in), (fan_out, fan_in))
        params.extend((w, np.zeros(fan_out)))
    return params


def check_gradients(params, x, y):
    network = Network(params)
    analytic = network.gradients(x, y)
    for param, expected in zip(params, analytic):
        numerical = np.empty_like(param)
        for index in np.ndindex(param.shape):
            old = param[index]
            param[index] = old + 1e-5
            upper = network.loss(x, y)
            param[index] = old - 1e-5
            lower = network.loss(x, y)
            param[index] = old
            numerical[index] = (upper - lower) / 2e-5
        np.testing.assert_allclose(numerical, expected, atol=1e-7, rtol=1e-5)


def ring_data(offset):
    radii = np.array([0.25, 0.65, 1.05, 1.45, 1.85])
    angles = 2 * np.pi * (np.arange(24) + offset) / 24
    directions = np.column_stack((np.cos(angles), np.sin(angles)))
    x = (radii[:, None, None] * directions).reshape(-1, 2)
    labels = np.repeat(np.arange(len(radii)), len(angles))
    return x, labels


def train(x, y, nonlinear):
    params = init()
    rng = np.random.default_rng(7)
    network = Network(params, nonlinear)
    history = [network.loss(x, y)]
    for _ in range(800):
        order = rng.permutation(len(x))
        for start in range(0, len(x), 16):
            batch = order[start:start + 16]
            grads = network.gradients(x[batch], y[batch])
            for param, grad in zip(params, grads):
                param -= 0.05 * grad
        history.append(network.loss(x, y))
    return params, np.array(history)


def save(fig, name):
    fig.savefig(ROOT / name, metadata={"Date": None})
    plt.close(fig)


def xor_points(ax):
    for k, (color, marker) in enumerate(((BLUE, "o"), (GREEN, "s"))):
        points = XOR_X[XOR_Y == k]
        ax.scatter(*points.T, c=color, marker=marker, edgecolors="white",
                   s=85, label=f"Class {k}", zorder=5)
    ax.set(xlabel=r"$x_1$", ylabel=r"$x_2$", xlim=(-0.25, 1.25),
           ylim=(-0.25, 1.25), xticks=[0, 1], yticks=[0, 1], aspect="equal")


def feature_figure():
    mapped = np.column_stack((XOR_X, XOR_X[:, 0] * XOR_X[:, 1]))
    np.testing.assert_array_equal(mapped @ [1, 1, -2] > 0.5, XOR_Y)
    fig = plt.figure(figsize=(8, 3.6), layout="constrained")
    ax = fig.add_subplot(121)
    xor_points(ax)
    ax.set_title("XOR in input space")
    ax.legend(loc="upper center", frameon=False)
    ax = fig.add_subplot(122, projection="3d")
    a, b = np.meshgrid(np.linspace(-0.15, 1.15, 12), np.linspace(-0.15, 1.15, 12))
    ax.plot_surface(a, b, (a + b - 0.5) / 2, color=GRAY, alpha=0.24, shade=False)
    for k, (color, marker) in enumerate(((BLUE, "o"), (GREEN, "s"))):
        ax.scatter(*mapped[XOR_Y == k].T, c=color, marker=marker, s=65, depthshade=False)
    ax.set(xlabel=r"$u_1$", ylabel=r"$u_2$", zlabel=r"$u_3$", title="A separating plane",
           xticks=[0, 1], yticks=[0, 1], zticks=[0, 1])
    ax.view_init(elev=22, azim=-53)
    save(fig, "xor-feature-map.svg")


def training_figure(runs, x_test, y_test):
    fig, axes = plt.subplots(1, 3, figsize=(9.6, 3.7), layout="constrained")
    axis = np.linspace(-2.1, 2.1, 240)
    a, b = np.meshgrid(axis, axis)
    grid_points = np.column_stack((a.ravel(), b.ravel()))
    for ax, (name, nonlinear, params, history) in zip(axes[:2], runs):
        logits = Network(params, nonlinear).forward(grid_points)
        classes = logits.argmax(axis=1).reshape(a.shape)
        ax.pcolormesh(a, b, classes, cmap=ListedColormap(CLASS_FILLS), vmin=0,
                      vmax=len(CLASS_FILLS) - 1, shading="nearest", rasterized=True)
        for k, color in enumerate(CLASS_COLORS):
            points = x_test[y_test == k]
            ax.scatter(*points.T, s=13, color=color, edgecolors="white",
                       linewidths=0.45, label=f"Class {k}")
        ax.set(title=name, xlabel=r"$x_1$", ylabel=r"$x_2$", aspect="equal",
               xlim=(-2.1, 2.1), ylim=(-2.1, 2.1))
        axes[2].plot(history, label=name, color=GREEN if nonlinear else GRAY)
    axes[2].set(title="Training loss", xlabel="Epoch", ylabel="Mean cross-entropy", yscale="log")
    axes[2].legend(frameon=False, fontsize=8)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside lower center", ncols=5, frameon=False)
    save(fig, "five-class-training.svg")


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
    np.testing.assert_array_equal(XOR_X @ w.T + b,
                                  np.column_stack((XOR_X, np.ones(len(XOR_X)))) @ np.column_stack((w, b)).T)
    x_train, train_classes = ring_data(0)
    x_test, test_classes = ring_data(0.5)
    y_train = one_hot(train_classes, WIDTHS[-1])
    y_test = one_hot(test_classes, WIDTHS[-1])
    check_gradients(init(), x_train[::24], y_train[::24])
    runs = []
    for name, nonlinear in (("Affine only", False), ("With ReLU", True)):
        params, history = train(x_train, y_train, nonlinear)
        network = Network(params, nonlinear)
        train_correct = (network.forward(x_train).argmax(axis=1) == train_classes).sum()
        test_correct = (network.forward(x_test).argmax(axis=1) == test_classes).sum()
        test_loss = network.loss(x_test, y_test)
        print(f"{name}: train CE={history[-1]:.6f}, train correct={train_correct}/{len(x_train)}, "
              f"test CE={test_loss:.6f}, test correct={test_correct}/{len(x_test)}")
        runs.append((name, nonlinear, params, history))
    feature_figure()
    training_figure(runs, x_test, test_classes)
    activation_figure()
    normalization_figure()


if __name__ == "__main__":
    main()

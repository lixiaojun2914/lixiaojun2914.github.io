"""Reproduce the loss comparisons in the article on CPU."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
import torch.nn.functional as F


def residual_losses() -> None:
    residual = np.linspace(-4, 4, 401)
    delta = 2
    huber = np.where(abs(residual) <= delta, residual**2 / 2, delta * (abs(residual) - delta / 2))
    prediction = torch.from_numpy(residual).requires_grad_()
    expected = F.huber_loss(
        prediction, torch.zeros_like(prediction), reduction="none", delta=delta
    )
    huber_gradient = np.clip(residual, -delta, delta)
    (expected_gradient,) = torch.autograd.grad(expected.sum(), prediction)
    np.testing.assert_allclose(huber, expected.detach().numpy())
    np.testing.assert_allclose(huber_gradient, expected_gradient.numpy())

    fig, (loss_ax, grad_ax) = plt.subplots(1, 2, figsize=(8, 3.5), layout="constrained")
    for label, color, style, loss, gradient in (
        ("Squared", "#315dba", "--", residual**2, 2 * residual),
        ("Absolute", "#a45022", ":", abs(residual),
         np.where(residual == 0, np.nan, np.sign(residual))),
        ("Huber", "#117765", "-", huber, huber_gradient),
    ):
        loss_ax.plot(residual, loss, color=color, linestyle=style, label=label)
        grad_ax.plot(residual, gradient, color=color, linestyle=style)

    for threshold in (-delta, delta):
        grad_ax.axvline(threshold, color="#a0aebe", linewidth=0.9, zorder=0)
        grad_ax.scatter(threshold, threshold, color="#117765", s=28, zorder=4)
    for slope in (-1, 1):
        grad_ax.scatter(0, slope, facecolor="white", edgecolor="#a45022",
                        linewidth=1.4, s=28, zorder=4)
    grad_ax.set_yticks([-8, -4, -2, -1, 0, 1, 2, 4, 8])
    loss_ax.legend(loc="upper center", frameon=False, ncols=3, fontsize=8)
    loss_ax.set(title="Per-sample loss", ylabel=r"$L(e)$", ylim=(-0.3, 19.3))
    grad_ax.set(title="Derivative with respect to error", ylabel=r"$dL/de$",
                ylim=(-8.5, 8.5))
    for ax in (loss_ax, grad_ax):
        ax.set(xlabel=r"Prediction error $e$", xlim=(-4.2, 4.2), xticks=[-4, -2, 0, 2, 4])
    fig.savefig(Path(__file__).with_name("residual-losses.svg"), metadata={"Date": None})
    plt.close(fig)


def regression_comparison() -> None:
    x = torch.tensor([0., 1., 2.], dtype=torch.float64)
    y = torch.tensor([10., 12., 23.], dtype=x.dtype)
    intercepts = torch.linspace(8, 16, 801, dtype=x.dtype)
    predictions = 2 * x[None, :] + intercepts[:, None]
    error = predictions - y
    curves = (
        error.square().mean(dim=1),
        error.abs().mean(dim=1),
        F.huber_loss(predictions, y.expand_as(predictions), delta=2, reduction="none")
        .mean(dim=1),
    )
    given_line = torch.where(intercepts == 10)[0].item()
    np.testing.assert_allclose([loss[given_line] for loss in curves], [27, 3, 16 / 3])
    print("Candidate y = 2x + 10: MSE=27, MAE=3, Huber=16/3")

    fig = plt.figure(figsize=(8, 4.5), layout="constrained")
    grid = fig.add_gridspec(3, 2, width_ratios=(1.15, 1))
    fit = fig.add_subplot(grid[:, 0])
    fit.scatter(x, y, label="Data", color="#26354a", s=40, zorder=4)
    dense_x = np.linspace(-0.05, 2.05, 80)
    methods = (
        ("MSE", 13, "#315dba", "-"),
        ("MAE", 10, "#a45022", "--"),
        ("Huber", 11, "#117765", "-."),
    )
    for row, ((name, expected, color, style), losses) in enumerate(zip(methods, curves)):
        minimum = losses.argmin().item()
        best = intercepts[minimum].item()
        np.testing.assert_allclose(best, expected)
        fit.plot(dense_x, 2 * dense_x + best, label=f"{name}: b = {best:g}",
                 color=color, linestyle=style)
        ax = fig.add_subplot(grid[row, 1])
        ax.plot(intercepts, losses, color=color)
        ax.scatter(best, losses[minimum], color=color, s=32, zorder=3)
        ax.set(title=f"{name} · minimum at {best:g}", ylabel="Loss",
               xticks=[8, 10, 12, 14, 16])
        if row == 2:
            ax.set_xlabel("Intercept b")
        print(f"{name}: y_hat = 2x + {best:g}")
    fit.set(title="Fits with slope fixed at 2", xlabel="Input x", ylabel="Target y")
    fit.legend(loc="upper left", fontsize=8)
    fig.savefig(Path(__file__).with_name("regression-comparison.svg"), metadata={"Date": None})
    plt.close(fig)


def classification_losses() -> None:
    # Each row stores (P(class 0), P(class 1)) for four samples.
    class_probs = torch.tensor([
        [[0.20, 0.80], [0.80, 0.20], [0.20, 0.80], [0.49, 0.51]],
        [[0.01, 0.99], [0.99, 0.01], [0.01, 0.99], [0.01, 0.99]],
    ], dtype=torch.float64)
    labels = torch.tensor([1, 0, 1, 0]).expand(class_probs.shape[:2])
    true_class_prob = class_probs.gather(-1, labels.unsqueeze(-1)).squeeze(-1)
    positive_prob = class_probs[..., 1]
    labels = labels.to(positive_prob.dtype)
    logits = torch.logit(positive_prob)
    losses = F.binary_cross_entropy_with_logits(logits, labels, reduction="none")
    accuracy = ((logits >= 0) == labels).to(logits.dtype).mean(dim=1)
    torch.testing.assert_close(losses, -true_class_prob.log())
    torch.testing.assert_close(accuracy, torch.full_like(accuracy, 0.75))
    fig, ax = plt.subplots(figsize=(7, 3.3), layout="constrained")
    samples = np.arange(1, 5)
    for row, (model, color, offset) in enumerate((
        ("A", "#315dba", -0.18), ("B", "#117765", 0.18)
    )):
        mean_loss = losses[row].mean()
        bars = ax.bar(samples + offset, losses[row], width=0.34, color=color,
                      label=f"{model} · mean {mean_loss:.3f}")
        ax.bar_label(bars, fmt="%.3f", padding=3, fontsize=8)
        print(f"Classifier {model}: accuracy={accuracy[row]:.0%}, BCE={mean_loss:.3f}")
    ax.set(xticks=samples, xlabel="Sample", ylabel="Binary cross-entropy", ylim=(0, 5.4))
    ax.legend(frameon=False)
    fig.savefig(Path(__file__).with_name("classification-comparison.svg"), metadata={"Date": None})
    plt.close(fig)

    correct_probabilities = torch.tensor([0.8, 0.2, 0.1], dtype=torch.float64)
    others = (1 - correct_probabilities) / 2
    token_logits = torch.column_stack((correct_probabilities, others, others)).log()
    all_targets = torch.tensor([0, 0, 0])
    masked_targets = torch.tensor([-100, 0, 0])
    all_loss = F.cross_entropy(token_logits, all_targets)
    masked_loss = F.cross_entropy(token_logits, masked_targets, ignore_index=-100)
    torch.testing.assert_close(all_loss, -correct_probabilities.log().mean())
    torch.testing.assert_close(masked_loss, -correct_probabilities[1:].log().mean())
    print(f"Token CE: all={all_loss:.3f}, masked={masked_loss:.3f}")
    token_losses = F.cross_entropy(token_logits, all_targets, reduction="none")
    print("Per-token CE:", ", ".join(f"{x:.3f}" for x in token_losses))


def distribution_comparison() -> None:
    target = np.array([0.8, 0.2])
    prediction = np.array([0.5, 0.5])
    cross_entropy = -target @ np.log(prediction)
    entropy = -target @ np.log(target)
    forward_kl = target @ np.log(target / prediction)
    reverse_kl = prediction @ np.log(prediction / target)
    np.testing.assert_allclose(cross_entropy - entropy, forward_kl)
    print(f"CE={cross_entropy:.4f}, H={entropy:.4f}, KL={forward_kl:.4f}, "
          f"reverse KL={reverse_kl:.4f}")

def distribution_transport() -> None:
    positions = np.array([10, 11, 13])
    target = np.array([1.0, 0.0, 0.0])
    fig, axes = plt.subplots(2, 2, figsize=(8, 4.4), layout="constrained")

    def kl(first, second):
        support = first > 0
        if np.any(second[support] == 0):
            return np.inf
        return first[support] @ np.log(first[support] / second[support])

    for row, retained in enumerate((0.5, 0.0)):
        for col, destination in enumerate((1, 2)):
            prediction = np.zeros_like(target)
            prediction[0] = retained
            prediction[destination] = 1 - retained
            mixture = (target + prediction) / 2
            forward_kl = kl(target, prediction)
            js = (kl(target, mixture) + kl(prediction, mixture)) / 2
            # In one dimension, W1 integrates the absolute difference of the CDFs.
            cdf_gap = np.abs(np.cumsum(target - prediction)[:-1])
            wasserstein = cdf_gap @ np.diff(positions)
            endpoint = positions[destination]
            distance = endpoint - positions[0]
            np.testing.assert_allclose(wasserstein, (1 - retained) * distance)
            print(f"Retained={retained:g}, destination={endpoint} ms: "
                  f"KL={forward_kl:.4f}, JS={js:.4f}, W1={wasserstein:g}")

            ax = axes[row, col]
            ax.stem(positions, target, linefmt="#315dba", markerfmt="o",
                    basefmt=" ", label="Target")
            ax.stem(positions + 0.10, prediction, linefmt="#117765", markerfmt="D",
                    basefmt=" ", label="Prediction")
            ax.annotate("", (endpoint, -0.20), (positions[0], -0.20),
                        arrowprops={"arrowstyle": "->", "color": "#435369", "lw": 1.7})
            ax.text((positions[0] + endpoint) / 2, -0.37, f"Move {1-retained:g} · cost {wasserstein:g}",
                    ha="center", fontsize=8)
            ax.set(xlim=(9.45, 13.6), ylim=(-0.49, 1.18),
                   xticks=[10, 11, 12, 13], yticks=[0, 0.5, 1],
                   title=f"Retain {retained:g} at 10 · move rest to {endpoint}")
    axes[0, 0].legend(loc="upper right", frameon=False, fontsize=8)
    for ax in axes[:, 0]:
        ax.set_ylabel("Probability mass")
    for ax in axes[-1]:
        ax.set_xlabel("Request latency (ms)")
    fig.savefig(Path(__file__).with_name("distribution-transport.svg"), metadata={"Date": None})
    plt.close(fig)


def preference_and_regularization() -> None:
    policy_gaps = torch.tensor([0.5, 1.5], dtype=torch.float64)
    reference_gap = 0.5
    beta = 1.0
    losses = -F.logsigmoid(beta * (policy_gaps - reference_gap))
    torch.testing.assert_close(losses[0], torch.tensor(np.log(2)))
    assert losses[1] < losses[0]
    print("DPO at relative gaps 0 and 1:", ", ".join(f"{x:.3f}" for x in losses))

    weights = torch.tensor([1.0, 2.0], requires_grad=True)
    objective = (weights - 2).square() / 2 + weights.square() / 2
    objective.sum().backward()
    torch.testing.assert_close(weights.grad, torch.tensor([0.0, 2.0]))
    print(f"L2 objective: J(1)={objective[0]:.3f}, J(2)={objective[1]:.3f}")


if __name__ == "__main__":
    plt.style.use(Path(__file__).with_name("blog-figures.mplstyle"))
    residual_losses()
    regression_comparison()
    classification_losses()
    distribution_comparison()
    distribution_transport()
    preference_and_regularization()

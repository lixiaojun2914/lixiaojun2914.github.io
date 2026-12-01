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
    huber = np.where(abs(residual) <= 1, residual**2 / 2, abs(residual) - 0.5)
    prediction = torch.from_numpy(residual)
    expected = F.huber_loss(
        prediction, torch.zeros_like(prediction), reduction="none", delta=1
    )
    np.testing.assert_allclose(huber, expected.numpy())

    fig, (loss_ax, grad_ax) = plt.subplots(1, 2, figsize=(8, 3.3), layout="constrained")
    for label, color, style, loss, gradient in (
        ("Half squared", "#315dba", "-", residual**2 / 2, residual),
        ("Absolute", "#a45022", ":", abs(residual),
         np.where(residual == 0, np.nan, np.sign(residual))),
        ("Huber", "#117765", "--", huber, np.clip(residual, -1, 1)),
    ):
        loss_ax.plot(residual, loss, color=color, linestyle=style)
        grad_ax.plot(residual, gradient, color=color, linestyle=style)
        loss_ax.annotate(label, (4, loss[-1]), xytext=(5, 0), textcoords="offset points",
                         color=color, va="center", fontsize=8, fontweight="bold")
    for threshold in (-1, 1):
        grad_ax.axvline(threshold, color="#a0aebe", linewidth=0.9, zorder=0)
    grad_ax.annotate(r"$-\delta$", (-1, 1.65), ha="center", color="#435369")
    grad_ax.annotate(r"$\delta$", (1, 1.65), ha="center", color="#435369")
    loss_ax.set(title="Loss", xlabel="Residual", xlim=(-4.2, 6.1), ylim=(-0.2, 8.7))
    grad_ax.set(title="Derivative", xlabel="Residual", xlim=(-4.2, 4.2))
    fig.savefig(Path(__file__).with_name("residual-losses.svg"), metadata={"Date": None})
    plt.close(fig)
    examples = torch.tensor([0.5, 4.0])
    losses = F.huber_loss(examples, torch.zeros_like(examples), reduction="none")
    print("Huber at residuals 0.5 and 4:", ", ".join(f"{x:.3f}" for x in losses))


def regression_comparison() -> None:
    predictions = torch.linspace(-1, 5, 601, dtype=torch.float64)
    observations = torch.tensor([[0, 0, 0], [0, 0, 9]], dtype=torch.float64)
    residual = predictions[None, :, None] - observations[:, None, :]
    curves = (
        residual.square().mean(dim=-1),
        residual.abs().mean(dim=-1),
        F.huber_loss(residual, torch.zeros_like(residual), delta=2, reduction="none")
        .mean(dim=-1),
    )
    fig, axes = plt.subplots(1, 3, figsize=(8, 3.2), layout="constrained")
    for ax, name, losses, expected in zip(
        axes, ("MSE", "MAE", r"Huber ($\delta=2$)"), curves, (3, 0, 1)
    ):
        minima = losses.argmin(dim=1)
        best = predictions[minima]
        torch.testing.assert_close(best, torch.tensor([0., expected], dtype=best.dtype))
        for row, (label, color, style) in enumerate((
            ("Before", "#66758a", "--"),
            ("After", "#315dba", "-"),
        )):
            ax.plot(predictions, losses[row], label=label, color=color, linestyle=style)
            ax.scatter(best[row], losses[row, minima[row]], color=color, s=32, zorder=3)
        ax.set(title=f"{name} · after: c = {expected}", xlabel="Constant prediction c")
        print(f"{name}: before={best[0]:.0f}, after={best[1]:.0f}")
    axes[0].set_ylabel("Mean loss (scale varies by panel)")
    axes[-1].legend(loc="upper left", fontsize=8)
    fig.savefig(Path(__file__).with_name("regression-comparison.svg"), metadata={"Date": None})
    plt.close(fig)


def classification_losses() -> None:
    true_class_prob = torch.tensor(
        [[0.8, 0.8, 0.8, 0.49], [0.99, 0.99, 0.99, 0.01]], dtype=torch.float64
    )
    labels = torch.tensor([1., 0., 1., 0.], dtype=torch.float64).expand_as(true_class_prob)
    positive_prob = torch.where(labels == 1, true_class_prob, 1 - true_class_prob)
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
    positions = np.array([0, 1, 3])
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
            distance = positions[destination]
            np.testing.assert_allclose(wasserstein, (1 - retained) * distance)
            print(f"Retained={retained:g}, destination={distance}: "
                  f"KL={forward_kl:.4f}, JS={js:.4f}, W1={wasserstein:g}")

            ax = axes[row, col]
            ax.stem(positions, target, linefmt="#315dba", markerfmt="o",
                    basefmt=" ", label="Target")
            ax.stem(positions + 0.10, prediction, linefmt="#117765", markerfmt="D",
                    basefmt=" ", label="Prediction")
            ax.annotate("", (distance, -0.20), (0, -0.20),
                        arrowprops={"arrowstyle": "->", "color": "#435369", "lw": 1.7})
            ax.text(distance / 2, -0.37, f"Move {1-retained:g} · cost {wasserstein:g}",
                    ha="center", fontsize=8)
            ax.set(xlim=(-0.55, 3.6), ylim=(-0.49, 1.18),
                   xticks=[0, 1, 2, 3], yticks=[0, 0.5, 1],
                   title=f"Retain {retained:g} at 0 · move rest to {distance}")
    axes[0, 0].legend(loc="upper right", frameon=False, fontsize=8)
    for ax in axes[:, 0]:
        ax.set_ylabel("Probability mass")
    for ax in axes[-1]:
        ax.set_xlabel("Position")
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

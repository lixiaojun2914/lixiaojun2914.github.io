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


def classification_losses() -> None:
    probabilities = torch.tensor([0.9, 0.6, 0.1], dtype=torch.float64)
    logits = torch.logit(probabilities)
    targets = torch.ones_like(logits)
    losses = F.binary_cross_entropy_with_logits(logits, targets, reduction="none")
    torch.testing.assert_close(losses, -probabilities.log())
    print("BCE for p=0.9, 0.6, 0.1:", ", ".join(f"{x:.3f}" for x in losses))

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

    positions = np.array([0, 1, 3])
    target = np.array([1.0, 0.0, 0.0])
    for destination in (1, 2):
        prediction = np.zeros_like(target)
        prediction[destination] = 1.0
        mixture = (target + prediction) / 2
        kl = -np.log(prediction[0]) if prediction[0] > 0 else np.inf
        js = -(np.log(mixture[0]) + np.log(mixture[destination])) / 2
        # On the real line W1 is the integral of the absolute CDF difference.
        cdf_gap = np.abs(np.cumsum(target - prediction)[:-1])
        wasserstein = cdf_gap @ np.diff(positions)
        np.testing.assert_allclose([js, wasserstein], [np.log(2), positions[destination]])
        print(f"Point mass at {positions[destination]}: "
              f"KL={kl}, JS={js:.4f}, W1={wasserstein:.0f}")


def distribution_transport() -> None:
    """Show the two point-mass comparisons on an identical spatial scale."""
    fig, axes = plt.subplots(2, 1, figsize=(8, 4.2), layout="constrained")
    for ax, destination in zip(axes, (1, 3)):
        ax.axhline(0, color="#a0aebe", linewidth=1, zorder=0)
        ax.scatter([0], [0], s=95, color="#315dba", zorder=3)
        ax.scatter([destination], [0], s=95, marker="D", color="#117765", zorder=3)
        ax.annotate("Target: mass = 1", (0, 0), xytext=(0, 13),
                    textcoords="offset points", ha="center", color="#315dba", fontsize=9)
        ax.annotate("Prediction: mass = 1", (destination, 0), xytext=(0, 13),
                    textcoords="offset points", ha="center", color="#117765", fontsize=9)
        ax.annotate("", (destination, -0.31), (0, -0.31),
                    arrowprops=dict(arrowstyle="->", color="#435369", lw=2))
        ax.text(destination / 2, -0.52, f"Transport cost = {destination}",
                ha="center", fontsize=9, color="#435369")
        ax.set(xlim=(-0.6, 3.6), ylim=(-0.72, 0.65), yticks=[], xticks=[0, 1, 2, 3],
               title=rf"$D_{{KL}}=\infty$     $D_{{JS}}=\log 2$     $W_1={destination}$")
        ax.grid(False)
        ax.spines["left"].set_visible(False)
    axes[-1].set_xlabel("Position (same scale in both panels)")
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
    classification_losses()
    distribution_comparison()
    distribution_transport()
    preference_and_regularization()

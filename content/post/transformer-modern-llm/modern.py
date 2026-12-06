"""Trace a pre-norm decoder block with a dense or a routed SwiGLU FFN."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import torch
from torch import nn

ROOT = Path(__file__).resolve().parent
WIDTH, HEADS, HIDDEN = 24, 3, 32
EXPERTS, TOP_K = 4, 2
BLUE, GREEN, INK = "#315dba", "#117765", "#25354a"


def rope(z):
    # z: batch, heads, positions, features within one head
    length, width = z.shape[-2:]
    frequency = 10_000 ** (-torch.arange(0, width, 2, device=z.device, dtype=z.dtype) / width)
    positions = torch.arange(length, device=z.device, dtype=z.dtype)
    angle = positions[:, None] * frequency
    cosine, sine = angle.cos(), angle.sin()
    even, odd = z[..., ::2], z[..., 1::2]
    return torch.stack((even * cosine - odd * sine, even * sine + odd * cosine), dim=-1).flatten(-2)


class RotaryAttention(nn.Module):
    def __init__(self):
        super().__init__()
        self.q_proj = nn.Linear(WIDTH, WIDTH, bias=False)
        self.k_proj = nn.Linear(WIDTH, WIDTH, bias=False)
        self.v_proj = nn.Linear(WIDTH, WIDTH, bias=False)
        self.out = nn.Linear(WIDTH, WIDTH, bias=False)

    def forward(self, x):
        batch, length, _ = x.shape
        shape = (batch, length, HEADS, WIDTH // HEADS)
        q = rope(self.q_proj(x).reshape(shape).transpose(1, 2))
        k = rope(self.k_proj(x).reshape(shape).transpose(1, 2))
        v = self.v_proj(x).reshape(shape).transpose(1, 2)
        attended = nn.functional.scaled_dot_product_attention(q, k, v, is_causal=True)
        return self.out(attended.transpose(1, 2).reshape(batch, length, WIDTH))


class SwiGLU(nn.Module):
    def __init__(self):
        super().__init__()
        self.gate = nn.Linear(WIDTH, HIDDEN, bias=False)
        self.up = nn.Linear(WIDTH, HIDDEN, bias=False)
        self.down = nn.Linear(HIDDEN, WIDTH, bias=False)

    def forward(self, x):
        return self.down(nn.functional.silu(self.gate(x)) * self.up(x))


def route(logits, top_k):
    selected_scores, selected_ids = logits.topk(top_k, dim=-1)
    return selected_ids, selected_scores.softmax(dim=-1)


class SparseMoE(nn.Module):
    def __init__(self):
        super().__init__()
        self.router = nn.Linear(WIDTH, EXPERTS, bias=False)
        self.experts = nn.ModuleList([SwiGLU() for _ in range(EXPERTS)])

    def forward(self, x):
        tokens = x.reshape(-1, WIDTH)  # (B*T, d)
        chosen, weights = route(self.router(tokens), TOP_K)  # each: (B*T, k)
        mixed = torch.zeros_like(tokens)  # (B*T, d)
        for i, expert in enumerate(self.experts):
            rows, slots = torch.where(chosen == i)  # each: (assignments to expert i,)
            if rows.numel():
                contribution = weights[rows, slots, None] * expert(tokens[rows])  # (assignments, d)
                mixed.index_add_(0, rows, contribution)
        return mixed.reshape_as(x)


class ModernBlock(nn.Module):
    def __init__(self, ffn):
        super().__init__()
        self.attention_norm = nn.RMSNorm(WIDTH, eps=1e-5)
        self.attention = RotaryAttention()
        self.ffn_norm = nn.RMSNorm(WIDTH, eps=1e-5)
        self.ffn = ffn

    def forward(self, x):
        x = x + self.attention(self.attention_norm(x))
        return x + self.ffn(self.ffn_norm(x))


def count_params(module):
    return sum(p.numel() for p in module.parameters())


def figures(chosen, load):
    plt.rcParams.update({"svg.hashsalt": "transformer-modern", "font.size": 10,
                         "text.color": INK, "axes.titleweight": "bold"})
    fig, axes = plt.subplots(2, 1, figsize=(8.4, 3.0), layout="constrained")
    stages = (("Attention", "Causal attention\nRoPE on Q and K"),
              ("Feed-forward", "SwiGLU or\nrouted experts"))
    for ax, (title, transform) in zip(axes, stages):
        ax.axis("off")
        ax.set(xlim=(0, 10), ylim=(0, 2))
        ax.text(.25, 1.73, title, fontweight="bold")
        for x, label in ((.75, "x"), (2.6, "RMSNorm"), (5, transform), (7.5, "Add"), (9.2, "y")):
            box(ax, x, .53, label, edge=GREEN if label == "RMSNorm" else BLUE)
        for a, b in ((1.03, 1.86), (3.34, 4.07), (6.03, 7.07), (7.92, 8.95)):
            arrow(ax, a, .53, b, .53)
        ax.plot([.75, .75, 7.5], [.78, 1.23, 1.23], color=GREEN, lw=1.3)
        arrow(ax, 7.5, 1.23, 7.5, .79, GREEN)
        ax.text(4.8, 1.34, "Residual path", ha="center", color=GREEN)
    save(fig, "modern-block.svg")

    fig, ax = plt.subplots(figsize=(8.2, 2.5), layout="constrained")
    ax.axis("off")
    ax.set(xlim=(0, 10), ylim=(0, 3))
    box(ax, .8, 1.5, "Input x")
    box(ax, 3.25, 2.27, "Gate projection\nthen SiLU")
    box(ax, 3.25, .72, "Up projection")
    box(ax, 5.9, 1.5, "Elementwise\nmultiply", edge=GREEN)
    box(ax, 8.65, 1.5, "Down projection")
    for points in ((1.38, 1.67, 2.23, 2.22), (1.38, 1.34, 2.23, .75),
                   (4.26, 2.25, 4.98, 1.72), (4.26, .73, 4.98, 1.28), (6.74, 1.5, 7.54, 1.5)):
        arrow(ax, *points)
    save(fig, "swiglu-branches.svg")

    fig, ax = plt.subplots(figsize=(8.4, 2.6), layout="constrained")
    ax.axis("off")
    ax.set(xlim=(0, 10), ylim=(0, 4))
    box(ax, 1, 2, "Router logits\nln(3), ln(2), ln(4), 0")
    box(ax, 3.55, 2, "Top-2\n+ softmax", edge=GREEN)
    for y, label in ((3.25, "Expert 2: (2, 4)"), (.75, "Expert 0: (1, 0)")):
        box(ax, 6.3, y, label)
    box(ax, 8.95, 2, "Weighted sum\n(11/7, 16/7)", edge=GREEN)
    arrow(ax, 2.02, 2, 2.79, 2)
    for y, weight in ((3.25, "4/7"), (.75, "3/7")):
        arrow(ax, 4.26, 2, 5.30, y)
        arrow(ax, 7.28, y, 8.02, 2)
        ax.text(7.64, (y + 2) / 2 + .17, weight, color=GREEN, fontweight="bold")
    save(fig, "moe-routing.svg")

    fig, ax = plt.subplots(figsize=(6.2, 2.6), layout="constrained")
    selected = nn.functional.one_hot(chosen, num_classes=EXPERTS).sum(dim=1)  # (N, E)
    ax.imshow(selected, cmap="Greens", vmin=0, vmax=1, aspect="auto")
    ax.set_yticks(range(3), [f"Token {i}" for i in range(3)])
    ax.set_xticks(range(EXPERTS), [f"Expert {i}\n{count.item()} assigned" for i, count in enumerate(load)])
    ax.set_title("Top-2 token dispatch")
    for row, experts in enumerate(chosen.tolist()):
        for rank, expert in enumerate(experts, start=1):
            ax.text(expert, row, f"Rank {rank}", ha="center", va="center", color="white")
    for spine in ax.spines.values():
        spine.set_visible(False)
    save(fig, "moe-dispatch.svg")


def box(ax, x, y, label, edge=BLUE):
    ax.text(x, y, label, ha="center", va="center", linespacing=1.4,
            bbox=dict(boxstyle="round,pad=.48", ec=edge, fc="#eaf6f1" if edge == GREEN else "#edf3ff"))


def arrow(ax, x0, y0, x1, y1, color=BLUE):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                arrowprops=dict(arrowstyle="->", color=color, lw=1.3,
                                shrinkA=0, shrinkB=0))


def save(fig, filename):
    fig.savefig(ROOT / filename, metadata={"Date": None}, bbox_inches="tight")
    plt.close(fig)


def swiglu_example():
    x = torch.tensor([2., -1.])  # (d,)
    gate = nn.functional.silu(x)  # (h,)
    content = x.flip(0)  # (h,)
    output = gate * content  # (d,), the down projection is identity
    torch.testing.assert_close(output, torch.tensor([-1.761594, -.5378828]))
    print("SwiGLU gate:", gate.tolist(), "content:", content.tolist(), "output:", output.tolist())


def routing_example():
    logits = torch.tensor([[3., 2., 4., 1.], [4., 2., 3., 1.], [3., 4., 2., 1.]]).log()  # (N, E)
    chosen, weights = route(logits, TOP_K)  # each: (N, k)
    load = torch.bincount(chosen.flatten(), minlength=EXPERTS)  # (E,)
    torch.testing.assert_close(chosen, torch.tensor([[2, 0], [0, 2], [1, 0]]))
    torch.testing.assert_close(weights, weights.new_tensor([4/7, 3/7]).expand_as(weights))
    torch.testing.assert_close(load, torch.tensor([3, 1, 2, 0]))
    values = torch.tensor([[1., 0.], [0., 0.], [2., 4.], [0., 0.]])  # (E, d)
    first_output = weights[0] @ values[chosen[0]]  # (d,)
    torch.testing.assert_close(first_output, torch.tensor([11/7, 16/7]))
    print("Expert IDs:", chosen.tolist(), "weights:", weights.tolist())
    print("First token output:", first_output.tolist(), "dispatch counts:", load.tolist())

    def mix_first(scores, top_k):
        ids, mixture = route(scores, top_k)  # each: (top_k,)
        return mixture @ values[ids]  # (d,)

    grad_top2 = torch.autograd.functional.jacobian(
        lambda scores: mix_first(scores, 2), logits[0]
    )  # (d, E), columns correspond to expert scores
    grad_top1 = torch.autograd.functional.jacobian(
        lambda scores: mix_first(scores, 1), logits[0]
    )  # (d, E)
    torch.testing.assert_close(grad_top2[:, 2], torch.tensor([12/49, 48/49]))
    torch.testing.assert_close(grad_top1, torch.zeros_like(grad_top1))
    print("Top-2 derivative for expert 2:", grad_top2[:, 2].tolist())

    balanced = torch.eye(EXPERTS) * .6 + .1  # (E, E)
    collapsed = balanced[0].expand_as(balanced)  # (E, E)
    for probabilities, expected in ((balanced, 1.), (collapsed, 2.8)):
        assigned = probabilities.argmax(-1)  # (N,)
        fraction = torch.bincount(assigned, minlength=EXPERTS) / assigned.numel()  # (E,)
        mean_prob = probabilities.mean(0)  # (E,)
        loss = EXPERTS * (fraction @ mean_prob)
        torch.testing.assert_close(loss, torch.tensor(expected))
        print("Top-1 fraction:", fraction.tolist(), "mean probability:", mean_prob.tolist(),
              f"balance loss: {loss.item():.4g}")
    return chosen, load


def main():
    torch.manual_seed(42)
    torch.set_num_threads(1)
    swiglu_example()
    chosen, load = routing_example()

    x = torch.randn(2, 5, WIDTH)
    changed = x.clone()
    changed[:, 3:] = torch.randn_like(changed[:, 3:])
    dense = ModernBlock(SwiGLU()).eval()
    sparse = ModernBlock(SparseMoE()).eval()
    with torch.no_grad():
        for block in (dense, sparse):
            output = block(x)
            assert output.shape == x.shape
            torch.testing.assert_close(output[:, :3], block(changed)[:, :3])
        hidden = sparse.ffn_norm(x)
        tokens = hidden.reshape(-1, WIDTH)
        indices, weights = route(sparse.ffn.router(tokens), TOP_K)
        mixed = sparse.ffn(hidden).reshape_as(tokens)
        for row, token in enumerate(tokens):
            expected = sum(
                weight * sparse.ffn.experts[i.item()](token)
                for i, weight in zip(indices[row], weights[row])
            )
            torch.testing.assert_close(mixed[row], expected)

    dense_ffn = count_params(dense.ffn)
    sparse_ffn = count_params(sparse.ffn)
    router = count_params(sparse.ffn.router)
    active = TOP_K * count_params(sparse.ffn.experts[0]) + router
    assert (dense_ffn, sparse_ffn, active) == (2304, 9312, 4704)
    print(f"Dense FFN: {dense_ffn}; MoE total: {sparse_ffn}; MoE active per token: {active}")
    print("Dense and sparse block shapes, causal prefixes and explicit expert sums verified.")
    figures(chosen, load)


if __name__ == "__main__":
    main()

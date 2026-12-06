"""Verify decoder visibility and train a short next-token task."""
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import torch
from torch import nn

ROOT = Path(__file__).resolve().parent
WIDTH, VOCAB = 24, 9
FIRST, SECOND, END = 6, 7, 8
BLUE, GREEN, INK = "#315dba", "#117765", "#25354a"


class DecoderLayer(nn.Module):
    def __init__(self, cross_attention=False):
        super().__init__()
        self.self_attention = nn.MultiheadAttention(WIDTH, 3, batch_first=True)
        self.norm_self = nn.LayerNorm(WIDTH)
        self.cross_attention = None
        if cross_attention:
            self.cross_attention = nn.MultiheadAttention(WIDTH, 3, batch_first=True)
            self.norm_cross = nn.LayerNorm(WIDTH)
        self.ffn = nn.Sequential(nn.Linear(WIDTH, 48), nn.ReLU(), nn.Linear(48, WIDTH))
        self.norm_ffn = nn.LayerNorm(WIDTH)

    def forward(self, x, causal, memory=None, source_padding=None):
        update, _ = self.self_attention(x, x, x, attn_mask=causal, need_weights=False)
        x = self.norm_self(x + update)
        if self.cross_attention is not None:
            update, _ = self.cross_attention(
                x, memory, memory, key_padding_mask=source_padding, need_weights=False
            )
            x = self.norm_cross(x + update)
        return self.norm_ffn(x + self.ffn(x))


class Decoder(nn.Module):
    def __init__(self, cross_attention=False):
        super().__init__()
        self.tokens = nn.Embedding(VOCAB, WIDTH)
        self.positions = nn.Embedding(8, WIDTH)
        self.layers = nn.ModuleList([DecoderLayer(cross_attention) for _ in range(2)])
        self.readout = nn.Linear(WIDTH, VOCAB)

    def forward(self, ids, memory=None, source_padding=None):
        t = ids.shape[1]
        positions = torch.arange(t, device=ids.device)
        x = self.tokens(ids) + self.positions(positions)
        causal = torch.ones(t, t, dtype=torch.bool, device=ids.device).triu(1)
        for layer in self.layers:
            x = layer(x, causal, memory, source_padding)
        return self.readout(x)


def examples():
    sequences, train = [], []
    for a in range(FIRST):
        for b in range(FIRST):
            if a == b:
                continue
            sequences.extend(([a, b, FIRST, a, END], [a, b, SECOND, b, END]))
            train.extend([(a + b) % 3 != 0] * 2)
    return torch.tensor(sequences), torch.tensor(train)


@torch.no_grad()
def generate(model, prefix):
    ids = prefix
    for _ in range(2):
        next_token = model(ids)[:, -1].argmax(dim=-1, keepdim=True)
        ids = torch.cat((ids, next_token), dim=1)
    return ids[:, -2:]


@torch.no_grad()
def check_visibility():
    expected = torch.tensor([[0, 1, FIRST, 0]])
    changed = torch.tensor([[0, 1, FIRST, 4]])
    model = Decoder(cross_attention=True).eval()
    memory = torch.randn(1, 3, WIDTH)
    unmasked_change = memory.clone()
    unmasked_change[:, 0] += torch.linspace(0, 1, WIDTH)
    masked_change = memory.clone()
    masked_change[:, -1] += torch.linspace(0, 1, WIDTH)
    source_padding = torch.tensor([[False, False, True]])
    baseline = model(expected, memory, source_padding)
    future = model(changed, memory, source_padding)
    source = model(expected, unmasked_change, source_padding)
    padding = model(expected, masked_change, source_padding)
    torch.testing.assert_close(baseline[:, :3], future[:, :3])
    torch.testing.assert_close(baseline, padding)
    assert not torch.allclose(baseline, source)
    return ((baseline[:, :3] - future[:, :3]).abs().max().item(),
            (baseline - source).abs().max().item(),
            (baseline - padding).abs().max().item())


def attention_example():
    q = torch.eye(2) * (math.sqrt(2) * math.log(2))  # (T, d_k)
    k = torch.tensor([[1., 0.], [0., 1.], [1., 1.]])  # (S, d_k)
    v = torch.tensor([[3., 0.], [0., 6.], [9., 9.]])  # (S, d_v)
    scores = q @ k.T / math.sqrt(2)  # (T, S)
    source_padding = torch.tensor([False, False, True])  # (S,)
    weights = scores.masked_fill(source_padding, -torch.inf).softmax(-1)  # (T, S)
    outputs = weights @ v  # (T, d_v)
    torch.testing.assert_close(weights, torch.tensor([[2/3, 1/3, 0.], [1/3, 2/3, 0.]]))
    torch.testing.assert_close(outputs, torch.tensor([[2., 2.], [1., 4.]]))

    causal = torch.ones((2, 2), dtype=torch.bool).triu(1)  # (T, T)
    full = (scores[:, :2].masked_fill(causal, -torch.inf).softmax(-1)
            @ v[:2])  # (T, d_v)
    cached_k, cached_v = k[:1], v[:1]  # (1, d_k), (1, d_v)
    extended_k = torch.cat((cached_k, k[1:2]))  # (T, d_k)
    extended_v = torch.cat((cached_v, v[1:2]))  # (T, d_v)
    last = ((q[-1] @ extended_k.T / math.sqrt(2)).softmax(-1)
            @ extended_v)  # (d_v,)
    torch.testing.assert_close(last, full[-1])
    print("Cross-attention scores:", scores.tolist())
    print("Cross-attention weights:", weights.tolist(), "outputs:", outputs.tolist())
    print("Final row, full causal / cached:", full[-1].tolist(), last.tolist())
    return weights


def figures(losses):
    plt.rcParams.update({"svg.hashsalt": "transformer-decoder", "font.size": 10,
                         "text.color": INK, "axes.titleweight": "bold"})
    weights = attention_example()
    fig, ax = plt.subplots(figsize=(5.6, 2.3), layout="constrained")
    ax.imshow(weights, cmap="Blues", vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(range(3), ["Source 1", "Source 2", "Source PAD"])
    ax.set_yticks(range(2), ["Target 1", "Target 2"])
    ax.set_title("Cross-attention weights")
    for row in range(2):
        for col in range(3):
            value = weights[row, col].item()
            label = f"{value:.4f}" if value else "Masked"
            ax.text(col, row, label, ha="center", va="center",
                    color="white" if value > .55 else INK)
    fig.savefig(ROOT / "decoder-cross-attention.svg", metadata={"Date": None}, bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8.6, 2.8), layout="constrained")
    ax.set(xlim=(0, 10), ylim=(0, 3))
    ax.axis("off")
    blocks = [(1.05, .8, "Target prefix"), (3, .8, "Causal self-\nattention"),
              (5.3, .8, "Cross-attention"), (7.3, .8, "Position-wise\nFFN"),
              (9.1, .8, "Logits"), (5.3, 2.25, "Encoder output")]
    for x, y, label in blocks:
        ax.text(x, y, label, ha="center", va="center", linespacing=1.4,
                bbox=dict(boxstyle="round,pad=.5", ec=GREEN if y > 1 else BLUE,
                          fc="#e9f6f0" if y > 1 else "#edf3ff"))
    for x0, x1 in ((1.82, 2.27), (3.73, 4.42), (6.18, 6.58), (8.05, 8.60)):
        ax.annotate("", xy=(x1, .8), xytext=(x0, .8),
                    arrowprops=dict(arrowstyle="->", color=BLUE, lw=1.4))
    ax.annotate("", xy=(5.3, 1.15), xytext=(5.3, 2.0),
                arrowprops=dict(arrowstyle="->", color=GREEN, lw=1.4))
    ax.text(5.53, 1.55, "keys and values", color=GREEN, va="center")
    fig.savefig(ROOT / "decoder-sources.svg", metadata={"Date": None}, bbox_inches="tight")
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(8.4, 2.9), layout="constrained")
    ax = axes[0]
    ax.set(xlim=(-.7, 4.2), ylim=(-.6, 2.1), title="Shifted training targets")
    ax.axis("off")
    ax.text(-.50, 1.55, "Input", fontweight="bold")
    ax.text(-.50, .33, "Target", fontweight="bold")
    for i, (token, target) in enumerate(zip(("a", "b", "FIRST", "a"), ("b", "FIRST", "a", "EOS"))):
        x = .55 + i
        ax.text(x, 1.55, token, ha="center", va="center",
                bbox=dict(boxstyle="round,pad=.35", ec=BLUE, fc="#edf3ff"))
        ax.text(x, .33, target, ha="center", va="center",
                color=GREEN if i >= 2 else "#65768b",
                bbox=dict(boxstyle="round,pad=.35", ec=GREEN if i >= 2 else "#c6d1df",
                          fc="#e9f6f0" if i >= 2 else "white"))
        ax.annotate("", xy=(x, .63), xytext=(x, 1.28),
                    arrowprops=dict(arrowstyle="->", color=GREEN if i >= 2 else "#c6d1df"))
    ax.text(1.95, -.32, "Green targets contribute to the loss", ha="center")
    axes[1].plot(range(1, len(losses) + 1), losses, color=GREEN)
    axes[1].set(title="Training loss", xlabel="Update", ylabel="Cross-entropy", yscale="log")
    axes[1].grid(alpha=.25)
    fig.savefig(ROOT / "decoder-training.svg", metadata={"Date": None})
    plt.close(fig)


def main():
    torch.set_num_threads(1)
    torch.manual_seed(42)
    future_delta, source_delta, padding_delta = check_visibility()
    print(f"Cross-attention check: target suffix {future_delta:.3g}; "
          f"visible source {source_delta:.3g}; masked source {padding_delta:.3g}")
    torch.manual_seed(7)
    sequences, train = examples()
    inputs, targets = sequences[train, :-1], sequences[train, 1:]
    model = Decoder()
    optimizer = torch.optim.AdamW(model.parameters(), lr=.004)
    losses = []
    for _ in range(220):
        optimizer.zero_grad()
        logits = model(inputs)[:, 2:]
        loss = nn.functional.cross_entropy(logits.reshape(-1, VOCAB), targets[:, 2:].reshape(-1))
        loss.backward()
        optimizer.step()
        losses.append(loss.item())
    model.eval()
    predictions = generate(model, sequences[:, :3])
    correct = predictions.eq(sequences[:, 3:]).all(dim=1)
    print(f"Exact generation, train {int(correct[train].sum())}/{int(train.sum())}; "
          f"test {int(correct[~train].sum())}/{int((~train).sum())}")
    figures(losses)


if __name__ == "__main__":
    main()

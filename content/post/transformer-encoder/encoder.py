"""Train a tiny post-norm encoder on a bidirectional comparison task."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import torch
from torch import nn

ROOT = Path(__file__).resolve().parent
PAD, QUERY, WIDTH = 0, 3, 24
LAST_TOKEN = 7


class EncoderLayer(nn.Module):
    def __init__(self):
        super().__init__()
        self.attention = nn.MultiheadAttention(WIDTH, 3, batch_first=True)
        self.norm_attention = nn.LayerNorm(WIDTH)
        self.ffn = nn.Sequential(nn.Linear(WIDTH, 48), nn.ReLU(), nn.Linear(48, WIDTH))
        self.norm_ffn = nn.LayerNorm(WIDTH)

    def forward(self, x, padding):
        update, _ = self.attention(x, x, x, key_padding_mask=padding, need_weights=False)
        x = self.norm_attention(x + update)
        return self.norm_ffn(x + self.ffn(x))


class Encoder(nn.Module):
    def __init__(self):
        super().__init__()
        self.tokens = nn.Embedding(LAST_TOKEN + 1, WIDTH, padding_idx=PAD)
        self.positions = nn.Embedding(6, WIDTH)
        self.layers = nn.ModuleList([EncoderLayer() for _ in range(2)])
        self.classifier = nn.Linear(WIDTH, 2)

    def encode(self, ids, padding):
        positions = torch.arange(ids.shape[1], device=ids.device)
        x = self.tokens(ids) + self.positions(positions)
        for layer in self.layers:
            x = layer(x, padding)
        return x

    def forward(self, ids):
        encoded = self.encode(ids, ids == PAD)
        return self.classifier(encoded[:, 2])


def data():
    sequences, targets, train = [], [], []
    for left in (1, 2):
        for right in (1, 2):
            for outer_left in range(4, 8):
                for outer_right in range(4, 8):
                    sequences.append([outer_left, left, QUERY, right, outer_right])
                    targets.append(int(left == right))
                    train.append((outer_left + outer_right) % 4 != 0)
    return torch.tensor(sequences), torch.tensor(targets), torch.tensor(train)


def check_padding(model):
    ids = torch.tensor([[4, 1, QUERY, 2, 7, PAD], [6, 2, QUERY, 2, 5, PAD]])
    padding = ids == PAD
    changed = ids.clone()
    changed[:, -1] = 7
    with torch.no_grad():
        original = model.encode(ids, padding)
        alternate = model.encode(changed, padding)
    torch.testing.assert_close(original[:, :5], alternate[:, :5])
    return (original[:, :5] - alternate[:, :5]).abs().max().item()


def figures(model, losses):
    plt.rcParams.update({"svg.hashsalt": "transformer-encoder", "font.size": 10,
                         "text.color": "#25354a", "axes.titleweight": "bold"})
    fig, ax = plt.subplots(figsize=(8, 1.8), layout="constrained")
    ax.axis("off")
    ax.set(xlim=(0, 10), ylim=(0, 2))
    blocks = [(1.2, "Token + position\nembeddings"), (3.8, "Bidirectional attention\nResidual + LayerNorm"),
              (6.35, "Position-wise FFN\nResidual + LayerNorm"), (8.9, "Contextual\nrepresentations")]
    for x, label in blocks:
        ax.text(x, 1, label, ha="center", va="center", linespacing=1.45,
                bbox=dict(boxstyle="round,pad=.5", ec="#315dba", fc="#f0f5ff"))
    for x in (2.2, 4.87, 7.45):
        ax.annotate("", xy=(x + .52, 1), xytext=(x, 1),
                    arrowprops=dict(arrowstyle="->", color="#315dba", lw=1.5))
    fig.savefig(ROOT / "encoder-layer.svg", metadata={"Date": None}, bbox_inches="tight")
    plt.close(fig)

    ids = torch.tensor([[4, 1, QUERY, 1, 7, PAD]])
    padding = ids == PAD
    with torch.no_grad():
        x = model.tokens(ids) + model.positions(torch.arange(ids.shape[1]))
        _, weights = model.layers[0].attention(x, x, x, key_padding_mask=padding,
                                               average_attn_weights=False)
    fig, axes = plt.subplots(1, 2, figsize=(8, 3.1), layout="constrained")
    ax = axes[0]
    mask_row = weights[0, :, 2, :].numpy()
    ax.imshow(mask_row, cmap="Blues", vmin=0, vmax=1)
    for h, row in enumerate(mask_row):
        for k, value in enumerate(row):
            ax.text(k, h, f"{value:.2f}", ha="center", va="center",
                    color="white" if value > .55 else "#25354a")
    ax.set(xticks=range(6), xticklabels=["outer", "left", "query", "right", "outer", "PAD"],
           yticks=range(3), xlabel="Key position", ylabel="Head",
           title="Attention from the query token")
    axes[1].plot(range(1, len(losses) + 1), losses, color="#117765")
    axes[1].set(xlabel="Update", ylabel="Cross-entropy", title="Training loss", yscale="log")
    axes[1].grid(alpha=.25)
    fig.savefig(ROOT / "encoder-experiment.svg", metadata={"Date": None})
    plt.close(fig)


def main():
    torch.manual_seed(42)
    torch.set_num_threads(1)
    ids, labels, train = data()
    model = Encoder()
    optimizer = torch.optim.AdamW(model.parameters(), lr=.005)
    losses = []
    for _ in range(150):
        optimizer.zero_grad()
        logits = model(ids[train])
        loss = nn.functional.cross_entropy(logits, labels[train])
        loss.backward()
        optimizer.step()
        losses.append(loss.item())
    model.eval()
    with torch.no_grad():
        prediction = model(ids).argmax(dim=-1)
    train_correct = (prediction[train] == labels[train]).sum().item()
    test_correct = (prediction[~train] == labels[~train]).sum().item()
    print(f"Train: {train_correct}/{int(train.sum())}; test: {test_correct}/{int((~train).sum())}")
    print(f"Maximum valid-position change with padded key masked: {check_padding(model):.3g}")
    figures(model, losses)


if __name__ == "__main__":
    main()

---
title: "深度学习（五）：Transformer 解码器"
slug: transformer-decoder
date: "2026-12-06T01:21:51+08:00"
draft: false
description: "从原版解码器的两类注意力走到 decoder-only，核对因果性、交叉注意力和逐词元生成。"
categories:
    - 深度学习
tags:
    - Transformer
    - PyTorch
---

[Transformer 编码器](/p/transformer-encoder/)为源序列的每个位置生成一条表示。解码器根据已知的目标前缀预测下一词元，原版 Transformer 还允许它检索整个源序列。本篇先算清一次检索如何从源位置得到目标表示，再解释训练标签的对齐方式，以及生成时可以复用哪些计算。

## 一、原版解码器的两类注意力

设目标前缀嵌入后的矩阵为 \(X\in\mathbb R^{T\times d_{\mathrm{model}}}\)，编码器输出为 \(H_{\mathrm{src}}\in\mathbb R^{S\times d_{\mathrm{model}}}\)。\(T\) 与 \(S\) 分别是目标和源序列的长度。注意力输出的行数由查询的行数决定，所以即使交叉注意力读取整个源序列，其输出也只包含 \(T\) 行。

![目标前缀先走因果自注意力，再从编码器的输出读取键和值，经过前馈层后投影成 logits](decoder-sources.svg)

图中的蓝色箭头是目标序列的前向路径。绿色箭头表示每一层交叉注意力可读取的源序列表示。投影到词表发生在整个解码器堆栈完成之后。

### 1.1 因果自注意力

第一步的 \(Q,K,V\) 都来自目标序列。与编码器不同，位置 \(i\) 的查询只读取目标中截至位置 \(i\) 的键和值。因此分数矩阵的形状是 \(T\times T\)，softmax 前屏蔽严格上三角。即使训练时整段目标序列可以放进一个矩阵，每行也只能从允许的前缀获取信息。

### 1.2 交叉注意力

第二步的查询来自上一子层得到的目标表示 \(U\)，键和值来自编码器的输出。

\[
Q=UW_Q,\qquad K=H_{\mathrm{src}}W_K,\qquad V=H_{\mathrm{src}}W_V
\]

单头的 \(Q,K,V\) 形状分别为 \((T,d_k),(S,d_k),(S,d_v)\)。\(QK^\mathsf T/\sqrt{d_k}\) 给出 \(T\times S\) 的分数矩阵。每一行在源位置上做 softmax，再乘 \(V\) 得到 \((T,d_v)\)。目标因果掩码约束的是目标自注意力。交叉注意力沿源位置应用填充掩码，可读取任意有效源位置。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS2.SSS3)

### 1.3 手算目标如何读取源端

取 \(T=2,S=3,d_k=d_v=2\)，直接给定投影结果。两行 \(Q\) 为 \(\sqrt{2}\ln(2)(1,0)\) 和 \(\sqrt{2}\ln(2)(0,1)\)。三行 \(K\) 为 \((1,0),(0,1),(1,1)\)，三行 \(V\) 为 \((3,0),(0,6),(9,9)\)。第三个源位置是填充。将分数除以 \(\ln 2\) 后可写成整数矩阵，便于看到指数项。

\[
\frac{QK^\mathsf T}{\sqrt{2}}
=\ln 2\begin{pmatrix}1&0&1\\0&1&1\end{pmatrix}
\]

屏蔽第三列后，两行指数项变为 \((2,1,0)\) 与 \((1,2,0)\)。除以各行的和 \(3\)，再分别用两行权重汇总 \(V\)。

| 目标查询 | 源端注意力权重 | 加权输出 |
| --- | --- | --- |
| 第一行 | \((0.6667,0.3333,0)\) | \((2.000,2.000)\) |
| 第二行 | \((0.3333,0.6667,0)\) | \((1.000,4.000)\) |

![交叉注意力的两行对应两个目标查询，三列对应三个源位置，填充列的权重为零](decoder-cross-attention.svg)

两行读取的是同一组源值，输出不同是因为查询不同。把第三个源值换成任意有限向量，输出保持原值，因为该列权重为零。

## 二、从解码器层到 decoder-only

原版解码器层依次使用目标端自注意力、交叉注意力和逐位置前馈网络。每个子层都先把更新加回目标表示，再用 LayerNorm 归一化。下一层用新的目标表示生成查询，源端仍读取同一个编码器输出，各层自行计算键和值。脚本保留这个 Post-Norm 顺序，两种配置共用同一层实现。布尔参数 `causal` 的 `True` 位置在这个 PyTorch 接口中会被屏蔽。

~~~python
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
~~~

如果要在给定源序列的条件下生成目标，例如翻译，交叉注意力能让解码器直接检索源位置。仅解码器模型把条件和待生成内容放进同一条序列，统一沿因果自注意力读前文。这样只保留一条堆叠路径，但长条件和生成词元共享同一个上下文窗口。

## 三、训练时对齐标签，生成时追加词元

假设序列是 `a b FIRST a EOS`。训练时，把前四个词元作为输入，把后四个作为标签。位置 \(i\) 的 logits 对应输入位置 \(i\) 之后的那个词元。解码器可以看到当前输入词元，因为它要预测的是下一项。

![训练对齐示意图中输入为 a、b、FIRST、a，标签整体向左移一位，右图为训练损失曲线](decoder-training.svg)

左图绿色的两项是本实验计入交叉熵的标签。前两项是构造任务时提供的条件。本例只监督指令之后的答案与结束标记，因此图中灰色位置无损失。实际逐词元语言建模可以对全部有效的下一词元位置计算损失。

写成概率，最后两个监督项分别是 \(p_\theta(\text{a}\mid\text{a b FIRST})\) 与 \(p_\theta(\text{EOS}\mid\text{a b FIRST a})\)。从这两个条件概率分别取负对数再求平均，就得到该样本的损失。第二项的条件里含有真实答案 \(\text{a}\)，因为训练时把真实前缀直接放进输入，这种做法称为 teacher forcing。位置 \(\text{FIRST}\) 的预测即使出错，也不会改变本次前向里监督 \(\text{EOS}\) 的条件。

生成时先给前缀 `a b FIRST`，分类头把每行表示投影到词表，得到形状为 \((B,T,|\mathcal V|)\) 的 logits。取最后一行，贪心选出分数最大的词元 `a`，追加到末尾，再预测 `EOS`。训练时输入和标签都已知，可以在一次前向中算所有行。生成时下一步的输入由上一步的选择决定。

### 3.1 为什么可以缓存历史键和值

固定模型参数、位置编号和因果掩码，并在推理时关闭 dropout。追加词元后，已有位置的可见范围保持原样，因此它们在每一层的表示、键和值都保持原样。当前层的新查询 \(q_t\) 只需读取拼接后的 \(K_{\le t},V_{\le t}\)。

\[
o_t=\operatorname{softmax}\!\left(\frac{q_tK_{\le t}^\mathsf T}{\sqrt{d_k}}\right)V_{\le t}
\]

设本头的键宽度和值宽度均为 \(d_h\)。到长度 \(t\) 时，重算完整前缀会生成一个 \(t\times t\) 的分数矩阵，复用缓存只需算长度为 \(t\) 的新行。这里比较的是该步的注意力打分，单步仍需读取历史键和值，缓存空间也随序列长度增长。脚本使用 1.3 的两行 \(Q\) 和前两行 \(K,V\) 核对增量计算。完整因果注意力的第二行与从第一步缓存追加键值后算出的第二行同为 \((1.000,4.000)\)。交叉注意力另有一组可复用的源端键值，源序列固定时，该组缓存不会随目标前缀增长。

## 四、验证解码器的行为

### 4.1 检查因果掩码和交叉注意力

先在带交叉注意力的两层解码器上，用固定权重和三行合成编码器表示测试可见范围。目标长度为四，源长度为三，源端最后一个位置设置为填充。

| 只改变一处输入 | 比较的输出 | 最大绝对差 |
| --- | --- | ---: |
| 改目标的最后一个词元 | 目标前缀三个位置的 logits | 0 |
| 改一个可见的源位置 | 整段目标 logits | 0.219 |
| 改一个被掩码的源位置 | 整段目标 logits | 0 |

第一项对应目标端因果性。后两项核对交叉注意力确实读取可见源位置，并遵守源端填充掩码。表中的差值是这次固定权重的测量。

### 4.2 训练短序列生成

从六个符号中取两个不同的符号 \(a,b\)。对每组构造两条序列，一条要求输出第一个符号，另一条要求输出第二个符号，两条都以结束标记收尾。留出 \(a+b\) 能被 \(3\) 整除的有序对及其两种指令，得到训练集 \(40\) 条、测试集 \(20\) 条。

仅解码器模型使用两层、三个注意力头，宽度 \(24\)，前馈内部宽度 \(48\)。使用 AdamW、学习率 \(0.004\)，对训练集更新 \(220\) 次。从前三个词元开始生成两步，答案和结束标记都正确才记为成功。本次运行训练集为 \(40/40\)，测试集为 \(20/20\)。这个实验检查了对未见过的符号组合的复制行为。

下载 [decoder.py](decoder.py) 到单独目录运行。脚本打印交叉注意力的分数、权重、输出和 KV 缓存对照，再运行掩码检查及生成实验，并生成本文三张图。生成实验在每步重算完整前缀，KV 缓存对照单独在单头上完成。运行环境为 Apple Silicon Mac，Python 3.12.16、PyTorch 2.15.0 和 Matplotlib 3.11.2。

~~~bash
python decoder.py
~~~

下一篇从同一个仅解码器块出发，查看[现代 LLM 的 Transformer 架构](/p/transformer-modern-llm/)怎样组合 Pre-Norm、SwiGLU 和 MoE。

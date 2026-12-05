---
title: "深度学习（四）：Transformer 编码器"
slug: transformer-encoder
date: "2026-12-06T01:21:50+08:00"
draft: false
description: "从一层编码器的输入和输出出发，用双向自注意力、逐位置前馈网络和填充掩码完成一个上下文实验。"
categories:
    - 深度学习
tags:
    - Transformer
    - PyTorch
---

给定一个序列，编码器为每个输入词元生成一个带上下文的表示。假如任务要求中间的标记判断左右两个词元是否相同，它就必须从两个方向读取信息。本篇从这个例子出发，把[嵌入、自注意力和归一化](/p/transformer-components/)组装成编码器，再用 PyTorch 验证双向读取和填充掩码的作用。

## 一、编码器保留每个位置的表示

考虑序列 `[4, 1, 3, 1, 7]`。编号 `3` 是查询标记，任务要求它比较左右相邻的编号 `1` 和 `1`。最外侧的 `4` 和 `7` 是干扰词元。把右侧的 `1` 改成 `2`，序列的标签就从「相同」变为「不同」。

嵌入层输出矩阵 \(X\in\mathbb R^{T\times d_{\mathrm{model}}}\)，最后一层编码器输出 \(H\) 也有相同形状。仍然可以按位置索引 \(H\)，只是每一行已经包含了该位置从上下文获取的信息。本实验只取查询标记对应的那一行做分类。原版编码器—解码器模型把整个 \(H\) 交给解码器，后者可以从所有源位置读取信息。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS1)

## 二、组装一层编码器

### 2.1 自注意力与逐位置前馈网络

原版编码器层先做多头自注意力，再做逐位置前馈变换。两个子层都使用残差相加再归一化的顺序。记 \(\operatorname{MHA}(X)\) 为 \(Q,K,V\) 都源于 \(X\) 的多头自注意力，则

\[
U=\operatorname{LN}_1\bigl(X+\operatorname{MHA}(X)\bigr)
\]

\[
H=\operatorname{LN}_2\bigl(U+\operatorname{FFN}(U)\bigr)
\]

![编码器层从输入嵌入经过双向自注意力、逐位置前馈网络和两次残差归一化，得到上下文表示](encoder-layer.svg)

沿图从左到右看，第一组子层让不同词元交换信息。第二组对子层收到的每一行分别应用相同的前馈网络，通过升维和激活改变该位置内部的特征。堆叠多层时，上一层的输出矩阵就是下一层的输入。张量的行数和宽度保持一致，每层有自己的参数。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS3)

本篇按原版的 Post-Norm 顺序实现。选择这个顺序，便于读者直接对照原版结构图，观察每次相加后何时归一化。归一化位置会影响深层网络的梯度行为。本实验只有两层，作用是说明数据流。现代架构篇再对照 Pre-Norm 的放置方式。[On Layer Normalization in the Transformer Architecture](https://proceedings.mlr.press/v119/xiong20b.html)

### 2.2 双向读取的用途与代价

对源句做编码时，整个输入已经给定。查询位置可以同时访问左侧、当前位置和右侧。例如，对 `[4, 1, 3, 1, 7]` 和 `[4, 1, 3, 2, 7]`，若对查询标记施加因果掩码，它在两个样本中看到的内容完全相同。双向自注意力能区分这两个输入。

全注意力的代价是每个头需要计算约 \(T^2\) 个位置之间的分数，序列变长时计算量随之增加。它也会把未来位置的内容传入当前表示。对输入已知的编码任务，这些内容是可用的信息。用于逐词元生成时，就需要解码器的因果限制。

## 三、填充掩码

在同一批中处理不同长度的输入时，通常把较短序列补到同一长度。填充掩码沿键的位置起作用。若最后一列是 `PAD`，对任意有效查询，这一列在 softmax 后的权重都应为零。填充位置自身的输出仍可能有数值，因此池化或计算损失时也应排除相应位置。

本文用一个具体对照核查这件事。固定同一张掩码，只把掩码覆盖位置上的词元编号换掉，再比较所有有效位置的输出。固定掩码很重要，否则替换编号会改变哪些位置视为有效。实验设定下，有效位置的最大输出差为 \(0\)。

## 四、用 PyTorch 核对编码器

### 4.1 模型实现

脚本使用两层编码器，每层有三个注意力头。模型宽度为 \(24\)，逐位置前馈网络的内部宽度为 \(48\)。注意力接收三个相同的输入张量。从第一篇的公式看，这表示三组投影来自同一批位置，投影后的查询、键和值分别由各自的权重计算。调用中的 `key_padding_mask` 屏蔽填充键。

~~~python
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
~~~

### 4.2 数据与结果

内侧的左右词元从 `1`、`2` 中独立选择，外侧干扰词元从 `4` 到 `7` 中选择。完整枚举得到 \(64\) 个序列。把两个干扰词元编号之和能被 \(4\) 整除的样本留作测试，训练集有 \(48\) 个序列，测试集有 \(16\) 个序列。两侧词元相等时标签为 \(1\)，否则为 \(0\)。

用 AdamW、学习率 \(0.005\) 和全部训练样本更新 \(150\) 次。训练集正确数为 \(48/48\)，测试集为 \(16/16\)。测试样本改变的是干扰词元的组合，结果说明模型在这组受控输入上完成了左右比较。

![左图为三个注意力头从查询标记出发的权重，PAD 列全为零，右图为交叉熵训练曲线](encoder-experiment.svg)

左图只画第一层从查询标记发出的那一行，每个头各占一行。可以沿 `left`、`right` 两列检查它们怎样分配权重。最右边的 `PAD` 列三行皆为零。读图时可以确认可见范围，最终分类仍由两层编码器和分类头共同决定。

下载 [encoder.py](encoder.py)，运行即可训练、核对填充掩码并生成两张 SVG。运行环境为 Apple Silicon Mac，Python 3.12.16、PyTorch 2.15.0 和 Matplotlib 3.11.2。

~~~bash
python encoder.py
~~~

下一篇沿[解码器](/p/transformer-decoder/)的交叉注意力，查看这些源序列表示怎样参与目标预测。
